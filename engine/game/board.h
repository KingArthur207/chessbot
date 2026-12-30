// The position: where the pieces are, whose turn it is, castling, en passant.
//
// A Board is small and cheap to copy, so there is no "unmake": to look ahead,
// copy the board and make the move on the copy.
#pragma once
#include <string>

#include "types.h"

class Board {
public:
    Board();  // standard starting position

    // Loads a FEN. Returns false and leaves the board untouched if it is invalid.
    bool setFen(const std::string& fen);

    // Plays a move. The move must be legal (see getAllMoves).
    void makeMove(Move m);

    Color sideToMove() const { return side_; }
    Square enPassantSquare() const { return enPassant_; }
    bool canCastle(CastlingRight right) const { return castling_ & right; }
    int halfmoveClock() const { return halfmoves_; }

    PieceType pieceAt(Square s) const { return pieceAt_[s]; }
    Bitboard pieces(Color c) const { return byColor_[c]; }
    Bitboard pieces(PieceType t) const { return byType_[t]; }
    Bitboard pieces(Color c, PieceType t) const { return byColor_[c] & byType_[t]; }
    Bitboard occupied() const { return byColor_[WHITE] | byColor_[BLACK]; }
    Square kingSquare(Color c) const { return firstSquare(pieces(c, KING)); }

    // Pieces of color `by` attacking `s`, given a set of occupied squares.
    Bitboard attackersTo(Square s, Color by, Bitboard occ) const;
    bool inCheck() const { return attackersTo(kingSquare(side_), ~side_, occupied()); }

private:
    void clear();
    void put(Color c, PieceType t, Square s);
    void remove(Color c, Square s);

    Bitboard byType_[6] = {};
    Bitboard byColor_[2] = {};
    PieceType pieceAt_[64] = {};
    Color side_ = WHITE;
    uint8_t castling_ = 0;
    int8_t enPassant_ = NO_SQUARE;
    int halfmoves_ = 0;
};
