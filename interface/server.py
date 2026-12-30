"""Local web server for playing against the engine: python3 interface/server.py"""

import argparse
import json
import os
import signal
import sys
import threading
from contextlib import suppress
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from rules import START_FEN, Game, Position
from uci_client import MOVE_GRACE, START_TIMEOUT, EngineCrashed, EngineTimeout, UciEngine

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "interface" / "web"
HOST = "127.0.0.1"
MOVETIME_MS = 100
MAX_BODY = 10_000  # bytes

STATIC_FILES = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/style.css": ("style.css", "text/css; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
}


class RequestError(Exception):
    """A request we refuse, with the HTTP status to answer."""

    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


class Match:
    """The one game being played, its two players and their engine processes.

    Every request holds the lock for its whole duration, engine thinking included.
    """

    def __init__(self, engine_path, start_timeout=START_TIMEOUT, move_grace=MOVE_GRACE):
        self.engine_path = engine_path
        self.start_timeout = start_timeout
        self.move_grace = move_grace
        self.lock = threading.Lock()
        self.closed = False
        self.engines = {}  # "white"/"black" -> UciEngine, started on its first move
        self.game_id = 0
        self.new_game("human", "engine")

    # Requests. Each returns the new state.

    def new_game(self, white, black, fen=None):
        if white not in ("human", "engine") or black not in ("human", "engine"):
            raise RequestError(400, 'white and black must be "human" or "engine"')
        if fen is not None and not isinstance(fen, str):
            raise RequestError(400, "fen must be a string")
        try:
            game = Game(Position.from_fen(fen).fen() if fen else START_FEN)
        except ValueError as error:
            raise RequestError(400, f"invalid FEN: {error}") from error

        self._stop_engines()  # before locking, to interrupt an engine that is thinking
        with self.lock:
            self._stop_engines()  # again, in case one was started in between
            self.game = game
            self.players = {"white": white, "black": black}
            self.forfeit = None  # outcome set when an engine misbehaves
            self.game_id += 1
            return self._state()

    def state(self):
        with self.lock:
            return self._state()

    def human_move(self, move, ply):
        with self.lock:
            self._check_turn("human", ply)
            if move not in self.game.position.legal_moves():
                raise RequestError(400, f"illegal move: {move}")
            self.game.play(move)
            return self._state()

    def engine_move(self, ply):
        with self.lock:
            self._check_turn("engine", ply)
            side = self.game.position.turn
            try:
                move = self._ask_engine(side)
                if move in self.game.position.legal_moves():
                    self.game.play(move)
                else:
                    self._forfeit(side, "engine played an illegal move")
            except EngineCrashed:
                self._forfeit(side, "engine crashed")
            except EngineTimeout:
                self._forfeit(side, "engine did not answer")
            return self._state()

    def undo(self, ply):
        with self.lock:
            self._check_ply(ply, len(self.game.moves) - 1)
            # The engine may have moved while this request waited for the lock.
            # The player did not see that move, so it does not count.
            while len(self.game.moves) > ply:
                self.game.undo()
            if not self._can_undo():
                raise RequestError(409, "nothing to undo")
            for _ in range(self._undo_plies()):
                self.game.undo()
            self.forfeit = None
            return self._state()

    def close(self):
        """Stop the engines for good."""
        self.closed = True
        self._stop_engines()
        with self.lock:
            self._stop_engines()

    # Helpers. Called with the lock held, except _stop_engines.

    def _outcome(self):
        return self.forfeit or self.game.outcome()

    def _check_ply(self, ply, oldest=None):
        """Refuse a request made for another point in the game."""
        current = len(self.game.moves)
        if type(ply) is not int:
            raise RequestError(400, "ply must be a number")
        if not (current if oldest is None else oldest) <= ply <= current:
            raise RequestError(409, "the game has changed since this request was made")

    def _check_turn(self, player, ply):
        self._check_ply(ply)
        if self._outcome():
            raise RequestError(409, "the game is over")
        if self.players[self.game.position.turn] != player:
            raise RequestError(409, f"it is not the {player}'s turn")

    def _ask_engine(self, side):
        if self.closed:
            raise EngineCrashed("the server is shutting down")
        engine = self.engines.get(side)
        if engine is None:
            engine = self.engines[side] = UciEngine(self.engine_path)
            engine.start(self.start_timeout)
        fen = None if self.game.start_fen == START_FEN else self.game.start_fen
        return engine.best_move(fen, self.game.moves, MOVETIME_MS, self.move_grace)

    def _forfeit(self, side, reason):
        self.forfeit = {"result": "0-1" if side == "white" else "1-0", "reason": reason}
        engine = self.engines.pop(side, None)  # undo then starts a fresh one
        if engine:
            engine.close()

    def _stop_engines(self):
        for side in ("white", "black"):
            engine = self.engines.pop(side, None)
            if engine:
                engine.close()

    def _undo_plies(self):
        """One ply, or two when that is what returns the turn to the human."""
        turn = self.game.position.turn
        opponent = "black" if turn == "white" else "white"
        human_waits = self.players[turn] == "human" and self.players[opponent] == "engine"
        return 2 if human_waits else 1

    def _can_undo(self):
        return len(self.game.moves) >= self._undo_plies()

    def _state(self):
        position = self.game.position
        outcome = self._outcome()
        return {
            "gameId": self.game_id,
            "fen": position.fen(),
            "turn": position.turn,
            "white": self.players["white"],
            "black": self.players["black"],
            "ply": len(self.game.moves),
            "legalMoves": [] if outcome else position.legal_moves(),
            "moves": list(self.game.moves),
            "sans": list(self.game.sans),
            "check": position.king_square() if position.in_check() else None,
            "outcome": outcome,
            "canUndo": self._can_undo(),
        }


