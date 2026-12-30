"""Checks the engine's rules of chess (engine/game/) through `go perft`."""
import subprocess
import unittest
from pathlib import Path

ENGINE = Path(__file__).resolve().parent.parent / "build" / "chessbot"
START = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"

# (name, FEN, depth, nodes) from https://www.chessprogramming.org/Perft_Results
PUBLISHED = [
    ("1: start", START, 7, 3_195_901_860),
    ("2: kiwipete", "r3k2r/p1ppqpb1/bn2pnp1/3PN3/1p2P3/2N2Q1p/PPPBBPPP/R3K2R w KQkq -",
     5, 193_690_690),
    ("3", "8/2p5/3p4/KP5r/1R3p1k/8/4P1P1/8 w - - 0 1", 7, 178_633_661),
    ("4", "r3k2r/Pppp1ppp/1b3nbN/nP6/BBP1P3/q4N2/Pp1P2PP/R2Q1RK1 w kq - 0 1", 6, 706_045_033),
    ("4 mirrored", "r2q1rk1/pP1p2pp/Q4n2/bbp1p3/Np6/1B3NBn/pPPP1PPP/R3K2R b KQ - 0 1",
     6, 706_045_033),
    ("5", "rnbq1k1r/pp1Pbppp/2p5/8/2B5/8/PPP1NnPP/RNBQK2R w KQ - 1 8", 5, 89_941_194),
    ("6", "r4rk1/1pp1qppp/p1np1n2/2b1p1B1/2B1P1b1/P1NP1N2/1PP1QPPP/R4RK1 w - - 0 10",
     5, 164_075_551),
]

# Small positions that each stress one rule, with widely used node counts.
SPECIAL = [
    ("en passant uncovers a rook", "3k4/3p4/8/K1P4r/8/8/8/8 b - - 0 1", 6, 1_134_888),
    ("en passant uncovers a bishop", "8/b2p2k1/8/2P5/8/4K3/8/8 b - - 0 1", 6, 1_015_133),
    ("en passant out of check", "8/8/1k6/2b5/2pP4/8/5K2/8 b - d3 0 1", 6, 1_440_467),
    ("castling gives check, kingside", "5k2/8/8/8/8/8/8/4K2R w K - 0 1", 6, 661_072),
    ("castling gives check, queenside", "3k4/8/8/8/8/8/8/R3K3 w Q - 0 1", 6, 803_711),
    ("castling rights lost", "r3k2r/1b4bq/8/8/8/8/7B/R3K2R w KQkq - 0 1", 4, 1_274_206),
    ("castling through check", "r3k2r/8/3Q4/8/8/5q2/8/R3K2R b KQkq - 0 1", 4, 1_720_476),
    ("promotion out of check", "2K2r2/4P3/8/8/8/8/8/3k4 w - - 0 1", 6, 3_821_001),
    ("discovered check", "8/8/1P2K3/8/2n5/1q6/8/5k2 b - - 0 1", 5, 1_004_658),
    ("promotion gives check", "4k3/1P6/8/8/8/8/K7/8 w - - 0 1", 6, 217_342),
    ("underpromotion", "8/P1k5/K7/8/8/8/8/8 w - - 0 1", 6, 92_683),
    ("stalemate", "K1k5/8/P7/8/8/8/8/8 w - - 0 1", 6, 2_217),
    ("double check", "8/8/2k5/5q2/5n2/8/5K2/8 b - - 0 1", 4, 23_527),
]

INVALID_FENS = [
    ("too few squares", "8/8/8/8/8/8/8/K1k4 w - - 0 1"),
    ("too many squares", "9/8/8/8/8/8/8/K1k5 w - - 0 1"),
    ("too many ranks", "8/8/8/8/8/8/8/8/K1k5 w - - 0 1"),
    ("unknown piece", "8/8/8/8/8/8/8/K1k4x w - - 0 1"),
    ("no king", "8/8/8/8/8/8/8/K7 w - - 0 1"),
    ("two kings", "8/8/8/8/8/8/8/K1k1K3 w - - 0 1"),
    ("pawn on the last rank", "P7/8/8/8/8/8/8/K1k5 w - - 0 1"),
    ("too many pieces", "QQQQQQQQ/QQQQQQQQ/8/8/8/8/8/K1k5 w - - 0 1"),
    ("side to move can take the king", "4k3/8/8/8/8/8/8/K3R3 w - - 0 1"),
    ("bad side", "4k3/8/8/8/8/8/8/4K3 x - - 0 1"),
    ("bad castling", "4k3/8/8/8/8/8/8/4K3 w what - 0 1"),
    ("bad en passant", "4k3/8/8/8/8/8/8/4K3 w - e9 0 1"),
    ("negative clock", "4k3/8/8/8/8/8/8/4K3 w - - -1 1"),
    ("clock that would overflow", "4k3/8/8/8/8/8/8/4K3 w - - 2147483647 1"),
    ("extra field", "4k3/8/8/8/8/8/8/4K3 w - - 0 1 extra"),
]


def setUpModule():
    # One engine for all tests: starting it takes longer than most of them.
    global engine
    engine = subprocess.Popen([ENGINE], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)


def tearDownModule():
    engine.communicate("quit\n", timeout=10)


