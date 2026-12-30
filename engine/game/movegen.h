#pragma once
#include "board.h"

// Every legal move in the position. Empty means checkmate or stalemate.
MoveList getAllMoves(const Board& board);

// Number of move sequences of the given length: the standard way to check a
// move generator against known results.
uint64_t perft(const Board& board, int depth);
