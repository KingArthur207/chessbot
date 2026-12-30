"""Tests for interface/server.py and uci_client.py, over real HTTP with fake engines."""

import http.client
import json
import os
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "interface"))

from rules import Position  # noqa: E402
from server import Match, Server  # noqa: E402
from uci_client import EngineCrashed, EngineTimeout, UciEngine  # noqa: E402

REAL_ENGINE = ROOT / "build" / "chessbot"

# A small UCI engine. It writes its process id and every command it gets to a log
# next to itself. ANSWER is what it does on "go".
FAKE_ENGINE = f"""#!{sys.executable}
import os, sys, time
sys.path.insert(0, {str(ROOT / "interface")!r})
from rules import Position
log = open(__file__ + ".log", "a", buffering=1)
print("pid", os.getpid(), file=log)
for line in sys.stdin:
    print(line.strip(), file=log)
    words = line.split()
    if words[0] == "uci":
        print("id name Fake\\nuciok", flush=True)
    elif words[0] == "isready":
        print("readyok", flush=True)
    elif words[0] == "position":
        split = words.index("moves") if "moves" in words else len(words)
        position = Position.from_fen(" ".join(words[2:split])) if words[1] == "fen" else Position.from_fen(
            "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1")
        for move in words[split + 1:]:
            position = position.play(move)
    elif words[0] == "go":
        ANSWER
    elif words[0] == "quit":
        break
"""
GOOD = 'print("info depth 1\\nbestmove", position.legal_moves()[0], "ponder e2e4", flush=True)'
SHUFFLE = 'print("bestmove", next(m for m in "g1f3 f3g1 g8f6 f6g8".split() if m in position.legal_moves()), flush=True)'
ILLEGAL = 'print("bestmove e2e5", flush=True)'
CRASH = "os._exit(1)"
SILENT = "time.sleep(60)"
CHATTY = 'while True: print("info depth 1", flush=True)'
SLOW = "time.sleep(0.5); " + GOOD


def is_running(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


class EngineTestCase(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)

    def fake_engine(self, answer):
        path = self.folder / "engine.py"
        path.write_text(FAKE_ENGINE.replace("ANSWER", answer))
        path.chmod(0o755)
        return path

    def log(self):
        path = self.folder / "engine.py.log"
        return path.read_text().splitlines() if path.exists() else []

    def pids(self):
        return [int(line.split()[1]) for line in self.log() if line.startswith("pid ")]


class UciClientTest(EngineTestCase):
    def start(self, answer):
        engine = UciEngine(self.fake_engine(answer))
        self.addCleanup(engine.close)
        engine.start()
        return engine

    def test_commands_sent(self):
        engine = self.start(GOOD)
        engine.best_move(None, ["e2e4", "e7e5"], 50)
        engine.best_move("7k/8/8/8/8/8/8/K5R1 w - - 0 1", [], 50)
        engine.close()
        self.assertEqual(engine.process.returncode, 0)
        self.assertEqual(self.log()[1:], [
            "uci", "ucinewgame", "isready",
            "position startpos moves e2e4 e7e5", "go movetime 50",
            "position fen 7k/8/8/8/8/8/8/K5R1 w - - 0 1", "go movetime 50", "quit"])

    def test_crash(self):
        engine = self.start(CRASH)
        with self.assertRaises(EngineCrashed):
            engine.best_move(None, [], 50)
        with self.assertRaises(EngineCrashed):
            engine.best_move(None, [], 50)

    def test_silent_engine_times_out_and_is_killed(self):
        engine = self.start(SILENT)
        with self.assertRaises(EngineTimeout):
            engine.best_move(None, [], 10, grace=0.2)
        engine.close()
        self.assertFalse(is_running(engine.process.pid))

    def test_endless_info_lines_time_out(self):
        engine = self.start(CHATTY)
        with self.assertRaises(EngineTimeout):
            engine.best_move(None, [], 10, grace=0.2)

    def test_engine_behind_a_script_is_killed(self):
        script = self.folder / "engine.sh"
        script.write_text(f"#!/bin/sh\n'{self.fake_engine(SILENT)}'\nexit 0\n")
        script.chmod(0o755)
        engine = UciEngine(script)
        engine.start()
        with self.assertRaises(EngineTimeout):
            engine.best_move(None, [], 10, grace=0.2)
        engine.close()
        deadline = time.monotonic() + 5
        while is_running(self.pids()[0]) and time.monotonic() < deadline:
            time.sleep(0.01)
        self.assertFalse(is_running(self.pids()[0]))

    def test_cannot_start(self):
        with self.assertRaises(EngineCrashed):
            UciEngine(self.folder / "missing")

    def test_no_handshake(self):
        engine = UciEngine("/bin/cat")  # echoes "uci" but never says "uciok"
        self.addCleanup(engine.close)
        with self.assertRaises(EngineTimeout):
            engine.start(timeout=0.2)


class ServerTestCase(EngineTestCase):
    def serve(self, answer=GOOD, engine=None, move_grace=5.0):
        self.match = Match(engine or self.fake_engine(answer), move_grace=move_grace)
        self.server = Server(0, self.match)
        threading.Thread(target=self.server.serve_forever, args=(0.02,), daemon=True).start()
        self.addCleanup(self.stop)

    def stop(self):
        self.server.shutdown()
        self.server.server_close()
        self.match.close()

    def request(self, method, path, body=None, headers=None):
        connection = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=20)
        try:
            connection.request(method, path, body, headers or {})
            response = connection.getresponse()
            return response.status, response.read(), response.headers
        finally:
            connection.close()

    def post(self, path, data, expect=200):
        status, body, _ = self.request(
            "POST", path, json.dumps(data), {"Content-Type": "application/json"})
        result = json.loads(body)
        self.assertEqual(status, expect, result)
        if expect != 200:
            self.assertIsInstance(result["error"], str)
        return result

    def state(self):
        status, body, _ = self.request("GET", "/api/state")
        self.assertEqual(status, 200)
        return json.loads(body)


    def undo(self, expect=200):
        return self.post("/api/undo", {"ply": self.state()["ply"]}, expect)


