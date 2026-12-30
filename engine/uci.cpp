#include "uci.h"

#include <pthread.h>

#include <algorithm>
#include <atomic>
#include <condition_variable>
#include <iostream>
#include <map>
#include <mutex>
#include <optional>
#include <sstream>
#include <system_error>
#include <vector>

#include "engine.h"
#include "game/movegen.h"

namespace {

using Tokens = std::vector<std::string>;

// Finds the legal move written as `text`, or the null move if there is none.
Move parseMove(const Board& board, const std::string& text) {
    for (Move m : getAllMoves(board))
        if (m.toUci() == text) return m;
    return Move();
}

std::optional<int64_t> parseNumber(const std::string& text) {
    std::istringstream in(text);
    int64_t value;
    if (in >> value && in.eof()) return value;
    return std::nullopt;
}

// Reads the arguments of "go". Unknown words are skipped.
SearchLimits parseLimits(const Board& board, const Tokens& args) {
    SearchLimits limits;
    const std::map<std::string, std::optional<int64_t>*> numbers = {
        {"wtime", &limits.whiteTime},     {"btime", &limits.blackTime},
        {"winc", &limits.whiteIncrement}, {"binc", &limits.blackIncrement},
        {"movestogo", &limits.movesToGo}, {"depth", &limits.depth},
        {"nodes", &limits.nodes},         {"mate", &limits.mate},
        {"movetime", &limits.moveTime},
    };
    bool readingMoves = false;  // true after "searchmoves"
    for (size_t i = 0; i < args.size(); i++) {
        const std::string& word = args[i];
        if (auto number = numbers.find(word); number != numbers.end()) {
            readingMoves = false;
            if (i + 1 == args.size()) break;
            if (auto value = parseNumber(args[i + 1])) {
                *number->second = value;
                i++;
            }
        } else if (word == "infinite") {
            readingMoves = false;
            limits.infinite = true;
        } else if (word == "ponder") {
            readingMoves = false;
            limits.ponder = true;
        } else if (word == "searchmoves") {
            readingMoves = true;
        } else if (readingMoves) {
            const Move m = parseMove(board, word);
            auto& moves = limits.searchMoves;
            if (m.isNull())
                sendLine("info string ignored illegal searchmove " + word);
            else if (std::find(moves.begin(), moves.end(), m) == moves.end())
                moves.push_back(m);
        }
    }
    return limits;
}

// Prints the number of positions behind each move, then the total.
void runPerft(const Board& board, int depth) {
    uint64_t total = depth == 0 ? 1 : 0;
    if (depth > 0) {
        for (Move m : getAllMoves(board)) {
            Board next = board;
            next.makeMove(m);
            const uint64_t nodes = perft(next, depth - 1);
            sendLine(m.toUci() + ": " + std::to_string(nodes));
            total += nodes;
        }
    }
    sendLine("Nodes searched: " + std::to_string(total));
}

// Two threads: the main thread reads commands, and each "go" starts a search
// thread that runs Engine::play and prints the "bestmove".
class UciSession {
public:
    ~UciSession() {
        stop();
        joinSearch();
    }

    void run() {
        std::string line;
        while (std::getline(std::cin, line)) {
            std::istringstream in(line);
            Tokens tokens;
            for (std::string t; in >> t;) tokens.push_back(t);
            if (!handle(tokens)) return;
        }
    }

private:
    // Returns false on "quit".
    bool handle(const Tokens& tokens) {
        // The protocol says to skip unknown words and act on the rest of the line.
        for (size_t i = 0; i < tokens.size(); i++) {
            const std::string& command = tokens[i];
            const Tokens args(tokens.begin() + long(i) + 1, tokens.end());
            if (command == "quit") return false;
            if (command == "uci") {
                sendLine("id name ChessBot 0.1");
                sendLine("id author ChessBot developers");
                sendLine("uciok");
            } else if (command == "isready") {
                sendLine("readyok");
            } else if (command == "ucinewgame") {
                newGame();
            } else if (command == "position") {
                position(args);
            } else if (command == "go") {
                go(args);
            } else if (command == "stop") {
                stop();
            } else if (command == "ponderhit") {
                ponderHit();
            } else if (command == "setoption" || command == "register" || command == "debug") {
                // Valid, but there are no options, registration or debug output yet.
            } else {
                continue;  // unknown word
            }
            return true;
        }
        return true;
    }

    void newGame() {
        if (!waitUntilIdle()) {
            sendLine("info string ignored ucinewgame during a search");
            return;
        }
        engine_.newGame();
        board_ = Board();
    }

