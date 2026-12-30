// The chess engine: given a position, decide which move to play.
#pragma once
#include <atomic>
#include <cstdint>
#include <optional>
#include <vector>

#include "game/board.h"

// What the GUI asked for in its "go" command. Times are in milliseconds.
struct SearchLimits {
    std::vector<Move> searchMoves;  // if not empty, only these moves may be played
    std::optional<int64_t> whiteTime, blackTime, whiteIncrement, blackIncrement;
    std::optional<int64_t> movesToGo, depth, nodes, mate, moveTime;
    bool infinite = false;
    bool ponder = false;  // no Ponder option is offered yet, so GUIs should not ask
};

class Engine {
public:
    // Called when a new game starts: forget anything learned from the last one.
    void newGame();

    // Receives the board and returns the move to play, or the null move if
    // there is no legal move. A long search must return soon after `stop`
    // becomes true, still with a legal move.
    // The board does not know the earlier positions of the game, so play()
    // cannot see draws by repetition yet.
    Move play(const Board& board, const SearchLimits& limits, const std::atomic<bool>& stop);
};
