"""The rules of chess, written for clarity. This is the referee for the interface.

It shares no code with the C++ engine on purpose: the tests compare the two.

Position  one immutable position: legal moves, check, FEN, SAN
Game      a sequence of positions: undo and how the game ended

Squares are numbered 0..63: a1 = 0, b1 = 1, ... h1 = 7, a2 = 8, ... h8 = 63.
A board is a string of 64 characters in that order, using the FEN piece letters
(uppercase is white) and "." for an empty square.
"""

from dataclasses import dataclass

START_FEN = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"

EMPTY = "."
PROMOTIONS = "qrbn"

STRAIGHT = [(1, 0), (-1, 0), (0, 1), (0, -1)]
DIAGONAL = [(1, 1), (1, -1), (-1, 1), (-1, -1)]
KNIGHT_JUMPS = [(1, 2), (2, 1), (2, -1), (1, -2), (-1, -2), (-2, -1), (-2, 1), (-1, 2)]


# --- Squares -----------------------------------------------------------------

def square_name(square):
    return "abcdefgh"[square % 8] + str(square // 8 + 1)


def parse_square(name):
    if len(name) != 2 or name[0] not in "abcdefgh" or name[1] not in "12345678":
        raise ValueError(f"invalid square: {name!r}")
    return "abcdefgh".index(name[0]) + 8 * (int(name[1]) - 1)


def step(square, files, ranks):
    """The square this many files and ranks away, or None if off the board."""
    file, rank = square % 8 + files, square // 8 + ranks
    return file + 8 * rank if 0 <= file < 8 and 0 <= rank < 8 else None


def neighbours(square, directions):
    """The squares one step away in each direction."""
    targets = (step(square, *direction) for direction in directions)
    return [target for target in targets if target is not None]


def rays(square, directions):
    """For each direction, the squares from here to the edge of the board."""
    result = []
    for files, ranks in directions:
        ray = []
        target = step(square, files, ranks)
        while target is not None:
            ray.append(target)
            target = step(target, files, ranks)
        result.append(ray)
    return result


# Tables indexed by square, so that the geometry is only worked out once.
KNIGHT_TARGETS = [neighbours(s, KNIGHT_JUMPS) for s in range(64)]
KING_TARGETS = [neighbours(s, STRAIGHT + DIAGONAL) for s in range(64)]
STRAIGHT_RAYS = [rays(s, STRAIGHT) for s in range(64)]
DIAGONAL_RAYS = [rays(s, DIAGONAL) for s in range(64)]
# The squares a pawn of each colour attacks.
PAWN_TARGETS = {
    "white": [neighbours(s, [(-1, 1), (1, 1)]) for s in range(64)],
    "black": [neighbours(s, [(-1, -1), (1, -1)]) for s in range(64)],
}

A1, C1, E1, G1, H1 = map(parse_square, ("a1", "c1", "e1", "g1", "h1"))
A8, C8, E8, G8, H8 = map(parse_square, ("a8", "c8", "e8", "g8", "h8"))

# Castling right -> (king from, king to, rook from, rook to)
CASTLING = {
    "K": (E1, G1, H1, G1 - 1),
    "Q": (E1, C1, A1, C1 + 1),
    "k": (E8, G8, H8, G8 - 1),
    "q": (E8, C8, A8, C8 + 1),
}


# --- Colours -----------------------------------------------------------------

def other(colour):
    return "black" if colour == "white" else "white"


def belongs_to(piece, colour):
    return piece.isupper() if colour == "white" else piece.islower()


def piece_of(colour, kind):
    """The board letter for a kind of piece: ("white", "n") -> "N"."""
    return kind.upper() if colour == "white" else kind


# --- Position ----------------------------------------------------------------

@dataclass(frozen=True)
class Position:
    board: str
    turn: str               # "white" or "black"
    castling: str           # the rights that remain, a subset of "KQkq"
    en_passant: int | None  # the square a pawn just jumped over
    halfmove_clock: int     # half-moves since the last capture or pawn move
    fullmove_number: int

    # FEN

    @classmethod
    def from_fen(cls, fen):
        """Read a FEN. The two move counters may be left out."""
        fields = fen.split()
        if len(fields) == 4:
            fields += ["0", "1"]
        if len(fields) != 6:
            raise ValueError("a FEN needs 6 fields (or 4, without the move counters)")
        placement, turn, castling, en_passant, halfmoves, fullmoves = fields

        if turn not in ("w", "b"):
            raise ValueError(f"side to move must be w or b, not {turn!r}")
        for counter in (halfmoves, fullmoves):
            if not (counter.isascii() and counter.isdigit() and len(counter) <= 9):
                raise ValueError(f"invalid move counter: {counter!r}")

        position = cls(
            board=_parse_placement(placement),
            turn="white" if turn == "w" else "black",
            castling=_parse_castling(castling),
            en_passant=None if en_passant == "-" else parse_square(en_passant),
            halfmove_clock=int(halfmoves),
            fullmove_number=int(fullmoves),
        )
        position._validate()
        return position

    def fen(self):
        ranks = []
        for start in range(56, -1, -8):
            rank = self.board[start:start + 8]
            for length in range(8, 0, -1):
                rank = rank.replace(EMPTY * length, str(length))
            ranks.append(rank)
        en_passant = "-" if self.en_passant is None else square_name(self.en_passant)
        return (f"{'/'.join(ranks)} {self.turn[0]} {self.castling or '-'} {en_passant} "
                f"{self.halfmove_clock} {self.fullmove_number}")

    def _validate(self):
        """Raise ValueError if the position cannot be played."""
        board = self.board
        for colour in ("white", "black"):
            if board.count(piece_of(colour, "k")) != 1:
                raise ValueError(f"{colour} must have exactly one king")
            if board.count(piece_of(colour, "p")) > 8:
                raise ValueError(f"{colour} has more than 8 pawns")
            if sum(belongs_to(piece, colour) for piece in board) > 16:
                raise ValueError(f"{colour} has more than 16 pieces")
        if "p" in (board[:8] + board[56:]).lower():
            raise ValueError("pawns cannot stand on the first or last rank")
        if self._king_attacked(other(self.turn)):
            raise ValueError("the side that just moved left its king in check")

        for right in self.castling:
            king_from, _, rook_from, _ = CASTLING[right]
            colour = "white" if right.isupper() else "black"
            if (board[king_from] != piece_of(colour, "k")
                    or board[rook_from] != piece_of(colour, "r")):
                raise ValueError(f"castling right {right} needs the king and rook at home")

        if self.en_passant is not None:
            # The enemy pawn came from behind the square and stopped in front of it.
            forward = 8 if self.turn == "white" else -8
            if (self.en_passant // 8 != (5 if self.turn == "white" else 2)
                    or board[self.en_passant] != EMPTY
                    or board[self.en_passant + forward] != EMPTY
                    or board[self.en_passant - forward] != piece_of(other(self.turn), "p")):
                raise ValueError("no pawn just moved past the en passant square")

        if self.fullmove_number < 1:
            raise ValueError("the move number starts at 1")

    # Check

    def king_square(self):
        """Where the king of the side to move stands, for example "e1"."""
        return square_name(self.board.index(piece_of(self.turn, "k")))

    def in_check(self):
        return self._king_attacked(self.turn)

    def _king_attacked(self, colour):
        return self._attacked(self.board.index(piece_of(colour, "k")), other(colour))

    def _attacked(self, square, by):
        """Does the colour `by` attack this square?

        Looks outwards from the square: if a knight's jump away there is an
        enemy knight, that knight attacks the square, and so on.
        """
        board = self.board
        pawn, knight, bishop, rook, queen, king = (piece_of(by, kind) for kind in "pnbrqk")

        # A pawn attacks us from the squares that our own pawn here would attack.
        if any(board[s] == pawn for s in PAWN_TARGETS[other(by)][square]):
            return True
        if any(board[s] == knight for s in KNIGHT_TARGETS[square]):
            return True
        if any(board[s] == king for s in KING_TARGETS[square]):
            return True
        return (self._first_piece_on(STRAIGHT_RAYS[square], (rook, queen))
                or self._first_piece_on(DIAGONAL_RAYS[square], (bishop, queen)))

    def _first_piece_on(self, square_rays, pieces):
        """Is the first piece met along any of the rays one of these?"""
        for ray in square_rays:
            for square in ray:
                if self.board[square] != EMPTY:
                    if self.board[square] in pieces:
                        return True
                    break
        return False

    # Moves. Internally a move is (from, to, promotion), with promotion "" or
    # one of "qrbn". Castling is the king's two-square move, as in UCI.

    def legal_moves(self):
        """Every legal move, as UCI strings."""
        return [_uci(move) for move in self._legal_moves()]

    def play(self, uci):
        """The position after this move. Raises ValueError if it is illegal."""
        return self._after(self._find_move(uci))

    def _find_move(self, uci):
        for move in self._legal_moves():
            if _uci(move) == uci:
                return move
        raise ValueError(f"illegal move: {uci!r}")

    def _legal_moves(self):
        """The moves that do not leave our own king in check.

        Trying each move covers pins, double checks and en passant captures
        that uncover an attack, without special cases.
        """
        return [move for move in self._candidate_moves()
                if not self._after(move)._king_attacked(self.turn)]

    def _candidate_moves(self):
        """Moves that follow how the pieces move, ignoring the safety of our king."""
        moves = []
        for square, piece in enumerate(self.board):
            if not belongs_to(piece, self.turn):
                continue
            kind = piece.lower()
            if kind == "p":
                moves += self._pawn_moves(square)
            else:
                moves += [(square, target, "") for target in self._piece_targets(square, kind)]
        return moves + self._castling_moves()

    def _piece_targets(self, square, kind):
        """Squares that a piece other than a pawn can move to or capture on."""
        if kind == "n":
            reachable = KNIGHT_TARGETS[square]
        elif kind == "k":
            reachable = KING_TARGETS[square]
        else:
            reachable = []
            if kind in "rq":
                reachable += self._slide(STRAIGHT_RAYS[square])
            if kind in "bq":
                reachable += self._slide(DIAGONAL_RAYS[square])
        return [s for s in reachable if not belongs_to(self.board[s], self.turn)]

    def _slide(self, square_rays):
        """Squares along the rays, up to and including the first piece met."""
        reachable = []
        for ray in square_rays:
            for square in ray:
                reachable.append(square)
                if self.board[square] != EMPTY:
                    break
        return reachable

    def _pawn_moves(self, square):
        forward, start_rank = (8, 1) if self.turn == "white" else (-8, 6)

        targets = []
        if self.board[square + forward] == EMPTY:
            targets.append(square + forward)
            if square // 8 == start_rank and self.board[square + 2 * forward] == EMPTY:
                targets.append(square + 2 * forward)
        for target in PAWN_TARGETS[self.turn][square]:
            if belongs_to(self.board[target], other(self.turn)) or target == self.en_passant:
                targets.append(target)

        promotes = targets and targets[0] // 8 in (0, 7)
        return [(square, target, promotion)
                for target in targets
                for promotion in (PROMOTIONS if promotes else [""])]

    def _castling_moves(self):
        moves = []
        for right in self.castling:
            if not belongs_to(right, self.turn):
                continue
            king_from, king_to, rook_from, _ = CASTLING[right]
            between = range(min(king_from, rook_from) + 1, max(king_from, rook_from))
            king_path = range(min(king_from, king_to), max(king_from, king_to) + 1)
            # The king may not start on, cross or land on an attacked square.
            # The rook may: b1 and b8 only have to be empty.
            if (all(self.board[s] == EMPTY for s in between)
                    and not any(self._attacked(s, other(self.turn)) for s in king_path)):
                moves.append((king_from, king_to, ""))
        return moves

    def _after(self, move):
        """The position after a move, without checking that it is legal."""
        origin, target, promotion = move
        piece = self.board[origin]
        is_pawn = piece in "Pp"
        is_capture = self.board[target] != EMPTY

        board = list(self.board)
        board[origin] = EMPTY
        board[target] = piece_of(self.turn, promotion) if promotion else piece

        en_passant = None
        if is_pawn:
            if target == self.en_passant:
                board[target - 8 if self.turn == "white" else target + 8] = EMPTY
            if abs(target - origin) == 16:
                en_passant = (origin + target) // 2

        if piece in "Kk" and abs(target - origin) == 2:
            for king_from, king_to, rook_from, rook_to in CASTLING.values():
                if (origin, target) == (king_from, king_to):
                    board[rook_to] = board[rook_from]
                    board[rook_from] = EMPTY

        # A right is lost when its king or rook moves, or its rook is captured.
        castling = self.castling
        for right in castling:
            king_from, _, rook_from, _ = CASTLING[right]
            if origin in (king_from, rook_from) or target == rook_from:
                castling = castling.replace(right, "")

        return Position(
            board="".join(board),
            turn=other(self.turn),
            castling=castling,
            en_passant=en_passant,
            halfmove_clock=0 if is_pawn or is_capture else self.halfmove_clock + 1,
            fullmove_number=self.fullmove_number + (self.turn == "black"),
        )

    # SAN

    def san(self, uci):
        """The move in standard notation, for example "Nbd7", "exd8=Q+" or "O-O#"."""
        move = self._find_move(uci)
        origin, target, promotion = move
        kind = self.board[origin].upper()
        is_capture = (self.board[target] != EMPTY
                      or (kind == "P" and target == self.en_passant))

        if kind == "K" and abs(target - origin) == 2:
            text = "O-O" if target > origin else "O-O-O"
        elif kind == "P":
            text = square_name(origin)[0] + "x" if is_capture else ""
            text += square_name(target)
            text += "=" + promotion.upper() if promotion else ""
        else:
            text = kind + self._disambiguation(origin, target)
            text += "x" if is_capture else ""
            text += square_name(target)

        after = self._after(move)
        if after.in_check():
            text += "+" if after._legal_moves() else "#"
        return text

    def _disambiguation(self, origin, target):
        """What to add when another piece of the same kind can also go to target:
        the file if that is enough, else the rank, else both."""
        rivals = [start for start, end, _ in self._legal_moves()
                  if end == target and start != origin
                  and self.board[start] == self.board[origin]]
        name = square_name(origin)
        if not rivals:
            return ""
        if all(start % 8 != origin % 8 for start in rivals):
            return name[0]
        if all(start // 8 != origin // 8 for start in rivals):
            return name[1]
        return name

    # Draws

    def has_insufficient_material(self):
        """No sequence of moves can lead to checkmate: only kings, a single
        knight, or any number of bishops all on squares of one colour."""
        others = [(piece.lower(), square) for square, piece in enumerate(self.board)
                  if piece not in ".Kk"]
        if any(kind not in "bn" for kind, _ in others):
            return False
        if len(others) <= 1:
            return True
        square_colours = {(square % 8 + square // 8) % 2 for _, square in others}
        return all(kind == "b" for kind, _ in others) and len(square_colours) == 1

    def repetition_key(self):
        """Two positions with equal keys count as the same for threefold repetition.

        The en passant square only matters if the capture can really be played.
        """
        en_passant = self.en_passant
        if en_passant is not None and not any(
                target == en_passant and self.board[origin] in "Pp"
                for origin, target, _ in self._legal_moves()):
            en_passant = None
        return self.board, self.turn, self.castling, en_passant


def _uci(move):
    origin, target, promotion = move
    return square_name(origin) + square_name(target) + promotion


def _parse_placement(placement):
    """Turn the first FEN field into a board string."""
    ranks = placement.split("/")
    if len(ranks) != 8:
        raise ValueError("the board needs 8 ranks")
    board = ""
    for rank in reversed(ranks):  # FEN starts with rank 8, the board with rank 1
        squares = ""
        for char in rank:
            if char in "12345678":
                squares += EMPTY * int(char)
            elif char in "PNBRQKpnbrqk":
                squares += char
            else:
                raise ValueError(f"unknown piece: {char!r}")
        if len(squares) != 8:
            raise ValueError(f"rank {rank!r} does not have 8 squares")
        board += squares
    return board


def _parse_castling(castling):
    if castling == "-":
        return ""
    if len(set(castling)) != len(castling) or not set(castling) <= set("KQkq"):
        raise ValueError(f"invalid castling rights: {castling!r}")
    return "".join(right for right in "KQkq" if right in castling)


# --- Game --------------------------------------------------------------------

class Game:
    """A game in progress: the moves played and every position reached."""

    def __init__(self, start_fen=START_FEN):
        self.start_fen = start_fen
        self.moves = []  # UCI
        self.sans = []
        self._positions = [Position.from_fen(start_fen)]

    @property
    def position(self):
        return self._positions[-1]

    def play(self, uci):
        """Play a move. Raises ValueError if it is illegal or the game is over."""
        if self.outcome():
            raise ValueError("the game is over")
        san = self.position.san(uci)
        self._positions.append(self.position.play(uci))
        self.moves.append(uci)
        self.sans.append(san)

    def undo(self):
        """Take back the last move. Raises ValueError if there is none."""
        if not self.moves:
            raise ValueError("there is no move to take back")
        self._positions.pop()
        self.moves.pop()
        self.sans.pop()

    def outcome(self):
        """None while the game goes on, else {"result": ..., "reason": ...}."""
        position = self.position
        if not position.legal_moves():
            if position.in_check():
                winner = other(position.turn)
                return {"result": "1-0" if winner == "white" else "0-1",
                        "reason": "checkmate"}
            return _draw("stalemate")
        if position.has_insufficient_material():
            return _draw("insufficient material")
        if self._times_reached() >= 3:
            return _draw("threefold repetition")
        if position.halfmove_clock >= 100:
            return _draw("fifty-move rule")
        return None

    def _times_reached(self):
        """How many times the current position has occurred in this game."""
        current = self.position.repetition_key()
        return sum(position.repetition_key() == current for position in self._positions)


def _draw(reason):
    return {"result": "1/2-1/2", "reason": reason}
