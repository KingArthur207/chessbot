"""Tests for interface/rules.py, the Python referee."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "interface"))

from rules import START_FEN, Game, Position


def moves_from(fen, square):
    """The legal moves of the piece on this square, as a set."""
    return {move for move in Position.from_fen(fen).legal_moves() if move[:2] == square}


def perft(position, depth):
    """How many move sequences of this length exist."""
    moves = position.legal_moves()
    if depth == 1:
        return len(moves)
    return sum(perft(position.play(move), depth - 1) for move in moves)


class PerftTest(unittest.TestCase):
    """Move counts from https://www.chessprogramming.org/Perft_Results"""

    def check(self, fen, counts):
        position = Position.from_fen(fen)
        for depth, expected in enumerate(counts, start=1):
            self.assertEqual(perft(position, depth), expected, f"depth {depth}")

    def test_start(self):
        self.check(START_FEN, [20, 400, 8902, 197281])

    def test_position_2_kiwipete(self):
        self.check("r3k2r/p1ppqpb1/bn2pnp1/3PN3/1p2P3/2N2Q1p/PPPBBPPP/R3K2R w KQkq -",
                   [48, 2039, 97862])

    def test_position_3(self):
        self.check("8/2p5/3p4/KP5r/1R3p1k/8/4P1P1/8 w - - 0 1", [14, 191, 2812, 43238])

    def test_position_4(self):
        self.check("r3k2r/Pppp1ppp/1b3nbN/nP6/BBP1P3/q4N2/Pp1P2PP/R2Q1RK1 w kq - 0 1",
                   [6, 264, 9467, 422333])

    def test_position_5(self):
        self.check("rnbq1k1r/pp1Pbppp/2p5/8/2B5/8/PPP1NnPP/RNBQK2R w KQ - 1 8",
                   [44, 1486, 62379])

    def test_position_6(self):
        self.check("r4rk1/1pp1qppp/p1np1n2/2b1p1B1/2B1P1b1/P1NP1N2/1PP1QPPP/R4RK1 w - - 0 10",
                   [46, 2079, 89890])


class FenTest(unittest.TestCase):
    def test_round_trip(self):
        for fen in (START_FEN,
                    "r3k2r/8/8/8/8/8/8/R3K2R b Kq - 12 34",
                    "4k3/8/8/3pP3/8/8/8/4K3 w - d6 0 2"):
            self.assertEqual(Position.from_fen(fen).fen(), fen)

    def test_after_moves(self):
        position = Position.from_fen(START_FEN)
        for move, fen in (
                ("e2e4", "rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq e3 0 1"),
                ("c7c5", "rnbqkbnr/pp1ppppp/8/2p5/4P3/8/PPPP1PPP/RNBQKBNR w KQkq c6 0 2"),
                ("g1f3", "rnbqkbnr/pp1ppppp/8/2p5/4P3/5N2/PPPP1PPP/RNBQKB1R b KQkq - 1 2")):
            position = position.play(move)
            self.assertEqual(position.fen(), fen)

    def test_move_counters_are_optional(self):
        self.assertEqual(Position.from_fen("4k3/8/8/8/8/8/8/4K3 w - -").fen(),
                         "4k3/8/8/8/8/8/8/4K3 w - - 0 1")

    def test_invalid(self):
        invalid = {
            "empty": "",
            "five fields": "4k3/8/8/8/8/8/8/4K3 w - - 0",
            "seven ranks": "4k3/8/8/8/8/8/4K3 w - - 0 1",
            "short rank": "4k3/7/8/8/8/8/8/4K3 w - - 0 1",
            "long rank": "4k3/8p/8/8/8/8/8/4K3 w - - 0 1",
            "unknown piece": "4k3/7x/8/8/8/8/8/4K3 w - - 0 1",
            "side to move": "4k3/8/8/8/8/8/8/4K3 x - - 0 1",
            "no black king": "8/8/8/8/8/8/8/4K3 w - - 0 1",
            "two white kings": "4k3/8/8/8/8/8/8/K3K3 w - - 0 1",
            "pawn on rank 1": "4k3/8/8/8/8/8/8/P3K3 w - - 0 1",
            "pawn on rank 8": "p3k3/8/8/8/8/8/8/4K3 w - - 0 1",
            "nine pawns": "4k3/8/8/8/8/P7/PPPPPPPP/4K3 w - - 0 1",
            "seventeen pieces": "4k3/8/8/8/8/N7/PPPPPPPP/RNBQKBNR w - - 0 1",
            "side to move can take the king": "4k3/8/8/8/8/8/8/4RK2 w - - 0 1",
            "kings side by side": "8/8/8/8/8/8/3kK3/8 w - - 0 1",
            "castling letter": "4k2r/8/8/8/8/8/8/4K3 w x - 0 1",
            "castling twice": "4k3/8/8/8/8/8/8/4K2R w KK - 0 1",
            "castling without rook": "4k3/8/8/8/8/8/8/4K3 w K - 0 1",
            "castling with moved king": "4k3/8/8/8/8/8/8/3K3R w K - 0 1",
            "en passant square": "4k3/8/8/3pP3/8/8/8/4K3 w - z9 0 1",
            "en passant rank": "4k3/8/8/3pP3/8/8/8/4K3 w - d5 0 1",
            "en passant without pawn": "4k3/8/8/4P3/8/8/8/4K3 w - d6 0 1",
            "en passant through a piece": "4k3/3n4/8/3pP3/8/8/8/4K3 w - d6 0 1",
            "huge counter": "4k3/8/8/8/8/8/8/4K3 w - - 0 10000000000",
            "negative counter": "4k3/8/8/8/8/8/8/4K3 w - - -1 1",
            "move number zero": "4k3/8/8/8/8/8/8/4K3 w - - 0 0",
        }
        for name, fen in invalid.items():
            with self.subTest(name), self.assertRaises(ValueError):
                Position.from_fen(fen)


