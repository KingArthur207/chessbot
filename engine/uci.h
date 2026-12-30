// Universal Chess Interface: the text protocol between a chess GUI and the engine.
// Specification: https://backscattering.de/chess/uci/
#pragma once
#include <string>

// Reads commands from stdin and answers on stdout until "quit" or end of input.
void runUci();

// Prints one line to the GUI. Safe to call from any thread: use this rather than
// std::cout, for example for "info" lines sent during a search.
void sendLine(const std::string& line);
