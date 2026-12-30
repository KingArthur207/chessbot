// Generates legal moves directly: checks and pins are worked out first, so no
// move has to be tried on the board and taken back.
#include "movegen.h"

#include "attacks.h"

namespace {

void addPawnMoves(MoveList& list, Square from, Bitboard targets) {
    while (targets) {
        Square to = popSquare(targets);
        if (rankOf(to) == 0 || rankOf(to) == 7) {
            for (PieceType p : {QUEEN, ROOK, BISHOP, KNIGHT}) list.add(Move(from, to, p));
        } else {
            list.add(Move(from, to));
        }
    }
}

void addMoves(MoveList& list, Square from, Bitboard targets) {
    while (targets) list.add(Move(from, popSquare(targets)));
}

Bitboard pieceAttacks(PieceType type, Square s, Bitboard occ) {
    switch (type) {
        case KNIGHT: return KNIGHT_ATTACKS[s];
        case BISHOP: return bishopAttacks(s, occ);
        case ROOK: return rookAttacks(s, occ);
        case QUEEN: return bishopAttacks(s, occ) | rookAttacks(s, occ);
        default: return 0;
    }
}

}  // namespace

MoveList getAllMoves(const Board& board) {
    MoveList list;
    const Color us = board.sideToMove(), them = ~us;
    const Bitboard own = board.pieces(us), enemy = board.pieces(them);
    const Bitboard occ = own | enemy;
    const Square king = board.kingSquare(us);
    const Bitboard checkers = board.attackersTo(king, them, occ);

    // King moves. The king is lifted off the board first, so it cannot hide
    // from a slider by stepping back along the same line.
    Bitboard kingTargets = KING_ATTACKS[king] & ~own;
    while (kingTargets) {
        Square to = popSquare(kingTargets);
        if (!board.attackersTo(to, them, occ ^ bit(king))) list.add(Move(king, to));
    }

    // In double check only the king can move.
    if (popcount(checkers) > 1) return list;

    // In check, other pieces must capture the checker or block it.
    const Bitboard allowed =
        checkers ? checkers | BETWEEN[king][firstSquare(checkers)] : ~Bitboard(0);

    // Castling: not out of, through, or into check. The rights already
    // guarantee that king and rook are on their original squares.
    if (!checkers) {
        auto safe = [&](Square s) { return !board.attackersTo(s, them, occ); };
        CastlingRight kingside = us == WHITE ? WHITE_KINGSIDE : BLACK_KINGSIDE;
        CastlingRight queenside = us == WHITE ? WHITE_QUEENSIDE : BLACK_QUEENSIDE;
        if (board.canCastle(kingside) && !(occ & BETWEEN[king][king + 3]) && safe(king + 1) &&
            safe(king + 2))
            list.add(Move(king, king + 2));
        if (board.canCastle(queenside) && !(occ & BETWEEN[king][king - 4]) && safe(king - 1) &&
            safe(king - 2))
            list.add(Move(king, king - 2));
    }

    // Pinned pieces: the only piece between our king and an enemy slider.
    Bitboard pinned = 0;
    Bitboard snipers =
        enemy & ((rookAttacks(king, 0) & (board.pieces(ROOK) | board.pieces(QUEEN))) |
                 (bishopAttacks(king, 0) & (board.pieces(BISHOP) | board.pieces(QUEEN))));
    while (snipers) {
        Bitboard blockers = BETWEEN[king][popSquare(snipers)] & occ;
        if (popcount(blockers) == 1) pinned |= blockers & own;
    }
    // A pinned piece may still move along the line of the pin.
    auto legalTargets = [&](Square from) {
        return (pinned & bit(from)) ? allowed & LINE[king][from] : allowed;
    };

    // Knights, bishops, rooks, queens.
    Bitboard others = own & ~board.pieces(PAWN) & ~bit(king);
    while (others) {
        Square from = popSquare(others);
        addMoves(list, from,
                 pieceAttacks(board.pieceAt(from), from, occ) & ~own & legalTargets(from));
    }

    // Pawns.
    const int forward = us == WHITE ? 8 : -8;
    const int startRank = us == WHITE ? 1 : 6;
    Bitboard pawns = board.pieces(us, PAWN);
    while (pawns) {
        Square from = popSquare(pawns);
        Bitboard targets = PAWN_ATTACKS[us][from] & enemy;
        if (!(occ & bit(from + forward))) {
            targets |= bit(from + forward);
            if (rankOf(from) == startRank && !(occ & bit(from + 2 * forward)))
                targets |= bit(from + 2 * forward);
        }
        addPawnMoves(list, from, targets & legalTargets(from));
    }

    // En passant removes two pawns from the board at once, which can uncover a
    // check no pin detects, so test the resulting position directly.
    const Square ep = board.enPassantSquare();
    if (ep != NO_SQUARE) {
        const Bitboard captured = bit(ep - forward);
        Bitboard capturers = PAWN_ATTACKS[them][ep] & board.pieces(us, PAWN);
        while (capturers) {
            Square from = popSquare(capturers);
            Bitboard after = (occ ^ bit(from) ^ captured) | bit(ep);
            if (!(board.attackersTo(king, them, after) & ~captured)) list.add(Move(from, ep));
        }
    }
    return list;
}

uint64_t perft(const Board& board, int depth) {
    if (depth == 0) return 1;
    MoveList moves = getAllMoves(board);
    if (depth == 1) return uint64_t(moves.size());
    uint64_t nodes = 0;
    for (Move m : moves) {
        Board next = board;
        next.makeMove(m);
        nodes += perft(next, depth - 1);
    }
    return nodes;
}
