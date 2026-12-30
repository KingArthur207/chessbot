#include "attacks.h"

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

// Multiplying the occupied squares of a mask by its magic number gives an index
// into the attack table that is different for every different set of attacks.
// The numbers were found by trial and error.
constexpr Bitboard ROOK_MAGIC_NUMBERS[64] = {
    0x2080002840021081ULL, 0x0040400020001000ULL, 0x8680088010002000ULL, 0x0500050010000920ULL,
    0x4A00020004108860ULL, 0x0100020801000400ULL, 0x0280020003000080ULL, 0x408000330000C080ULL,
    0x10A0802080004000ULL, 0x0600404010002000ULL, 0x0090801000200082ULL, 0x0408800800821000ULL,
    0x2004800800040082ULL, 0x8181000209000400ULL, 0x8042004411020088ULL, 0x5002000208A10044ULL,
    0x2230410029008000ULL, 0x0050044040042001ULL, 0x0800110045002000ULL, 0x1011010008100022ULL,
    0x2089010004100800ULL, 0x0001010008020400ULL, 0x0203040002010810ULL, 0x0049020000413084ULL,
    0x04A0882080084000ULL, 0x0040500040002008ULL, 0x1081004100102000ULL, 0x0201000900201002ULL,
    0x2802001200040820ULL, 0x1001000300080400ULL, 0x010C010400081002ULL, 0x0010105200040081ULL,
    0x2080400081800020ULL, 0x0000802101004004ULL, 0x00D0110043002000ULL, 0x0020220012000B40ULL,
    0x4088800800800400ULL, 0x0104800200800400ULL, 0x0000412804000210ULL, 0x0002108902000064ULL,
    0x0401204001818010ULL, 0x8020003000404000ULL, 0x2201428512020020ULL, 0x4042000820120040ULL,
    0x0888000402004040ULL, 0x8003000804010002ULL, 0xA1A9481001040082ULL, 0x0004040080420001ULL,
    0x0401228001401A80ULL, 0x0000402082010600ULL, 0x8010801000200080ULL, 0x30110A1000210100ULL,
    0x00E0080080040080ULL, 0x0204000200048080ULL, 0x0080301288010400ULL, 0x00000881004C0200ULL,
    0x8080012010408701ULL, 0xC009001024408206ULL, 0x2100200040100D01ULL, 0x08221001083D0061ULL,
    0x0002001008200502ULL, 0x0409000204000801ULL, 0x0004020090012824ULL, 0x0210088112452402ULL,
};

constexpr Bitboard BISHOP_MAGIC_NUMBERS[64] = {
    0x01C0100082164144ULL, 0x4004840800510808ULL, 0x80101400A2220640ULL, 0x302904010C000024ULL,
    0x1802021000004201ULL, 0x0241042004000048ULL, 0x0006022221040023ULL, 0x2004802808040408ULL,
    0x1C0040380820E080ULL, 0x108420A106048100ULL, 0x0004883089020800ULL, 0x0008082080200043ULL,
    0x1002011040420000ULL, 0x0010884808045000ULL, 0x0200030482104261ULL, 0x400800240A080408ULL,
    0x0C44060909100C00ULL, 0x0008102250141080ULL, 0x0102062040810200ULL, 0x1A08022441410000ULL,
    0x0011020890400004ULL, 0x002A010020900800ULL, 0x0086180C02020204ULL, 0xD404821202010102ULL,
    0xA1096020A8200100ULL, 0x40090802E4281820ULL, 0x0004100201004483ULL, 0x0B880800102020A0ULL,
    0x1089080409004010ULL, 0x041002400C825000ULL, 0x0020920000881408ULL, 0x2010508006008C00ULL,
    0x0001603000281000ULL, 0x0002280A82209600ULL, 0x0022002200440800ULL, 0x2A81404801028200ULL,
    0x0800510040040040ULL, 0x0010009808108202ULL, 0x0504010402007404ULL, 0x90180200200080AAULL,
    0x888C100290004928ULL, 0x0400691008605000ULL, 0x0101482288089000ULL, 0x3002004012001046ULL,
    0x0832200413001010ULL, 0x0004100093080201ULL, 0x02100200A1201402ULL, 0x0026086A028100A0ULL,
    0x0400840108400200ULL, 0x0244840082110000ULL, 0x2884060201442000ULL, 0x4818005184240300ULL,
    0x0288804290410122ULL, 0x2000088248020082ULL, 0x221090010800A004ULL, 0x4110440084004000ULL,
    0x000014010C300400ULL, 0x0020A1040C844480ULL, 0x0401000100411024ULL, 0x02180110006A0800ULL,
    0x0200080608210100ULL, 0x001000C090228680ULL, 0x0400202082420854ULL, 0xC2441D0204040082ULL,
};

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

void initMagics(Magic magics[64], const Bitboard numbers[64], Bitboard* table, const int (&dirs)[4][2]) {
    for (Square s = 0; s < 64; s++) {
        Magic& m = magics[s];
        m.mask = relevantSquares(s, dirs);
        m.magic = numbers[s];
        m.shift = 64 - popcount(m.mask);
        m.table = table;
        table += 1 << popcount(m.mask);

        // Store the attacks for every subset of the mask.
        Bitboard subset = 0;
        do {
            m.table[(subset * m.magic) >> m.shift] = slideAttacks(s, subset, dirs);
            subset = (subset - m.mask) & m.mask;
        } while (subset);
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

    initMagics(ROOK_MAGICS, ROOK_MAGIC_NUMBERS, rookTable, ROOK_DIRS);
    initMagics(BISHOP_MAGICS, BISHOP_MAGIC_NUMBERS, bishopTable, BISHOP_DIRS);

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