class Handler(BaseHTTPRequestHandler):
    timeout = 10  # seconds a connection may stay idle

    def do_GET(self):
        self._answer(self._get)

    def do_POST(self):
        self._answer(self._post)

    def _get(self):
        self._check_host()
        path = urlsplit(self.path).path
        if path == "/api/state":
            return self._json(self.server.match.state())
        if path in STATIC_FILES:
            name, content_type = STATIC_FILES[path]
            return (WEB / name).read_bytes(), content_type
        raise RequestError(404, "not found")

    def _post(self):
        body = self._read_body()
        self._check_host()
        # Other websites cannot send this type to us without the browser asking first.
        if self.headers.get_content_type() != "application/json":
            raise RequestError(415, "Content-Type must be application/json")
        try:
            data = json.loads(body)
        except ValueError as error:
            raise RequestError(400, "the body is not valid JSON") from error
        if not isinstance(data, dict):
            raise RequestError(400, "the body must be a JSON object")

        match = self.server.match
        path = urlsplit(self.path).path
        if path == "/api/new":
            return self._json(match.new_game(data.get("white"), data.get("black"), data.get("fen")))
        if path == "/api/move":
            return self._json(match.human_move(data.get("move"), data.get("ply")))
        if path == "/api/engine-move":
            return self._json(match.engine_move(data.get("ply")))
        if path == "/api/undo":
            return self._json(match.undo(data.get("ply")))
        raise RequestError(404, "not found")

    def _check_host(self):
        """Refuse other host names, so a website cannot reach us through its own DNS."""
        try:
            name = urlsplit("//" + self.headers.get("Host", "")).hostname
        except ValueError:
            name = None
        if name not in ("localhost", "127.0.0.1"):
            raise RequestError(403, "this server only answers to localhost")

    def _read_body(self):
        length = self.headers.get("Content-Length", "0")
        if not (length.isascii() and length.isdigit()):
            raise RequestError(400, "bad Content-Length")
        if int(length) > MAX_BODY:
            raise RequestError(413, "the body is too large")
        return self.rfile.read(int(length))

    @staticmethod
    def _json(data):
        return json.dumps(data).encode(), "application/json"

    def _answer(self, handle):
        """Run a handler and send what it returns, or the error it raises."""
        status = 200
        try:
            content, content_type = handle()
        except RequestError as error:
            status = error.status
            content, content_type = self._json({"error": str(error)})
        except Exception as error:
            self.log_error("%s: %r", self.path, error)
            status = 500
            content, content_type = self._json({"error": "internal server error"})
        with suppress(ConnectionError):  # the browser may have left
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(content)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(content)

    def log_request(self, code="-", size="-"):
        """Keep the terminal quiet; errors are still logged."""


class Server(ThreadingHTTPServer):
    allow_reuse_port = False  # so a second server on the same port fails

    def __init__(self, port, match):
        super().__init__((HOST, port), Handler)
        self.match = match


def main():
    parser = argparse.ArgumentParser(description="Play chess against a UCI engine in the browser.")
    parser.add_argument("--engine", type=Path, default=ROOT / "build" / "chessbot", help="UCI engine to run")
    parser.add_argument("--port", type=int, default=8000)
    options = parser.parse_args()

    engine = options.engine.absolute()
    if not (engine.is_file() and os.access(engine, os.X_OK)):
        sys.exit(f"No engine at {engine}\nBuild it first by running: make")
    try:
        server = Server(options.port, Match(engine))
    except (OSError, OverflowError) as error:
        sys.exit(f"Cannot use port {options.port}: {error}\nTry another one, for example: --port 8001")

    # Treat "kill" and closing the terminal like Ctrl-C, so the engines always stop.
    # SIGINT is set too because background jobs start with it ignored.
    for stop_signal in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
        signal.signal(stop_signal, signal.default_int_handler)
    try:
        print(f"Play at http://{HOST}:{server.server_port} (Ctrl-C to stop)", flush=True)
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping.")
    finally:
        server.server_close()
        server.match.close()


if __name__ == "__main__":
    main()