class PositionTest(unittest.TestCase):
    def test_play_does_not_change_the_position(self):
        position = Position.from_fen(START_FEN)
        position.play("e2e4")
        self.assertEqual(position.fen(), START_FEN)

    def test_illegal_moves(self):
        position = Position.from_fen(START_FEN)
        for move in ("e2e5", "e7e5", "e1e2", "a1a4", "e2e4q", "e4", "O-O", "0000", ""):
            with self.subTest(move), self.assertRaises(ValueError):
                position.play(move)

    def test_king_square(self):
        position = Position.from_fen(START_FEN)
        self.assertEqual(position.king_square(), "e1")
        self.assertEqual(position.play("e2e4").king_square(), "e8")


class CastlingTest(unittest.TestCase):
    BOTH = {"e1g1", "e1c1"}

    def castles(self, fen):
        return {move for move in Position.from_fen(fen).legal_moves()
                if move in ("e1g1", "e1c1", "e8g8", "e8c8")}

    def test_moves_king_and_rook(self):
        for side, move, placement in (
                ("w", "e1g1", "r3k2r/8/8/8/8/8/8/R4RK1 b kq"),
                ("w", "e1c1", "r3k2r/8/8/8/8/8/8/2KR3R b kq"),
                ("b", "e8g8", "r4rk1/8/8/8/8/8/8/R3K2R w KQ"),
                ("b", "e8c8", "2kr3r/8/8/8/8/8/8/R3K2R w KQ")):
            position = Position.from_fen(f"r3k2r/8/8/8/8/8/8/R3K2R {side} KQkq - 0 1")
            self.assertTrue(position.play(move).fen().startswith(placement + " -"), move)

    def test_needs_the_right(self):
        self.assertEqual(self.castles("4k3/8/8/8/8/8/8/R3K2R w - - 0 1"), set())
        self.assertEqual(self.castles("4k3/8/8/8/8/8/8/R3K2R w Q - 0 1"), {"e1c1"})

    def test_blocked(self):
        self.assertEqual(self.castles("4k3/8/8/8/8/8/8/RN2K1NR w KQ - 0 1"), set())
        self.assertEqual(self.castles("4k3/8/8/8/8/8/8/R2QKB1R w KQ - 0 1"), set())

    def test_not_out_of_check(self):
        self.assertEqual(self.castles("4k3/4r3/8/8/8/8/8/R3K2R w KQ - 0 1"), set())

    def test_not_through_check(self):
        self.assertEqual(self.castles("4k3/5r2/8/8/8/8/8/R3K2R w KQ - 0 1"), {"e1c1"})
        self.assertEqual(self.castles("4k3/3r4/8/8/8/8/8/R3K2R w KQ - 0 1"), {"e1g1"})

    def test_not_into_check(self):
        self.assertEqual(self.castles("4k3/6r1/8/8/8/8/8/R3K2R w KQ - 0 1"), {"e1c1"})
        self.assertEqual(self.castles("4k3/2r5/8/8/8/8/8/R3K2R w KQ - 0 1"), {"e1g1"})

    def test_pawns_and_kings_guard_the_path(self):
        self.assertEqual(self.castles("4k3/8/8/8/8/8/6p1/R3K2R w KQ - 0 1"), {"e1c1"})
        self.assertEqual(self.castles("8/8/8/8/8/8/1k6/R3K2R w KQ - 0 1"), {"e1g1"})

    def test_rook_may_be_attacked(self):
        self.assertEqual(self.castles("4k3/r6r/8/8/8/8/8/R3K2R w KQ - 0 1"), self.BOTH)
        self.assertEqual(self.castles("4k3/1r6/8/8/8/8/8/R3K2R w KQ - 0 1"), self.BOTH)

    def test_rights_are_lost(self):
        position = Position.from_fen("r3k2r/8/8/8/8/8/8/R3K2R w KQkq - 0 1")
        for move, rights in (("e1e2", "kq"), ("a1b1", "Kkq"), ("h1g1", "Qkq"),
                             ("a1a8", "Kk"), ("h1h8", "Qq")):
            self.assertEqual(position.play(move).fen().split()[2], rights, move)

    def test_rights_do_not_come_back(self):
        position = Position.from_fen("4k3/8/8/8/8/8/8/R3K2R w KQ - 0 1")
        for move in ("e1e2", "e8e7", "e2e1", "e7e8"):
            position = position.play(move)
        self.assertEqual(position.fen().split()[2], "-")
        self.assertNotIn("e1g1", position.legal_moves())


