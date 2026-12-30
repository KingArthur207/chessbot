// Basic types shared by the whole engine.
#pragma once
#include <cstdint>
#include <string>

using Bitboard = uint64_t;  // one bit per square, bit 0 = a1, bit 63 = h8
using Square = int;         // 0 = a1, 1 = b1, ... 63 = h8

constexpr Square NO_SQUARE = -1;

enum Color : uint8_t { WHITE, BLACK };
enum PieceType : uint8_t { PAWN, KNIGHT, BISHOP, ROOK, QUEEN, KING, NO_PIECE };

enum CastlingRight : uint8_t {
    WHITE_KINGSIDE = 1,
    WHITE_QUEENSIDE = 2,
    BLACK_KINGSIDE = 4,
    BLACK_QUEENSIDE = 8,
};

constexpr Color operator~(Color c) { return Color(c ^ 1); }
constexpr int fileOf(Square s) { return s & 7; }
constexpr int rankOf(Square s) { return s >> 3; }
constexpr Bitboard bit(Square s) { return 1ULL << s; }

inline int popcount(Bitboard b) { return __builtin_popcountll(b); }
inline Square firstSquare(Bitboard b) { return __builtin_ctzll(b); }  // b must not be 0
inline Square popSquare(Bitboard& b) {
    Square s = firstSquare(b);
    b &= b - 1;
    return s;
}

// A move packed in 16 bits: from (6), to (6), promotion piece (3, PAWN = none).
// Castling is stored as the king's two-square move, as in UCI.
class Move {
public:
    constexpr Move() = default;  // the null move
    constexpr Move(Square from, Square to, PieceType promotion = PAWN)
        : data_(uint16_t(from | to << 6 | promotion << 12)) {}

    constexpr Square from() const { return data_ & 63; }
    constexpr Square to() const { return data_ >> 6 & 63; }
    constexpr PieceType promotion() const { return PieceType(data_ >> 12); }
    constexpr bool isPromotion() const { return promotion() != PAWN; }
    constexpr bool isNull() const { return data_ == 0; }
    constexpr bool operator==(const Move& o) const { return data_ == o.data_; }

    // UCI notation: e2e4, e1g1 (castling), e7e8q (promotion), 0000 (null).
    std::string toUci() const {
        if (isNull()) return "0000";
        std::string s{char('a' + fileOf(from())), char('1' + rankOf(from())),
                      char('a' + fileOf(to())), char('1' + rankOf(to()))};
        if (isPromotion()) s += "pnbrqk"[promotion()];
        return s;
    }

private:
    uint16_t data_ = 0;
};

// Fixed-size list, so generating moves never allocates memory.
// No position reachable in a real game has more than 218 moves, and the most
// found with 15 queens (which setFen accepts) is 226, so 256 leaves room.
class MoveList {
public:
    void add(Move m) { moves_[size_++] = m; }
    int size() const { return size_; }
    bool empty() const { return size_ == 0; }
    Move& operator[](int i) { return moves_[i]; }
    Move operator[](int i) const { return moves_[i]; }
    Move* begin() { return moves_; }
    Move* end() { return moves_ + size_; }
    const Move* begin() const { return moves_; }
    const Move* end() const { return moves_ + size_; }

private:
    Move moves_[256];
    int size_ = 0;
};