def perft(position, depth):
    """Returns ({move: count}, total) for a UCI position such as "startpos"."""
    # The engine ignores an invalid position, which leaves it at startpos here.
    engine.stdin.write(f"position startpos\nposition {position}\ngo perft {depth}\n")
    engine.stdin.flush()
    counts = {}
    for line in engine.stdout:
        name, _, value = line.partition(": ")
        if name == "Nodes searched":
            return counts, int(value)
        if value.strip().isdigit():
            counts[name] = int(value)
    raise RuntimeError("the engine stopped")


def legal_moves(fen, *played):
    position = f"fen {fen}"
    if played:
        position += " moves " + " ".join(played)
    return set(perft(position, 1)[0])


class PerftTest(unittest.TestCase):
    def check_counts(self, cases):
        for name, fen, depth, expected in cases:
            with self.subTest(name):
                counts, total = perft(f"fen {fen}", depth)
                self.assertEqual(total, expected)
                self.assertEqual(sum(counts.values()), expected)

    def test_published_positions(self):
        self.check_counts(PUBLISHED)

    def test_special_positions(self):
        self.check_counts(SPECIAL)


class LegalMovesTest(unittest.TestCase):
    def test_pinned_piece_stays_on_the_pin_line(self):
        moves = legal_moves("4r2k/8/8/8/8/8/4R3/4K3 w - - 0 1")
        rook_moves = {m for m in moves if m.startswith("e2")}
        self.assertEqual(rook_moves, {"e2e3", "e2e4", "e2e5", "e2e6", "e2e7", "e2e8"})

    def test_only_the_king_moves_in_double_check(self):
        # Rook e8 and knight f3 both give check; the queen could take either one.
        moves = legal_moves("4r2k/8/8/8/Q7/5n2/8/4K3 w - - 0 1")
        self.assertEqual(moves, {"e1d1", "e1f1", "e1f2"})

    def test_king_cannot_retreat_along_the_checking_line(self):
        self.assertNotIn("e2e1", legal_moves("4r2k/8/8/8/8/8/4K3/8 w - - 0 1"))

    def test_en_passant_cannot_uncover_a_check_along_the_rank(self):
        fen = "7k/8/8/K2pP2r/8/8/8/8 w - d6 0 1"
        self.assertNotIn("e5d6", legal_moves(fen))
        self.assertIn("e5d6", legal_moves(fen.replace("r", "n")))

    def test_en_passant_can_take_the_checking_pawn(self):
        moves = legal_moves("7k/3p4/8/4P3/4K3/8/8/8 b - - 0 1", "d7d5")
        self.assertIn("e5d6", moves)

    def test_en_passant_lasts_one_move(self):
        moves = legal_moves("7k/3p4/8/4P3/8/8/8/K7 b - - 0 1", "d7d5", "a1a2", "h8h7")
        self.assertNotIn("e5d6", moves)

    def test_castling_squares(self):
        cases = [
            ("both sides", "7k/7p/8/8/8/8/8/R3K2R", {"e1g1", "e1c1"}),
            ("in check", "4r2k/7p/8/8/8/8/8/R3K2R", set()),
            ("through check", "5r1k/7p/8/8/8/8/8/R3K2R", {"e1c1"}),
            ("into check", "6rk/7p/8/8/8/8/8/R3K2R", {"e1c1"}),
            ("b1 may be attacked", "1r5k/7p/8/8/8/8/8/R3K2R", {"e1g1", "e1c1"}),
            ("b1 must be empty", "7k/7p/8/8/8/8/8/RN2K2R", {"e1g1"}),
        ]
        for name, pieces, expected in cases:
            with self.subTest(name):
                moves = legal_moves(f"{pieces} w KQ - 0 1")
                self.assertEqual(moves & {"e1g1", "e1c1"}, expected)

    def test_castling_right_is_lost_when_the_rook_is_captured(self):
        # The rook on h1 is captured, then another rook takes its place.
        moves = legal_moves("7k/7p/8/8/8/6n1/7R/R3K2R b KQ - 0 1",
                            "g3h1", "h2h1", "h7h6")
        self.assertEqual(moves & {"e1g1", "e1c1"}, {"e1c1"})

    def test_promotion_by_push_and_capture(self):
        moves = legal_moves("1n5k/P7/8/8/8/8/8/K7 w - - 0 1")
        expected = {to + piece for to in ("a7a8", "a7b8") for piece in "qrbn"}
        self.assertEqual({m for m in moves if m.startswith("a7")}, expected)

    def test_checkmate_and_stalemate_have_no_moves(self):
        self.assertEqual(legal_moves("R5k1/5ppp/8/8/8/8/8/K7 b - - 0 1"), set())
        self.assertEqual(legal_moves("7k/5Q2/6K1/8/8/8/8/8 b - - 0 1"), set())

    def test_position_with_the_most_legal_moves(self):
        fen = "R6R/3Q4/1Q4Q1/4Q3/2Q4Q/Q4Q2/pp1Q4/kBNN1KB1 w - - 0 1"
        self.assertEqual(len(legal_moves(fen)), 218)


class FenTest(unittest.TestCase):
    def test_invalid_fen_is_ignored(self):
        start_moves = set(perft("startpos", 1)[0])
        for name, fen in INVALID_FENS:
            with self.subTest(name):
                self.assertEqual(legal_moves(fen), start_moves)

    def test_move_counters_may_be_left_out(self):
        self.assertEqual(len(legal_moves("4k3/8/8/8/8/8/8/4K3 w - -")), 5)

    def test_impossible_castling_right_is_dropped(self):
        self.assertNotIn("e1g1", legal_moves("4k3/8/8/8/8/8/8/4K3 w KQkq - 0 1"))


if __name__ == "__main__":
    unittest.main()