class GameTest(ServerTestCase):
    def test_default_state(self):
        self.serve()
        state = self.state()
        self.assertEqual(set(state), {
            "gameId", "fen", "turn", "white", "black", "ply", "legalMoves", "moves",
            "sans", "check", "outcome", "canUndo"})
        self.assertEqual((state["white"], state["black"], state["turn"]), ("human", "engine", "white"))
        self.assertEqual((state["ply"], len(state["legalMoves"]), state["canUndo"]), (0, 20, False))

    def test_human_against_engine_and_undo(self):
        self.serve()
        state = self.post("/api/move", {"move": "e2e4", "ply": 0})
        self.assertEqual((state["sans"], state["turn"], state["canUndo"]), (["e4"], "black", True))
        state = self.post("/api/engine-move", {"ply": 1})
        self.assertEqual((state["ply"], state["turn"]), (2, "white"))
        state = self.undo()
        self.assertEqual((state["ply"], state["turn"]), (0, "white"))
        # Undo while it is the engine's turn takes back only the human's move.
        self.post("/api/move", {"move": "d2d4", "ply": 0})
        self.assertEqual(self.undo()["ply"], 0)
        self.undo(expect=409)

    def test_undo_as_black(self):
        self.serve()
        self.post("/api/new", {"white": "engine", "black": "human"})
        state = self.post("/api/engine-move", {"ply": 0})
        self.assertFalse(state["canUndo"])  # the human has not moved yet
        state = self.post("/api/move", {"move": state["legalMoves"][0], "ply": 1})
        state = self.post("/api/engine-move", {"ply": 2})
        self.assertEqual(self.undo()["ply"], 1)

    def test_undo_while_the_engine_thinks(self):
        self.serve(SLOW)
        self.post("/api/new", {"white": "engine", "black": "engine"})
        for ply in range(2):
            self.post("/api/engine-move", {"ply": ply})
        thinking = threading.Thread(target=self.post, args=("/api/engine-move", {"ply": 2}))
        thinking.start()
        while sum(line.startswith("go") for line in self.log()) < 3:
            time.sleep(0.01)
        self.assertEqual(self.post("/api/undo", {"ply": 2})["ply"], 1)
        thinking.join()

    def test_human_game_to_checkmate(self):
        self.serve()
        self.post("/api/new", {"white": "human", "black": "human"})
        for ply, move in enumerate(["f2f3", "e7e5", "g2g4", "d8h4"]):
            state = self.post("/api/move", {"move": move, "ply": ply})
        self.assertEqual(state["outcome"], {"result": "0-1", "reason": "checkmate"})
        self.assertEqual((state["check"], state["legalMoves"], state["sans"][-1]), ("e1", [], "Qh4#"))
        self.post("/api/move", {"move": "a2a3", "ply": 4}, expect=409)
        self.assertEqual(self.undo()["ply"], 3)
        self.assertEqual(self.pids(), [])  # no engine was needed

    def play_engine_game(self, fen=None):
        state = self.post("/api/new", {"white": "engine", "black": "engine", "fen": fen})
        while not state["outcome"]:
            state = self.post("/api/engine-move", {"ply": state["ply"]})
        # Replaying the moves must give the same position.
        position = Position.from_fen(fen) if fen else Position.from_fen(
            "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1")
        for move in state["moves"]:
            position = position.play(move)
        self.assertEqual(position.fen(), state["fen"])
        self.assertNotIn("engine", state["outcome"]["reason"])
        return state

    def test_engine_against_itself(self):
        self.serve(SHUFFLE)
        state = self.play_engine_game()
        self.assertEqual(state["outcome"], {"result": "1/2-1/2", "reason": "threefold repetition"})
        self.assertEqual(len(set(self.pids())), 2)

    def test_engine_game_from_fen(self):
        self.serve(GOOD)
        fen = "4k3/8/8/8/8/8/4P3/4K3 b - - 90 80"
        self.play_engine_game(fen)
        self.assertIn(f"position fen {fen}", self.log())

    @unittest.skipUnless(REAL_ENGINE.exists(), "build/chessbot is not built")
    def test_real_engine_against_itself(self):
        self.serve(engine=REAL_ENGINE)
        for _ in range(3):
            self.play_engine_game()


