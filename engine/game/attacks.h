// Precomputed attack tables. Sliding pieces use magic bitboards.
#pragma once
#include "types.h"

struct Magic {
    Bitboard mask;
    Bitboard magic;
    Bitboard* table;
    int shift;
    Bitboard lookup(Bitboard occupied) const {
        return table[((occupied & mask) * magic) >> shift];
    }
};

extern Bitboard PAWN_ATTACKS[2][64];
extern Bitboard KNIGHT_ATTACKS[64];
extern Bitboard KING_ATTACKS[64];
extern Bitboard BETWEEN[64][64];  // squares strictly between two aligned squares
extern Bitboard LINE[64][64];     // the full line through two aligned squares
extern Magic ROOK_MAGICS[64];
extern Magic BISHOP_MAGICS[64];

// Must be called once at startup, before any Board is used.
void initAttacks();

inline Bitboard rookAttacks(Square s, Bitboard occ) { return ROOK_MAGICS[s].lookup(occ); }
inline Bitboard bishopAttacks(Square s, Bitboard occ) { return BISHOP_MAGICS[s].lookup(occ); }
