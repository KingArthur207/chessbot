CXX ?= clang++
CXXFLAGS ?= -std=c++17 -O3 -march=native -pthread -Wall -Wextra -Wpedantic
SOURCES := $(wildcard engine/*.cpp engine/game/*.cpp)
HEADERS := $(wildcard engine/*.h engine/game/*.h)
ENGINE := build/chessbot

$(ENGINE): $(SOURCES) $(HEADERS) Makefile
	@mkdir -p build
	$(CXX) $(CXXFLAGS) $(SOURCES) -o $@

.PHONY: play test clean
play: $(ENGINE)
	python3 interface/server.py

test: $(ENGINE)
	python3 -m unittest discover -s tests -v

clean:
	rm -rf build