class BadEngineTest(ServerTestCase):
    def check_forfeit(self, answer, reason, move_grace=5.0):
        self.serve(answer, move_grace=move_grace)
        self.post("/api/move", {"move": "e2e4", "ply": 0})
        state = self.post("/api/engine-move", {"ply": 1})
        self.assertEqual(state["outcome"], {"result": "1-0", "reason": reason})
        self.assertEqual((state["ply"], state["legalMoves"]), (1, []))
        self.assertFalse(any(map(is_running, self.pids())))
        self.post("/api/engine-move", {"ply": 1}, expect=409)
        # Undo revives the game, and white loses if the white engine misbehaves.
        self.assertIsNone(self.undo()["outcome"])
        self.post("/api/new", {"white": "engine", "black": "human"})
        state = self.post("/api/engine-move", {"ply": 0})
        self.assertEqual(state["outcome"], {"result": "0-1", "reason": reason})

    def test_illegal_move(self):
        self.check_forfeit(ILLEGAL, "engine played an illegal move")

    def test_empty_bestmove(self):
        self.check_forfeit('print("bestmove", flush=True)', "engine played an illegal move")

    def test_crash(self):
        self.check_forfeit(CRASH, "engine crashed")

    def test_silent(self):
        self.check_forfeit(SILENT, "engine did not answer", move_grace=0.2)

    def test_new_game_interrupts_a_thinking_engine(self):
        self.serve(SILENT)
        self.post("/api/new", {"white": "engine", "black": "human"})
        thinking = threading.Thread(target=self.post, args=("/api/engine-move", {"ply": 0}))
        thinking.start()
        while not any(line.startswith("go") for line in self.log()):
            time.sleep(0.01)
        started = time.monotonic()
        state = self.post("/api/new", {"white": "human", "black": "human"})
        self.assertLess(time.monotonic() - started, 3)
        thinking.join()
        self.assertEqual((state["ply"], state["outcome"]), (0, None))
        self.assertIsNone(self.state()["outcome"])
        self.assertFalse(any(map(is_running, self.pids())))


