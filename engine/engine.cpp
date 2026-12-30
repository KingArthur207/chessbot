#include "engine.h"

#include <random>

#include "game/movegen.h"

void Engine::newGame() {
    // Nothing to forget yet.
}

// For now: any legal move, at random.
Move Engine::play(const Board& board, const SearchLimits& limits,
                  const std::atomic<bool>& /*stop*/) {
    static std::mt19937 rng(std::random_device{}());

    MoveList moves = getAllMoves(board);
    if (!limits.searchMoves.empty()) {  // the GUI limited the choice
        moves = MoveList();
        for (Move m : limits.searchMoves) moves.add(m);
    }
    if (moves.empty()) return Move();  // checkmate or stalemate

    std::uniform_int_distribution<int> pick(0, moves.size() - 1);
    return moves[pick(rng)];
}