    // position [startpos | fen <fen>] [moves <move>...]
    // Keeps the old position if anything is wrong. The running search, if any,
    // has its own copy of the board and is not affected.
    void position(const Tokens& args) {
        const auto moves = std::find(args.begin(), args.end(), "moves");
        Board board;
        if (!args.empty() && args[0] == "fen") {
            std::string fen;
            for (auto it = args.begin() + 1; it != moves; ++it) fen += *it + " ";
            if (!board.setFen(fen)) {
                sendLine("info string ignored position with invalid fen " + fen);
                return;
            }
        } else if (args.empty() || args[0] != "startpos") {
            sendLine("info string ignored position without startpos or fen");
            return;
        }
        if (moves != args.end()) {
            for (auto it = moves + 1; it != args.end(); ++it) {
                const Move m = parseMove(board, *it);
                if (m.isNull()) {
                    sendLine("info string ignored position with illegal move " + *it);
                    return;
                }
                board.makeMove(m);
            }
        }
        board_ = board;
    }

    void go(const Tokens& args) {
        if (!waitUntilIdle()) {
            sendLine("info string ignored go during a search");
            return;
        }
        // Not part of UCI, but a common extension: "go perft <depth>".
        // It runs on this thread, so other commands wait until it is done.
        if (!args.empty() && args[0] == "perft") {
            const auto depth = args.size() > 1 ? parseNumber(args[1]) : std::nullopt;
            if (depth && *depth >= 0 && *depth <= 100) runPerft(board_, int(*depth));
            else sendLine("info string usage: go perft <depth>");
            return;
        }
        searchBoard_ = board_;
        limits_ = parseLimits(board_, args);
        stop_ = false;
        infinite_ = limits_.infinite;
        pondering_ = limits_.ponder;
        searching_ = true;
        startSearch();
    }

    // Uses pthread because std::thread cannot set the stack size, and its 512 KB
    // on macOS is too little for a deep recursive search.
    void startSearch() {
        pthread_attr_t attributes;
        pthread_attr_init(&attributes);
        pthread_attr_setstacksize(&attributes, SEARCH_STACK_BYTES);
        auto run = [](void* session) -> void* {
            static_cast<UciSession*>(session)->search();
            return nullptr;
        };
        const int error = pthread_create(&searchThread_, &attributes, run, this);
        pthread_attr_destroy(&attributes);
        if (error) throw std::system_error(error, std::generic_category(), "search thread");
        threadStarted_ = true;
    }

    void joinSearch() {
        if (threadStarted_) pthread_join(searchThread_, nullptr);
        threadStarted_ = false;
    }

    // Runs on the search thread. Prints exactly one "bestmove".
    void search() {
        const Move best = engine_.play(searchBoard_, limits_, stop_);
        {
            // "go infinite" and "go ponder" may not answer until the GUI says so.
            std::unique_lock<std::mutex> lock(mutex_);
            mayAnswer_.wait(lock, [this] { return !infinite_ && !pondering_; });
        }
        searching_ = false;  // before answering: the next "go" may follow at once
        sendLine("bestmove " + best.toUci());  // 0000 if there is no legal move
    }

    void stop() {
        stop_ = true;
        std::lock_guard<std::mutex> lock(mutex_);
        infinite_ = pondering_ = false;
        mayAnswer_.notify_one();
    }

    // The opponent played the expected move: carry on as a normal search.
    void ponderHit() {
        std::lock_guard<std::mutex> lock(mutex_);
        pondering_ = false;
        mayAnswer_.notify_one();
    }

    // Returns false if a search is running and has not been told to stop.
    // Otherwise waits for the last search thread to end.
    bool waitUntilIdle() {
        if (searching_ && !stop_) return false;
        joinSearch();
        return true;
    }

    Engine engine_;
    Board board_;

    static constexpr size_t SEARCH_STACK_BYTES = 8 << 20;
    pthread_t searchThread_;
    bool threadStarted_ = false;
    Board searchBoard_;    // what the search thread works on
    SearchLimits limits_;
    std::atomic<bool> searching_{false};  // from "go" until just before "bestmove"
    std::atomic<bool> stop_{false};       // tells Engine::play to return

    // Reasons to hold back "bestmove", protected by mutex_.
    std::mutex mutex_;
    std::condition_variable mayAnswer_;
    bool infinite_ = false;
    bool pondering_ = false;
};

}  // namespace

void sendLine(const std::string& line) {
    static std::mutex mutex;
    std::lock_guard<std::mutex> lock(mutex);
    std::cout << line << std::endl;
}

void runUci() {
    std::cin.tie(nullptr);  // reading must not touch std::cout behind sendLine's lock
    UciSession().run();
}