class RequestTest(ServerTestCase):
    def setUp(self):
        super().setUp()
        self.serve()

    def test_refused_moves(self):
        self.post("/api/move", {"move": "e2e5", "ply": 0}, expect=400)
        self.post("/api/move", {"move": ["e2e4"], "ply": 0}, expect=400)
        self.post("/api/move", {"move": "e2e4"}, expect=400)
        self.post("/api/move", {"move": "e2e4", "ply": 1}, expect=409)
        self.post("/api/engine-move", {"ply": 0}, expect=409)  # human's turn
        self.post("/api/move", {"move": "e2e4", "ply": 0})
        self.post("/api/move", {"move": "e7e5", "ply": 1}, expect=409)  # engine's turn

    def test_refused_new_games_keep_the_current_one(self):
        self.post("/api/move", {"move": "e2e4", "ply": 0})
        before = self.state()
        self.post("/api/new", {"white": "human", "black": "robot"}, expect=400)
        self.post("/api/new", {"white": [], "black": "human"}, expect=400)
        self.post("/api/new", {"white": "human", "black": "human", "fen": "nonsense"}, expect=400)
        self.post("/api/new", {"white": "human", "black": "human", "fen": 5}, expect=400)
        self.assertEqual(self.state(), before)

    def test_simultaneous_moves_play_once(self):
        self.post("/api/move", {"move": "e2e4", "ply": 0})
        statuses = []

        def ask():
            statuses.append(self.request(
                "POST", "/api/engine-move", '{"ply": 1}', {"Content-Type": "application/json"})[0])

        threads = [threading.Thread(target=ask) for _ in range(5)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(sorted(statuses), [200, 409, 409, 409, 409])
        self.assertEqual(self.state()["ply"], 2)

    def test_bad_bodies(self):
        json_type = {"Content-Type": "application/json"}
        for body in ("", "{", "[]", b"\xff"):
            self.assertEqual(self.request("POST", "/api/undo", body, json_type)[0], 400)
        self.assertEqual(self.request("POST", "/api/undo", "{}")[0], 415)
        self.assertEqual(self.request("POST", "/api/undo", "{}", {"Content-Type": "text/plain"})[0], 415)
        self.assertEqual(self.request("POST", "/api/undo", None, {**json_type, "Content-Length": "-1"})[0], 400)
        self.assertEqual(self.request("POST", "/api/undo", None, {**json_type, "Content-Length": "99999999"})[0], 413)

    def test_only_known_paths(self):
        for path in ("/server.py", "/../server.py", "/%2e%2e/server.py", "/web/app.js", "/api/move"):
            self.assertEqual(self.request("GET", path)[0], 404, path)
        self.post("/api/nothing", {}, expect=404)

    def test_host_header(self):
        port = self.server.server_port
        for host in ("localhost", f"localhost:{port}", f"127.0.0.1:{port}"):
            self.assertEqual(self.request("GET", "/api/state", headers={"Host": host})[0], 200)
        for host in ("evil.example", "localhost.evil.example", "evil.example:8000", "", "["):
            self.assertEqual(self.request("GET", "/api/state", headers={"Host": host})[0], 403, host)
            status = self.request("POST", "/api/undo", "{}", {"Host": host, "Content-Type": "application/json"})[0]
            self.assertEqual(status, 403)

    @unittest.skipUnless((ROOT / "interface/web/index.html").exists(), "the web page is not written yet")
    def test_static_files(self):
        for path, content_type in (("/", "text/html"), ("/style.css", "text/css"), ("/app.js", "text/javascript")):
            status, body, headers = self.request("GET", path)
            self.assertEqual((status, headers.get_content_type()), (200, content_type))
            self.assertTrue(body)


class CommandLineTest(EngineTestCase):
    def run_server(self, *arguments):
        process = subprocess.Popen(
            [sys.executable, str(ROOT / "interface" / "server.py"), *map(str, arguments)],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.addCleanup(process.communicate)
        self.addCleanup(process.kill)
        return process

    def test_engine_not_built(self):
        process = self.run_server("--engine", self.folder / "missing")
        _, errors = process.communicate(timeout=10)
        self.assertEqual(process.returncode, 1)
        self.assertIn("make", errors)

    def test_port_taken(self):
        with socket.create_server(("127.0.0.1", 0)) as taken:
            port = taken.getsockname()[1]
            _, errors = self.run_server(
                "--engine", self.fake_engine(GOOD), "--port", port).communicate(timeout=10)
        self.assertIn(f"Cannot use port {port}", errors)
        self.assertNotIn("Traceback", errors)

    def check_stop(self, signal_number, answer, wait_for_reply):
        process = self.run_server("--engine", self.fake_engine(answer), "--port", 0)
        port = int(process.stdout.readline().split("127.0.0.1:")[1].split()[0])
        json_type = {"Content-Type": "application/json"}
        connection = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        self.addCleanup(connection.close)
        connection.request("POST", "/api/new", '{"white": "engine", "black": "human"}', json_type)
        connection.getresponse().read()
        connection.request("POST", "/api/engine-move", '{"ply": 0}', json_type)
        if wait_for_reply:
            connection.getresponse().read()
        while not any(line.startswith("go") for line in self.log()):
            time.sleep(0.01)
        self.assertTrue(is_running(self.pids()[0]))
        process.send_signal(signal_number)
        _, errors = process.communicate(timeout=10)
        self.assertEqual((process.returncode, errors), (0, ""))
        self.assertFalse(is_running(self.pids()[0]))

    def test_ctrl_c_stops_the_engine(self):
        self.check_stop(signal.SIGINT, GOOD, wait_for_reply=True)

    def test_ctrl_c_while_the_engine_thinks(self):
        self.check_stop(signal.SIGINT, SILENT, wait_for_reply=False)

    def test_kill_stops_the_engine(self):
        self.check_stop(signal.SIGTERM, GOOD, wait_for_reply=True)

    def test_closing_the_terminal_stops_the_engine(self):
        self.check_stop(signal.SIGHUP, SILENT, wait_for_reply=False)


if __name__ == "__main__":
    unittest.main()
