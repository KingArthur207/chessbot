"""Runs a UCI chess engine as a subprocess and asks it for moves."""

import os
import queue
import signal
import subprocess
import threading
import time
from contextlib import suppress

START_TIMEOUT = 5.0  # seconds to answer "uci" and "isready"
MOVE_GRACE = 5.0     # extra seconds on top of movetime before we give up
QUIT_TIMEOUT = 0.5   # seconds to exit after "quit" before being killed


class EngineCrashed(Exception):
    """The engine could not be started, or its process ended."""


class EngineTimeout(Exception):
    """The engine is running but did not answer in time."""


class UciEngine:
    """One engine process. Call start() once, then best_move() for each move."""

    def __init__(self, path):
        # Its own session, so Ctrl-C reaches only us and we shut the engine down.
        try:
            self.process = subprocess.Popen(
                [str(path)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                encoding="utf-8", errors="replace", start_new_session=True)
        except OSError as error:
            raise EngineCrashed(str(error)) from error
        self.lines = queue.Queue()
        threading.Thread(target=self._read_output, daemon=True).start()

    def start(self, timeout=START_TIMEOUT):
        """Handshake, then tell the engine a new game begins."""
        self._send("uci")
        self._wait_for("uciok", timeout)
        self._send("ucinewgame")
        self._send("isready")
        self._wait_for("readyok", timeout)

    def best_move(self, start_fen, moves, movetime_ms, grace=MOVE_GRACE):
        """The engine's reply as sent (maybe illegal). start_fen None = standard start."""
        position = f"position fen {start_fen}" if start_fen else "position startpos"
        if moves:
            position += " moves " + " ".join(moves)
        self._send(position)
        self._send(f"go movetime {movetime_ms}")
        words = self._wait_for("bestmove", movetime_ms / 1000 + grace)
        return words[1] if len(words) > 1 else ""

    def close(self):
        """End the process: politely first, then by force. Safe to call twice."""
        with suppress(EngineCrashed):
            self._send("quit")
        try:
            self.process.wait(QUIT_TIMEOUT)
        except subprocess.TimeoutExpired:
            with suppress(OSError):  # it may have just ended
                os.killpg(self.process.pid, signal.SIGKILL)  # and anything it started
            self.process.wait()
        with suppress(OSError):
            self.process.stdin.close()

    def _send(self, command):
        try:
            self.process.stdin.write(command + "\n")
            self.process.stdin.flush()
        except (OSError, ValueError) as error:  # ValueError: pipe already closed
            raise EngineCrashed("the engine is not running") from error

    def _wait_for(self, keyword, timeout):
        """Skip lines until one starts with keyword; return its words."""
        deadline = time.monotonic() + timeout
        while True:
            remaining = deadline - time.monotonic()
            try:
                if remaining <= 0:  # even if the engine keeps printing other lines
                    raise queue.Empty
                line = self.lines.get(timeout=remaining)
            except queue.Empty:
                raise EngineTimeout(f"no {keyword} within {timeout} s") from None
            if line is None:
                raise EngineCrashed(f"the engine exited before {keyword}")
            words = line.split()
            if words and words[0] == keyword:
                return words

    def _read_output(self):
        """Reader thread: queue every line, then None when the process ends."""
        with self.process.stdout as output:
            for line in output:
                self.lines.put(line)
        self.lines.put(None)