class EnPassantTest(unittest.TestCase):
    def test_capture_removes_the_pawn(self):
        after = Position.from_fen("4k3/8/8/3pP3/8/8/8/4K3 w - d6 0 2").play("e5d6")
        self.assertEqual(after.fen(), "4k3/8/3P4/8/8/8/8/4K3 b - - 0 2")

    def test_black_captures(self):
        position = Position.from_fen("4k3/8/8/8/3p4/8/4P3/4K3 w - - 0 1").play("e2e4")
        self.assertEqual(position.play("d4e3").fen(), "4k3/8/8/8/8/4p3/8/4K3 w - - 0 2")

    def test_only_right_after_the_double_step(self):
        position = Position.from_fen("4k3/8/8/3pP3/8/8/8/4K3 w - d6 0 2")
        position = position.play("e1e2").play("e8e7")
        self.assertNotIn("e5d6", position.legal_moves())

    def test_not_after_a_single_step(self):
        position = Position.from_fen("4k3/8/3p4/4P3/8/8/8/4K3 b - - 0 1").play("d6d5")
        self.assertNotIn("e5d6", position.legal_moves())

    def test_uncovers_check_along_the_rank(self):
        # Both pawns leave rank 5, which opens the rook's line to the king.
        self.assertEqual(moves_from("4k3/8/8/K2pP2r/8/8/8/8 w - d6 0 2", "e5"), {"e5e6"})

    def test_uncovers_check_along_the_diagonal(self):
        # Removing the pawn on d5 opens the line from the bishop on b7 to the king.
        self.assertEqual(moves_from("4k3/1b6/8/3pP3/8/5K2/8/8 w - d6 0 2", "e5"), {"e5e6"})

    def test_pinned_on_the_file(self):
        self.assertEqual(moves_from("4r1k1/8/8/3pP3/8/8/8/4K3 w - d6 0 2", "e5"), {"e5e6"})

    def test_allowed_along_a_diagonal_pin(self):
        # The pawn is pinned by the bishop on c7, and d6 is on that diagonal.
        self.assertEqual(moves_from("4k3/2b5/8/3pP3/5K2/8/8/8 w - d6 0 2", "e5"), {"e5d6"})

    def test_takes_the_checking_pawn(self):
        position = Position.from_fen("4k3/8/8/3pP3/4K3/8/8/8 w - d6 0 2")
        self.assertTrue(position.in_check())
        self.assertIn("e5d6", position.legal_moves())


