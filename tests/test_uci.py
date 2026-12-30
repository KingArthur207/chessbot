"""Talks to the engine binary over stdin/stdout, as a chess GUI would."""
import os
import queue
import subprocess
import threading
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# Set CHESSBOT to test another build, for example one with sanitizers.
ENGINE = os.environ.get("CHESSBOT", os.path.join(ROOT, "build", "chessbot"))

CHECKMATE = "position startpos moves f2f3 e7e5 g2g4 d8h4"
STALEMATE = "position fen 7k/5Q2/6K1/8/8/8/8/8 b - - 0 1"
ONE_MOVE = "position fen 7k/8/5K2/6R1/8/8/8/8 b - - 0 1"  # only h8h7 is legal
START_MOVES = {f + "2" + f + r for f in "abcdefgh" for r in "34"} | {
    "b1a3", "b1c3", "g1f3", "g1h3"}


class UciTest(unittest.TestCase):
    def setUp(self):
        self.process = subprocess.Popen(
            [ENGINE], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE)
        self.lines = queue.Queue()
        self.reader = threading.Thread(target=self.read_output)
        self.reader.start()

    def read_output(self):
        for line in self.process.stdout:
            line = line.decode().rstrip("\n")
            # Search progress is optional, so no test depends on it.
            if not line.startswith("info ") or line.startswith("info string"):
                self.lines.put(line)

    def tearDown(self):
        if self.process.poll() is None:
            self.process.kill()
        self.process.wait()
        self.reader.join()
        errors = self.process.stderr.read().decode()
        for stream in (self.process.stdin, self.process.stdout, self.process.stderr):
            stream.close()
        self.assertEqual(errors, "")

    def send(self, *lines):
        self.send_raw("".join(line + "\n" for line in lines))

    def send_raw(self, text):
        self.process.stdin.write(text.encode())
        self.process.stdin.flush()

    def read(self):
        return self.lines.get(timeout=10)

    def read_until(self, prefix):
        """All lines up to and including the first that starts with prefix."""
        lines = [self.read()]
        while not lines[-1].startswith(prefix):
            lines.append(self.read())
        return lines

    def best_move(self):
        return self.read_until("bestmove")[-1].split()[1]

    def assert_silent(self, seconds=0.15):
        with self.assertRaises(queue.Empty):
            self.fail("unexpected: " + self.lines.get(timeout=seconds))

    def assert_exits(self):
        self.assertEqual(self.process.wait(timeout=5), 0)
        self.reader.join()

    # Basics

    def test_handshake(self):
        self.send("uci")
        lines = self.read_until("uciok")
        self.assertTrue(lines[0].startswith("id name "))
        self.assertTrue(lines[1].startswith("id author "))
        self.assertEqual(lines[2:], ["uciok"])

    def test_isready(self):
        self.send("isready")
        self.assertEqual(self.read(), "readyok")

    def test_plays_a_legal_move(self):
        self.send("go movetime 10")  # no position yet: the starting position
        self.assertIn(self.best_move(), START_MOVES)

    def test_every_go_argument(self):
        self.send("position startpos", "go wtime 1000 btime 1000 winc 10 binc 10 "
                  "movestogo 40 depth 1 nodes 100 mate 1 movetime 10", "stop")
        self.assertIn(self.best_move(), START_MOVES)

    def test_position_with_moves(self):
        # After these moves Black is in check and must take the queen.
        self.send("position startpos moves e2e4 e7e5 d1h5 g8f6 h5f7", "go movetime 10")
        self.assertEqual(self.best_move(), "e8f7")

    def test_castling_en_passant_and_promotion(self):
        for position in (
                "position fen 4k3/8/8/8/8/8/8/4K2R w K - 0 1 moves e1g1",
                "position fen 4k3/8/8/3pP3/8/8/8/4K3 w - d6 0 1 moves e5d6",
                "position fen 7k/P7/8/8/8/8/8/K7 w - - 0 1 moves a7a8n"):
            self.send(position, "isready")
            self.assertEqual(self.read(), "readyok", position)

    def test_searchmoves(self):
        for _ in range(5):
            self.send("position startpos", "go searchmoves g1f3 g1f3 movetime 10")
            self.assertEqual(self.best_move(), "g1f3")

    def test_illegal_searchmove_is_ignored(self):
        self.send("go searchmoves e2e5 g1f3 movetime 10")
        self.assertEqual(self.read(), "info string ignored illegal searchmove e2e5")
        self.assertEqual(self.best_move(), "g1f3")

    def test_many_repeated_searchmoves(self):
        self.send("go searchmoves " + "e2e4 " * 1000 + "movetime 10")
        self.assertEqual(self.best_move(), "e2e4")

    def test_no_legal_moves(self):
        for position in (CHECKMATE, STALEMATE):
            self.send(position, "go movetime 10")
            self.assertEqual(self.best_move(), "0000")

    def test_perft(self):
        self.send("position startpos", "go perft 3")
        lines = self.read_until("Nodes searched")
        self.assertEqual(lines[-1], "Nodes searched: 8902")
        counts = dict(line.split(": ") for line in lines[:-1])
        self.assertEqual(set(counts), START_MOVES)
        self.assertEqual(sum(map(int, counts.values())), 8902)

    def test_perft_edge_cases(self):
        self.send("go perft 0")
        self.assertEqual(self.read(), "Nodes searched: 1")
        self.send("go perft", "go perft x", "go perft -1", "go perft 4294967296")
        for _ in range(4):
            self.assertEqual(self.read(), "info string usage: go perft <depth>")
        self.send(CHECKMATE, "go perft 2")
        self.assertEqual(self.read(), "Nodes searched: 0")

    # Bad input

    def test_bad_positions_keep_the_previous_one(self):
        for bad in ("position fen nonsense w - - 0 1", "position fen", "position",
                    "position somewhere", "position fen 8/8/8/8/8/8/8/8 w - - 0 1",
                    "position startpos moves e2e4 e2e4", "position startpos moves 0000"):
            self.send(ONE_MOVE, bad)
            self.assertTrue(self.read().startswith("info string ignored position"), bad)
            self.send("go movetime 10")
            self.assertEqual(self.best_move(), "h8h7", bad)

    def test_unknown_words_are_skipped(self):
        self.send("hello", "", "joho isready", "setoption name go value quit",
                  "register later", "debug on", "debug", "isready")
        self.assertEqual([self.read(), self.read()], ["readyok"] * 2)
        self.send(ONE_MOVE, "go nonsense movetime x depth")
        self.send("stop")
        self.assertEqual(self.best_move(), "h8h7")

    def test_whitespace_and_line_endings(self):
        self.send_raw("  \t isready \r\n\r\n")
        self.assertEqual(self.read(), "readyok")
        self.send_raw("position \t startpos   moves  e2e4\te7e5  d1h5 g8f6 h5f7 \r\n"
                      "\tgo   movetime  10\r\n")
        self.assertEqual(self.best_move(), "e8f7")

    # Timing

    def test_infinite_waits_for_stop(self):
        for position, moves in (("position startpos", START_MOVES), (CHECKMATE, {"0000"})):
            self.send(position, "go infinite")
            self.assert_silent()
            self.send("isready")
            self.assertEqual(self.read(), "readyok")
            self.send("ponderhit")
            self.assert_silent()
            self.send("stop")
            self.assertIn(self.best_move(), moves)
        self.assert_silent()

    def test_ponder_waits_for_ponderhit_or_stop(self):
        for command in ("ponderhit", "stop"):
            self.send(ONE_MOVE, "go ponder movetime 10")
            self.assert_silent()
            self.send(command)
            self.assertEqual(self.best_move(), "h8h7")
        self.assert_silent()

    def test_ponder_and_infinite_wait_for_stop(self):
        self.send(ONE_MOVE, "go ponder infinite", "ponderhit")
        self.assert_silent()
        self.send("stop")
        self.assertEqual(self.best_move(), "h8h7")

    def test_commands_at_the_wrong_time(self):
        self.send("stop", "ponderhit", "isready")
        self.assertEqual(self.read(), "readyok")
        self.send(ONE_MOVE, "go infinite", "go infinite", "ucinewgame", "go perft 1")
        self.assertEqual([self.read() for _ in range(3)], [
            "info string ignored go during a search",
            "info string ignored ucinewgame during a search",
            "info string ignored go during a search"])
        self.send(CHECKMATE)  # applies to the next search only
        self.send("stop", "stop", "ponderhit")
        self.assertEqual(self.best_move(), "h8h7")
        self.assert_silent()
        self.send("go movetime 10")
        self.assertEqual(self.best_move(), "0000")

    def test_new_game_after_stop_waits_for_the_search(self):
        self.send(ONE_MOVE, "go infinite", "stop", "ucinewgame", "go movetime 10")
        self.assertEqual(self.best_move(), "h8h7")
        self.assertIn(self.best_move(), START_MOVES)

    def test_one_bestmove_per_go(self):
        count = 200
        for _ in range(count):  # sent without waiting for the answers
            self.send(ONE_MOVE, "go infinite", "stop", "isready")
        answers = [self.read() for _ in range(2 * count)]
        self.assertEqual(answers.count("bestmove h8h7"), count)
        self.assertEqual(answers.count("readyok"), count)
        self.assert_silent()

    def test_next_go_right_after_bestmove(self):
        for _ in range(200):
            self.send("go movetime 1")
            self.assertTrue(self.read().startswith("bestmove "))

    # Leaving

    def test_quit(self):
        self.send("quit")
        self.assert_exits()

    def test_quit_during_a_search(self):
        self.send("go infinite", "quit")
        self.assert_exits()
        self.assertIn(self.best_move(), START_MOVES)

    def test_end_of_input_during_a_search(self):
        self.send("go infinite")
        self.process.stdin.close()
        self.assert_exits()
        self.assertIn(self.best_move(), START_MOVES)


if __name__ == "__main__":
    unittest.main()
