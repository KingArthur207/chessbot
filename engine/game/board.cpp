#include "board.h"

#include <algorithm>
#include <cassert>
#include <sstream>

#include "attacks.h"

namespace {

constexpr Square E1 = 4, E8 = 60, A1 = 0, H1 = 7, A8 = 56, H8 = 63;

// Castling rights lost when a piece leaves, or is captured on, a square.
constexpr uint8_t rightsLostAt(Square s) {
    switch (s) {
        case E1: return WHITE_KINGSIDE | WHITE_QUEENSIDE;
        case H1: return WHITE_KINGSIDE;
        case A1: return WHITE_QUEENSIDE;
        case E8: return BLACK_KINGSIDE | BLACK_QUEENSIDE;
        case H8: return BLACK_KINGSIDE;
        case A8: return BLACK_QUEENSIDE;
        default: return 0;
    }
}

// A FEN move counter: digits only, and short enough to never overflow an int.
bool isCounter(const std::string& text) {
    return !text.empty() && text.size() <= 9 &&
           text.find_first_not_of("0123456789") == std::string::npos;
}

}  // namespace

Board::Board() { setFen("rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"); }

void Board::clear() {
    std::fill(std::begin(byType_), std::end(byType_), 0);
    std::fill(std::begin(byColor_), std::end(byColor_), 0);
    std::fill(std::begin(pieceAt_), std::end(pieceAt_), NO_PIECE);
    side_ = WHITE;
    castling_ = 0;
    enPassant_ = NO_SQUARE;
    halfmoves_ = 0;
}

void Board::put(Color c, PieceType t, Square s) {
    byType_[t] |= bit(s);
    byColor_[c] |= bit(s);
    pieceAt_[s] = t;
}

void Board::remove(Color c, Square s) {
    byType_[pieceAt_[s]] ^= bit(s);
    byColor_[c] ^= bit(s);
    pieceAt_[s] = NO_PIECE;
}

bool Board::setFen(const std::string& fen) {
    std::istringstream in(fen);
    std::string placement, side, castling = "-", enPassant = "-";
    std::string halfmoves = "0", fullmoves = "1", extra;
    if (!(in >> placement >> side)) return false;
    in >> castling >> enPassant >> halfmoves >> fullmoves;  // these may be left out
    if (in >> extra) return false;

    if (side != "w" && side != "b") return false;
    if (castling != "-" && castling.find_first_not_of("KQkq") != std::string::npos) return false;
    if (enPassant != "-" && (enPassant.size() != 2 || enPassant[0] < 'a' || enPassant[0] > 'h' ||
                             (enPassant[1] != '3' && enPassant[1] != '6')))
        return false;
    if (!isCounter(halfmoves) || !isCounter(fullmoves)) return false;

    Board b(*this);
    b.clear();
    b.side_ = side == "w" ? WHITE : BLACK;
    b.halfmoves_ = std::stoi(halfmoves);

    int file = 0, rank = 7;
    for (char c : placement) {
        if (c == '/') {
            if (file != 8 || rank == 0) return false;
            file = 0;
            rank--;
        } else if (c >= '1' && c <= '8') {
            file += c - '0';
            if (file > 8) return false;
        } else {
            bool black = c >= 'a';
            auto type = std::string("pnbrqk").find(black ? c : char(c + 32));
            if (type == std::string::npos || file > 7) return false;
            b.put(black ? BLACK : WHITE, PieceType(type), rank * 8 + file++);
        }
    }
    if (rank != 0 || file != 8) return false;

    constexpr Bitboard BACK_RANKS = 0xFF000000000000FFULL;
    if (popcount(b.pieces(WHITE, KING)) != 1 || popcount(b.pieces(BLACK, KING)) != 1) return false;
    if (popcount(b.pieces(WHITE)) > 16 || popcount(b.pieces(BLACK)) > 16) return false;
    if (b.pieces(PAWN) & BACK_RANKS) return false;
    // The side that just moved cannot have left its king in check.
    if (b.attackersTo(b.kingSquare(~b.side_), b.side_, b.occupied())) return false;

    // Keep only the castling rights that match the king and rook squares.
    auto addRight = [&](char symbol, CastlingRight right, Color c, Square king, Square rook) {
        if (castling.find(symbol) != std::string::npos && (b.pieces(c, KING) & bit(king)) &&
            (b.pieces(c, ROOK) & bit(rook)))
            b.castling_ |= right;
    };
    addRight('K', WHITE_KINGSIDE, WHITE, E1, H1);
    addRight('Q', WHITE_QUEENSIDE, WHITE, E1, A1);
    addRight('k', BLACK_KINGSIDE, BLACK, E8, H8);
    addRight('q', BLACK_QUEENSIDE, BLACK, E8, A8);

    // Keep the en passant square only if a pawn really could have just passed it
    // and, as in makeMove, an enemy pawn stands ready to capture.
    int epRank = b.side_ == WHITE ? 5 : 2;
    if (enPassant != "-" && enPassant[1] == char('1' + epRank)) {
        Square ep = epRank * 8 + (enPassant[0] - 'a');
        int forward = b.side_ == WHITE ? 8 : -8;
        if ((b.pieces(~b.side_, PAWN) & bit(ep - forward)) &&
            !(b.occupied() & (bit(ep) | bit(ep + forward))) &&
            (PAWN_ATTACKS[~b.side_][ep] & b.pieces(b.side_, PAWN)))
            b.enPassant_ = int8_t(ep);
    }

    *this = b;
    return true;
}

void Board::makeMove(Move m) {
    assert(!m.isNull());
    const Square from = m.from(), to = m.to();
    const Color us = side_, them = ~side_;
    const PieceType piece = pieceAt_[from];
    const int forward = us == WHITE ? 8 : -8;

    halfmoves_++;
    if (pieceAt_[to] != NO_PIECE) {
        remove(them, to);
        halfmoves_ = 0;
    } else if (piece == PAWN && to == enPassant_) {
        remove(them, to - forward);
    }

    remove(us, from);
    put(us, m.isPromotion() ? m.promotion() : piece, to);

    enPassant_ = NO_SQUARE;
    if (piece == PAWN) {
        halfmoves_ = 0;
        // Only remember the square if an enemy pawn stands ready to capture.
        if (to - from == 2 * forward &&
            (PAWN_ATTACKS[us][from + forward] & pieces(them, PAWN)))
            enPassant_ = int8_t(from + forward);
    } else if (piece == KING && to - from == 2) {  // kingside castling
        remove(us, to + 1);
        put(us, ROOK, to - 1);
    } else if (piece == KING && from - to == 2) {  // queenside castling
        remove(us, to - 2);
        put(us, ROOK, to + 1);
    }

    castling_ &= ~(rightsLostAt(from) | rightsLostAt(to));
    side_ = them;
}

Bitboard Board::attackersTo(Square s, Color by, Bitboard occ) const {
    return byColor_[by] &
           ((PAWN_ATTACKS[~by][s] & byType_[PAWN]) | (KNIGHT_ATTACKS[s] & byType_[KNIGHT]) |
            (KING_ATTACKS[s] & byType_[KING]) |
            (bishopAttacks(s, occ) & (byType_[BISHOP] | byType_[QUEEN])) |
            (rookAttacks(s, occ) & (byType_[ROOK] | byType_[QUEEN])));
}