class PromotionTest(unittest.TestCase):
    def test_all_four_pieces(self):
        self.assertEqual(moves_from("8/P6k/8/8/8/8/8/K7 w - - 0 1", "a7"),
                         {"a7a8q", "a7a8r", "a7a8b", "a7a8n"})

    def test_by_capture(self):
        self.assertEqual(moves_from("rn6/P6k/8/8/8/8/8/1K6 w - - 0 1", "a7"),
                         {"a7b8q", "a7b8r", "a7b8b", "a7b8n"})

    def test_piece_appears(self):
        white = Position.from_fen("8/P6k/8/8/8/8/8/K7 w - - 5 1")
        self.assertEqual(white.play("a7a8n").fen(), "N7/7k/8/8/8/8/8/K7 b - - 0 1")
        black = Position.from_fen("7k/8/8/8/8/8/p7/7K b - - 5 1")
        self.assertEqual(black.play("a2a1r").fen(), "7k/8/8/8/8/8/8/r6K w - - 0 2")

    def test_piece_must_be_named(self):
        with self.assertRaises(ValueError):
            Position.from_fen("8/P6k/8/8/8/8/8/K7 w - - 0 1").play("a7a8")


class CheckTest(unittest.TestCase):
    def test_pinned_knight_cannot_move(self):
        self.assertEqual(moves_from("4r1k1/8/8/8/8/8/4N3/4K3 w - - 0 1", "e2"), set())

    def test_pinned_rook_moves_along_the_pin(self):
        self.assertEqual(moves_from("4r1k1/8/8/8/8/8/4R3/4K3 w - - 0 1", "e2"),
                         {"e2e3", "e2e4", "e2e5", "e2e6", "e2e7", "e2e8"})

    def test_check_must_be_answered(self):
        # Block on e2, or step aside. The other bishop moves are illegal.
        position = Position.from_fen("4r1k1/8/8/8/8/8/8/3BKB2 w - - 0 1")
        self.assertTrue(position.in_check())
        self.assertEqual(set(position.legal_moves()), {"d1e2", "f1e2", "e1d2", "e1f2"})

    def test_double_check_needs_a_king_move(self):
        # The queen could take either checking piece, but not both.
        position = Position.from_fen("4r1k1/8/8/8/8/3n4/8/3QK3 w - - 0 1")
        self.assertEqual(set(position.legal_moves()), {"e1d2", "e1f1"})

    def test_king_cannot_retreat_along_the_line_of_attack(self):
        self.assertEqual(moves_from("6k1/8/8/8/r3K3/8/8/8 w - - 0 1", "e4"),
                         {"e4d3", "e4e3", "e4f3", "e4d5", "e4e5", "e4f5"})

    def test_king_cannot_take_a_protected_piece(self):
        self.assertNotIn("e1e2", moves_from("4r1k1/8/8/8/8/8/4q3/4K3 w - - 0 1", "e1"))


