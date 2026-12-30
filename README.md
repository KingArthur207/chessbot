# chessbot

A UCI chess engine in C++, and a local page to play against it. For now the
engine plays random legal moves.

```
make play    # build, then open http://localhost:8000
make test    # build and run all tests
```

Needs a C++17 compiler and Python 3. Nothing to install.

## Where things are

| Path | What it does |
| --- | --- |
| `engine/engine.cpp` | **Decides the move.** `Engine::play` receives the board and returns a move. |
| `engine/uci.cpp` | Talks UCI over stdin/stdout and runs `play` on its own thread. |
| `engine/game/` | The rules of chess, using bitboards. `getAllMoves(board)` lists the legal moves. |
| `interface/` | The page, its server, and a separate Python version of the rules that referees the games. |
| `tests/` | Rules, published move counts (perft), UCI and server tests. |

## Writing the engine

To look ahead, copy the board and play a move on the copy:

```cpp
for (Move move : getAllMoves(board)) {
    Board next = board;
    next.makeMove(move);
    // evaluate next...
}
```

A long search must check `stop` regularly and return soon after it becomes
true. Print progress with `sendLine("info ...")` from `uci.h`, never with
`std::cout`, so that lines from different threads do not mix.

To use another UCI program in the interface:
`python3 interface/server.py --engine path/to/engine`.
