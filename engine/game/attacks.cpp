#include "attacks.h"

#include <cstring>
#include <random>

Bitboard PAWN_ATTACKS[2][64];
Bitboard KNIGHT_ATTACKS[64];
Bitboard KING_ATTACKS[64];
Bitboard BETWEEN[64][64];
Bitboard LINE[64][64];
Magic ROOK_MAGICS[64];
Magic BISHOP_MAGICS[64];

namespace {

Bitboard rookTable[102400];
Bitboard bishopTable[5248];

constexpr int ROOK_DIRS[4][2] = {{1, 0}, {-1, 0}, {0, 1}, {0, -1}};
constexpr int BISHOP_DIRS[4][2] = {{1, 1}, {1, -1}, {-1, 1}, {-1, -1}};

bool onBoard(int file, int rank) { return file >= 0 && file < 8 && rank >= 0 && rank < 8; }

template <int N>
Bitboard stepAttacks(Square s, const int (&steps)[N][2]) {
    Bitboard result = 0;
    for (auto& d : steps) {
        int f = fileOf(s) + d[0], r = rankOf(s) + d[1];
        if (onBoard(f, r)) result |= bit(r * 8 + f);
    }
    return result;
}

// Slow ray walk, only used to fill the tables.
Bitboard slideAttacks(Square s, Bitboard occ, const int (&dirs)[4][2]) {
    Bitboard result = 0;
    for (auto& d : dirs) {
        int f = fileOf(s) + d[0], r = rankOf(s) + d[1];
        for (; onBoard(f, r); f += d[0], r += d[1]) {
            result |= bit(r * 8 + f);
            if (occ & bit(r * 8 + f)) break;
        }
    }
    return result;
}

// Squares whose occupancy matters: the rays without their last square.
Bitboard relevantSquares(Square s, const int (&dirs)[4][2]) {
    Bitboard result = 0;
    for (auto& d : dirs) {
        int f = fileOf(s) + d[0], r = rankOf(s) + d[1];
        for (; onBoard(f + d[0], r + d[1]); f += d[0], r += d[1]) result |= bit(r * 8 + f);
    }
    return result;
}

void initMagics(Magic magics[64], Bitboard* table, const int (&dirs)[4][2]) {
    std::mt19937_64 rng(20240229);  // fixed seed: same tables on every run
    static Bitboard occupancy[4096], attacks[4096];
    static int usedBy[4096];

    for (Square s = 0; s < 64; s++) {
        Magic& m = magics[s];
        m.mask = relevantSquares(s, dirs);
        int bits = popcount(m.mask);
        int size = 1 << bits;
        m.shift = 64 - bits;
        m.table = table;
        table += size;

        // Enumerate every subset of the mask.
        Bitboard subset = 0;
        for (int i = 0; i < size; i++) {
            occupancy[i] = subset;
            attacks[i] = slideAttacks(s, subset, dirs);
            subset = (subset - m.mask) & m.mask;
        }

        // Try sparse random numbers until one maps every subset without conflict.
        std::memset(usedBy, 0, sizeof usedBy);
        for (int attempt = 1, i = 0; i < size; attempt++) {
            do {
                m.magic = rng() & rng() & rng();
            } while (popcount((m.mask * m.magic) >> 56) < 6);
            for (i = 0; i < size; i++) {
                auto index = (occupancy[i] * m.magic) >> m.shift;
                if (usedBy[index] < attempt) {
                    usedBy[index] = attempt;
                    m.table[index] = attacks[i];
                } else if (m.table[index] != attacks[i]) {
                    break;
                }
            }
        }
    }
}

}  // namespace

void initAttacks() {
    constexpr int KNIGHT[8][2] = {{1, 2}, {2, 1}, {2, -1}, {1, -2}, {-1, -2}, {-2, -1}, {-2, 1}, {-1, 2}};
    constexpr int KING_STEPS[8][2] = {{1, 0}, {1, 1}, {0, 1}, {-1, 1}, {-1, 0}, {-1, -1}, {0, -1}, {1, -1}};
    constexpr int WHITE_PAWN[2][2] = {{-1, 1}, {1, 1}};
    constexpr int BLACK_PAWN[2][2] = {{-1, -1}, {1, -1}};

    for (Square s = 0; s < 64; s++) {
        KNIGHT_ATTACKS[s] = stepAttacks(s, KNIGHT);
        KING_ATTACKS[s] = stepAttacks(s, KING_STEPS);
        PAWN_ATTACKS[WHITE][s] = stepAttacks(s, WHITE_PAWN);
        PAWN_ATTACKS[BLACK][s] = stepAttacks(s, BLACK_PAWN);
    }

    initMagics(ROOK_MAGICS, rookTable, ROOK_DIRS);
    initMagics(BISHOP_MAGICS, bishopTable, BISHOP_DIRS);

    for (Square a = 0; a < 64; a++)
        for (Square b = 0; b < 64; b++) {
            if (a == b) continue;
            if (rookAttacks(a, 0) & bit(b)) {
                BETWEEN[a][b] = rookAttacks(a, bit(b)) & rookAttacks(b, bit(a));
                LINE[a][b] = (rookAttacks(a, 0) & rookAttacks(b, 0)) | bit(a) | bit(b);
            } else if (bishopAttacks(a, 0) & bit(b)) {
                BETWEEN[a][b] = bishopAttacks(a, bit(b)) & bishopAttacks(b, bit(a));
                LINE[a][b] = (bishopAttacks(a, 0) & bishopAttacks(b, 0)) | bit(a) | bit(b);
            }
        }
}