class SanTest(unittest.TestCase):
    def check(self, fen, uci, san):
        self.assertEqual(Position.from_fen(fen).san(uci), san)

    def test_plain_moves(self):
        self.check(START_FEN, "e2e4", "e4")
        self.check(START_FEN, "g1f3", "Nf3")

    def test_captures(self):
        self.check("4k3/8/8/3p4/4P3/8/8/4K3 w - - 0 1", "e4d5", "exd5")
        self.check("4k3/8/8/3p4/8/4N3/8/4K3 w - - 0 1", "e3d5", "Nxd5")
        self.check("4k3/8/8/3pP3/8/8/8/4K3 w - d6 0 2", "e5d6", "exd6")

    def test_piece_moving_to_the_en_passant_square_is_no_capture(self):
        self.check("4k3/8/8/3pP3/8/8/8/3RK1B1 w - d6 0 2", "g1c5", "Bc5")
        self.check("4k3/8/8/2NpP3/4N3/8/8/4K3 w - d6 0 2", "e4d6", "Nd6+")

    def test_castling(self):
        fen = "4k3/8/8/8/8/8/8/R3K2R w KQ - 0 1"
        self.check(fen, "e1g1", "O-O")
        self.check(fen, "e1c1", "O-O-O")
        self.check("5k2/8/8/8/8/8/8/4K2R w K - 0 1", "e1g1", "O-O+")

    def test_promotion(self):
        self.check("8/P6k/8/8/8/8/8/K7 w - - 0 1", "a7a8n", "a8=N")
        self.check("1n5k/P7/8/8/8/8/8/K7 w - - 0 1", "a7b8q", "axb8=Q+")

    def test_checkmate(self):
        self.check("6k1/5ppp/8/8/8/8/8/R3K3 w - - 0 1", "a1a8", "Ra8#")

    def test_file_is_enough(self):
        self.check("4k3/8/8/8/8/8/8/KN3N2 w - - 0 1", "b1d2", "Nbd2")
        # The rank would work too, but the file comes first.
        self.check("4k3/8/8/8/5N2/8/8/K1N5 w - - 0 1", "c1d3", "Ncd3")

    def test_rank_when_the_file_is_shared(self):
        self.check("7k/8/8/R7/8/8/8/R3K3 w - - 0 1", "a1a3", "R1a3")

    def test_file_and_rank(self):
        # Queens on e4, h4 and h1 all reach e1.
        fen = "8/k7/8/8/4Q2Q/8/8/K6Q w - - 0 1"
        self.check(fen, "h4e1", "Qh4e1")
        self.check(fen, "e4e1", "Qee1")
        self.check(fen, "h1e1", "Q1e1")

    def test_pinned_piece_needs_no_disambiguation(self):
        # The knight on e2 is pinned, so only the one on b1 can reach c3.
        self.check("4r1k1/8/8/8/8/8/4N3/1N2K3 w - - 0 1", "b1c3", "Nc3")

    def test_illegal_move(self):
        with self.assertRaises(ValueError):
            Position.from_fen(START_FEN).san("e2e5")


class OutcomeTest(unittest.TestCase):
    def check(self, fen, result, reason):
        self.assertEqual(Game(fen).outcome(), {"result": result, "reason": reason})

    def test_game_goes_on(self):
        self.assertIsNone(Game().outcome())

    def test_checkmate(self):
        game = Game()
        for move in ("f2f3", "e7e5", "g2g4", "d8h4"):
            game.play(move)
        self.assertEqual(game.sans, ["f3", "e5", "g4", "Qh4#"])
        self.assertEqual(game.outcome(), {"result": "0-1", "reason": "checkmate"})
        self.check("R5k1/5ppp/8/8/8/8/8/4K3 b - - 0 1", "1-0", "checkmate")

    def test_stalemate(self):
        self.check("7k/5Q2/6K1/8/8/8/8/8 b - - 0 1", "1/2-1/2", "stalemate")

    def test_insufficient_material(self):
        for fen in ("4k3/8/8/8/8/8/8/4K3 w - - 0 1",
                    "4k3/8/8/8/8/8/8/4KB2 w - - 0 1",
                    "4k1n1/8/8/8/8/8/8/4K3 w - - 0 1",
                    "2b1k3/8/8/8/8/8/8/4KB2 w - - 0 1",      # c8 and f1 are light
                    "2b1k3/8/8/8/8/8/6B1/4KB1B w - - 0 1"):
            with self.subTest(fen):
                self.check(fen, "1/2-1/2", "insufficient material")

    def test_sufficient_material(self):
        for fen in ("4k3/8/8/8/8/8/4P3/4K3 w - - 0 1",
                    "4k3/8/8/8/8/8/8/R3K3 w - - 0 1",
                    "4k3/8/8/8/8/8/8/Q3K3 w - - 0 1",
                    "4kb2/8/8/8/8/8/8/4KB2 w - - 0 1",       # f8 is dark, f1 light
                    "4k3/8/8/8/8/8/8/2B1KB2 w - - 0 1",
                    "4k3/8/8/8/8/8/8/1N2K1N1 w - - 0 1",
                    "4k1n1/8/8/8/8/8/8/4K1N1 w - - 0 1",
                    "4k1n1/8/8/8/8/8/8/4KB2 w - - 0 1"):
            with self.subTest(fen):
                self.assertIsNone(Game(fen).outcome())

    def test_fifty_move_rule(self):
        game = Game("4k3/8/8/8/8/8/4P3/R3K3 w - - 99 80")
        self.assertIsNone(game.outcome())
        game.play("a1a2")
        self.assertEqual(game.outcome(), {"result": "1/2-1/2", "reason": "fifty-move rule"})
        game.undo()
        game.play("e2e4")
        self.assertIsNone(game.outcome())

    def test_checkmate_beats_the_fifty_move_rule(self):
        game = Game("6k1/5ppp/8/8/8/8/8/R3K3 w - - 99 80")
        game.play("a1a8")
        self.assertEqual(game.outcome(), {"result": "1-0", "reason": "checkmate"})


class RepetitionTest(unittest.TestCase):
    THREEFOLD = {"result": "1/2-1/2", "reason": "threefold repetition"}

    def outcomes(self, game, moves):
        """The outcome after each move."""
        result = []
        for move in moves.split():
            game.play(move)
            result.append(game.outcome())
        return result

    def test_third_time_is_a_draw(self):
        outcomes = self.outcomes(Game(), "g1f3 g8f6 f3g1 f6g8 " * 2)
        self.assertEqual(outcomes, [None] * 7 + [self.THREEFOLD])

    def test_castling_rights_matter(self):
        # The first position has castling rights and the later ones do not, so
        # the first position to occur three times is the one after Ke2.
        game = Game("r3k3/8/8/8/8/8/8/4K2R w K - 0 1")
        outcomes = self.outcomes(game, "e1e2 e8e7 e2e1 e7e8 " * 2 + "e1e2")
        self.assertEqual(outcomes, [None] * 8 + [self.THREEFOLD])

    def test_possible_en_passant_matters(self):
        # The first time, exd6 was possible, so that position does not count.
        game = Game("4k3/3p4/8/4P3/8/8/8/4K3 b - - 0 1")
        outcomes = self.outcomes(game, "d7d5 " + "e1e2 e8e7 e2e1 e7e8 " * 2 + "e1e2")
        self.assertEqual(outcomes, [None] * 9 + [self.THREEFOLD])

    def test_impossible_en_passant_is_ignored(self):
        # No white pawn can capture on d6.
        game = Game("4k3/3p4/8/8/8/8/4P3/4K3 b - - 0 1")
        outcomes = self.outcomes(game, "d7d5 " + "e1d2 e8e7 d2e1 e7e8 " * 2)
        self.assertEqual(outcomes, [None] * 8 + [self.THREEFOLD])

    def test_pinned_en_passant_is_ignored(self):
        # The pawn on e5 is pinned by the rook on e8, so exd6 is illegal.
        game = Game("4r1k1/3p4/8/4P3/8/8/8/4K3 b - - 0 1")
        outcomes = self.outcomes(game, "d7d5 " + "e1e2 g8g7 e2e1 g7g8 " * 2)
        self.assertEqual(outcomes, [None] * 8 + [self.THREEFOLD])


class GameTest(unittest.TestCase):
    def test_play_and_undo(self):
        game = Game()
        game.play("e2e4")
        game.play("e7e5")
        self.assertEqual((game.moves, game.sans), (["e2e4", "e7e5"], ["e4", "e5"]))
        game.undo()
        game.undo()
        self.assertEqual((game.moves, game.sans), ([], []))
        self.assertEqual(game.position.fen(), START_FEN)
        with self.assertRaises(ValueError):
            game.undo()

    def test_illegal_move_changes_nothing(self):
        game = Game()
        with self.assertRaises(ValueError):
            game.play("e2e5")
        self.assertEqual((game.moves, game.sans), ([], []))
        self.assertEqual(game.position.fen(), START_FEN)

    def test_no_moves_after_the_end(self):
        game = Game("4k3/8/8/8/8/8/8/4K3 w - - 0 1")
        with self.assertRaises(ValueError):
            game.play("e1e2")


if __name__ == "__main__":
    unittest.main()
