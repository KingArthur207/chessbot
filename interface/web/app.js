"use strict";

// The page never works out chess rules. The server sends the whole game state
// after every request, and the page draws it and asks for the next move.

const FILES = "abcdefgh";
const PIECE_NAMES = { p: "pawn", n: "knight", b: "bishop", r: "rook", q: "queen", k: "king" };
// U+FE0E asks for the plain text glyph instead of an emoji.
const GLYPHS = { p: "♟\uFE0E", n: "♞\uFE0E", b: "♝\uFE0E", r: "♜\uFE0E", q: "♛\uFE0E", k: "♚\uFE0E" };

const REPLY_DELAY = 300;         // ms before the engine answers a human
const REQUEST_TIMEOUT = 60000;   // ms before the server counts as lost
const MAX_ENGINE_CONFLICTS = 5;  // refused engine moves in a row before giving up
const DRAG_DISTANCE = 5;         // px the pointer moves before a click becomes a drag

const element = (id) => document.getElementById(id);

let game = null;         // last state from the server
let pieces = {};         // square -> { color, type }, read from game.fen
let flipped = false;     // black at the bottom
let paused = false;      // engine vs engine only
let selected = null;     // square of the selected piece
let focused = "e2";      // square reached with the Tab key
let sentMove = null;     // human move shown while the server confirms it
let promotionMove = null; // "e7e8" while the picker is open
let drag = null;         // { from, x, y, ghost }, ghost is null until the piece moves
let ignoreClick = false; // the browser sends a click after a drag

let waiting = null;      // request in flight: null, "engine" or "user"
let latestRequest = 0;
let engineTimer = null;
let engineConflicts = 0;
let problem = null;      // message shown with the Retry button


// ---- Reading the state ----

function readPieces(fen) {
  const result = {};
  fen.split(" ")[0].split("/").forEach((row, rowIndex) => {
    let file = 0;
    for (const symbol of row) {
      if (symbol >= "1" && symbol <= "8") {
        file += Number(symbol);
      } else {
        const type = symbol.toLowerCase();
        result[FILES[file] + (8 - rowIndex)] = { color: symbol === type ? "black" : "white", type };
        file += 1;
      }
    }
  });
  return result;
}

// Groups the moves into numbered rows. A game can start from any position, so
// the first number is worked out backwards from the current one.
function moveRows(state) {
  const halfMovesNow = 2 * (Number(state.fen.split(" ")[5]) - 1) + (state.turn === "black" ? 1 : 0);
  const rows = [];
  state.sans.forEach((san, index) => {
    const halfMove = halfMovesNow - state.sans.length + index;
    const whiteMoved = halfMove % 2 === 0;
    if (whiteMoved || rows.length === 0) {
      rows.push({ number: Math.floor(halfMove / 2) + 1, white: whiteMoved ? san : "…", black: "" });
    }
    if (!whiteMoved) rows.at(-1).black = san;
  });
  return rows;
}

function capitalize(text) {
  return text[0].toUpperCase() + text.slice(1);
}

function engineOnly() {
  return game !== null && game.white === "engine" && game.black === "engine";
}

function statusText() {
  if (!game) return problem ? "Not connected" : "Connecting…";
  if (game.outcome) {
    const { result, reason } = game.outcome;
    if (result === "1/2-1/2") return `Draw: ${reason}`;
    return `${result === "1-0" ? "White" : "Black"} wins: ${reason}`;
  }
  const side = capitalize(game.turn);
  let text = `${side} to move`;
  if (paused) text = `Paused, ${game.turn} to move`;
  else if (!engineOnly() && game[game.turn] === "engine") text = `${side} (engine) is thinking…`;
  return game.check ? `${text}, in check` : text;
}

function canMove() {
  return game !== null && !game.outcome && !waiting && game[game.turn] === "human";
}

function isMovable(square) {
  return canMove() && pieces[square]?.color === game.turn;
}

function isTarget(square) {
  return selected !== null && canMove() && game.legalMoves.some((move) => move.startsWith(selected + square));
}


// ---- Talking to the server ----

async function request(path, body) {
  const options = { signal: AbortSignal.timeout(REQUEST_TIMEOUT), cache: "no-store" };
  if (body) {
    options.method = "POST";
    options.headers = { "Content-Type": "application/json" };
    options.body = JSON.stringify(body);
  }
  let response;
  let data;
  try {
    response = await fetch(path, options);
    data = await response.json();
  } catch {
    return { status: 0, error: "Can't reach the server. Check that it is running, then retry." };
  }
  if (response.ok) return { status: response.status, state: data };
  return { status: response.status, error: data.error || `Server error ${response.status}` };
}

// Sends a request and shows the state that comes back. A reply is dropped if a
// newer request was sent meanwhile, for example New game while the engine was
// thinking. Returns the HTTP status and error so callers can add their own handling.
async function send(kind, path, body) {
  clearTimeout(engineTimer);
  latestRequest += 1;
  const id = latestRequest;
  waiting = kind;
  render();

  const reply = await request(path, body);
  if (id !== latestRequest) return reply;
  waiting = null;
  sentMove = null;

  if (reply.state) {
    if (kind === "engine") engineConflicts = 0;
    showState(reply.state);
  } else {
    if (kind === "engine") engineConflicts += 1;
    const refused = reply.status >= 400 && reply.status < 500;
    if (refused && path !== "/api/state" && engineConflicts < MAX_ENGINE_CONFLICTS) {
      await loadState(); // the page was out of date
    } else {
      problem = reply.error;
      render();
    }
  }
  return reply;
}

function loadState() {
  return send("user", "/api/state");
}

function showState(state) {
  const isNewGame = !game || state.gameId !== game.gameId
    || state.white !== game.white || state.black !== game.black;
  game = state;
  pieces = readPieces(state.fen);
  problem = null;
  selected = null;
  cancelDrag();
  closePromotion();
  if (isNewGame) {
    paused = false;
    engineConflicts = 0;
    flipped = state.white === "engine" && state.black === "human";
    element("new-white").value = state.white;
    element("new-black").value = state.black;
  }
  render();
  announce();
  scheduleEngine();
}

function engineToMove() {
  return game !== null && !game.outcome && !waiting && !problem && game[game.turn] === "engine";
}

// Asks for the next engine move after a delay, if there is one to ask for.
function scheduleEngine() {
  clearTimeout(engineTimer);
  if (!engineToMove() || paused) return;
  const delay = engineOnly() ? Number(element("speed").value) : REPLY_DELAY;
  engineTimer = setTimeout(playEngineMove, delay + engineConflicts * REPLY_DELAY);
}

function playEngineMove() {
  if (engineToMove()) send("engine", "/api/engine-move", { ply: game.ply });
}

function playHumanMove(move) {
  if (!canMove()) return;
  sentMove = move;
  selected = null;
  send("user", "/api/move", { move, ply: game.ply });
}

function takeBack() {
  if (!game?.canUndo || waiting === "user") return;
  // Without this the engine would replay the move straight away.
  if (engineOnly()) paused = true;
  send("user", "/api/undo", { ply: game.ply });
}

async function startNewGame(event) {
  event.preventDefault();
  if (waiting === "user") return;
  showNewGameError("");
  const settings = { white: element("new-white").value, black: element("new-black").value };
  const fen = element("new-fen").value.trim();
  if (fen) settings.fen = fen;
  const reply = await send("user", "/api/new", settings);
  if (reply.status === 400) showNewGameError(reply.error);
}

function retry() {
  problem = null;
  engineConflicts = 0;
  loadState();
}


// ---- Choosing a move ----

// Plays from -> to, asking for the piece first when a pawn promotes.
function tryMove(from, to) {
  if (game.legalMoves.includes(from + to)) {
    playHumanMove(from + to);
  } else {
    promotionMove = from + to;
    for (const button of element("promotion-choices").children) {
      button.className = `${game.turn}-piece`;
    }
    element("promotion").showModal();
  }
}

function closePromotion() {
  promotionMove = null;
  element("promotion").close();
}

function choosePromotion(event) {
  const button = event.target.closest("[data-piece]");
  if (!button || !promotionMove) return;
  const move = promotionMove + button.dataset.piece;
  closePromotion();
  playHumanMove(move);
}

function clickSquare(event) {
  const square = event.target.closest("[data-square]")?.dataset.square;
  if (!square || ignoreClick) return;
  focused = square;
  if (isTarget(square)) {
    tryMove(selected, square);
  } else {
    selected = isMovable(square) && square !== selected ? square : null;
  }
  render();
}

function pressKey(event) {
  if (event.key === "Escape") {
    selected = null;
    cancelDrag();
    render();
    return;
  }
  const steps = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, 1], ArrowDown: [0, -1] };
  if (!steps[event.key]) return;
  event.preventDefault();
  const direction = flipped ? -1 : 1;
  const file = FILES.indexOf(focused[0]) + direction * steps[event.key][0];
  const rank = Number(focused[1]) + direction * steps[event.key][1];
  if (file < 0 || file > 7 || rank < 1 || rank > 8) return;
  focused = FILES[file] + rank;
  render();
  focusSquare();
}


// ---- Dragging ----

function startDrag(event) {
  const square = event.target.closest("[data-square]")?.dataset.square;
  if (!event.isPrimary || event.button !== 0 || !isMovable(square)) return;
  drag = { from: square, x: event.clientX, y: event.clientY, ghost: null };
}

function moveDrag(event) {
  if (!drag || !event.isPrimary) return;
  if (!drag.ghost) {
    if (Math.hypot(event.clientX - drag.x, event.clientY - drag.y) < DRAG_DISTANCE) return;
    const piece = pieces[drag.from];
    drag.ghost = document.createElement("div");
    drag.ghost.className = `dragged-piece ${piece.color}-piece`;
    drag.ghost.textContent = GLYPHS[piece.type];
    drag.ghost.style.fontSize = `${element("board").clientWidth * 0.12}px`;
    document.body.append(drag.ghost);
    selected = drag.from;
    render();
  }
  drag.ghost.style.left = `${event.clientX}px`;
  drag.ghost.style.top = `${event.clientY}px`;
}

function endDrag(event) {
  if (!drag || !event.isPrimary) return;
  const { from, ghost } = drag;
  cancelDrag();
  if (!ghost) return; // a plain click, handled by clickSquare

  ignoreClick = true;
  setTimeout(() => { ignoreClick = false; }, 0);
  const target = document.elementFromPoint(event.clientX, event.clientY);
  const to = target?.closest("[data-square]")?.dataset.square;
  if (to && isTarget(to)) tryMove(from, to);
  render();
}

function cancelDrag() {
  drag?.ghost?.remove();
  drag = null;
}


// ---- Drawing ----

// Makes the 64 squares once. drawBoard decides which square each one shows.
function buildBoard() {
  for (let row = 0; row < 8; row += 1) {
    const rowElement = document.createElement("div");
    rowElement.className = "row";
    rowElement.setAttribute("role", "row");
    for (let column = 0; column < 8; column += 1) {
      const button = document.createElement("button");
      button.type = "button";
      button.setAttribute("role", "gridcell");
      rowElement.append(button);
    }
    element("board").append(rowElement);
  }
}

function drawBoard() {
  const shown = { ...pieces };
  if (sentMove) {
    shown[sentMove.slice(2, 4)] = shown[sentMove.slice(0, 2)];
    delete shown[sentMove.slice(0, 2)];
  }
  const lastMove = sentMove ?? game?.moves.at(-1) ?? "";
  const lastSquares = [lastMove.slice(0, 2), lastMove.slice(2, 4)];

  [...element("board").children].forEach((rowElement, row) => {
    [...rowElement.children].forEach((button, column) => {
      const file = flipped ? 7 - column : column;
      const rank = flipped ? row + 1 : 8 - row;
      const square = FILES[file] + rank;
      const piece = shown[square];
      const target = isTarget(square);
      const inCheck = !sentMove && game?.check === square;

      const classes = ["square", (file + rank) % 2 === 0 ? "light" : "dark"];
      if (piece) classes.push("occupied", `${piece.color}-piece`);
      if (lastSquares.includes(square)) classes.push("last-move");
      if (square === selected) classes.push("selected");
      if (target) classes.push("target");
      if (inCheck) classes.push("check");
      if (isMovable(square)) classes.push("movable");
      if (drag?.ghost && drag.from === square) classes.push("dragging");

      const label = [square, piece ? `${piece.color} ${PIECE_NAMES[piece.type]}` : "empty"];
      if (inCheck) label.push("in check");
      if (target) label.push("legal move");

      button.className = classes.join(" ");
      button.textContent = piece ? GLYPHS[piece.type] : "";
      button.tabIndex = square === focused ? 0 : -1;
      button.dataset.square = square;
      button.dataset.rank = column === 0 ? rank : "";
      button.dataset.file = row === 7 ? FILES[file] : "";
      button.setAttribute("aria-label", label.join(", "));
      button.setAttribute("aria-selected", String(square === selected));
    });
  });
}

function focusSquare() {
  element("board").querySelector(`[data-square="${focused}"]`).focus();
}

function drawPlayer(id, color) {
  const toMove = game !== null && !game.outcome && game.turn === color;
  element(id).className = `player ${color}${toMove ? " to-move" : ""}`;
  element(id).textContent = game ? `${capitalize(color)}: ${game[color]}` : capitalize(color);
}

function drawMoves() {
  const list = element("moves");
  // Follow the game, unless the user has scrolled up to read earlier moves.
  const atEnd = list.scrollHeight - list.scrollTop - list.clientHeight < 10;
  const rows = game ? moveRows(game) : [];
  list.replaceChildren(...rows.map((row, index) => {
    const item = document.createElement("li");
    const isLastRow = index === rows.length - 1;
    const cells = [
      ["number", `${row.number}.`],
      [isLastRow && !row.black ? "latest" : "", row.white],
      [isLastRow && row.black ? "latest" : "", row.black],
    ];
    for (const [className, text] of cells) {
      const cell = document.createElement("span");
      cell.className = className;
      cell.textContent = text;
      item.append(cell);
    }
    return item;
  }));
  if (atEnd) list.scrollTop = list.scrollHeight;
}

function drawControls() {
  const over = Boolean(game?.outcome);
  element("status").textContent = statusText();
  element("result").hidden = !over;
  element("result").textContent = over ? game.outcome.result.replaceAll("1/2", "½").replace("-", "–") : "";
  element("problem").hidden = !problem;
  element("problem-text").textContent = problem ?? "";
  element("undo").disabled = !game?.canUndo;
  element("engine-controls").hidden = !engineOnly();
  element("pause").disabled = over;
  element("pause").textContent = paused ? "Resume" : "Pause";
  element("step").disabled = over || !paused;
}

function render() {
  drawBoard();
  drawPlayer("player-top", flipped ? "white" : "black");
  drawPlayer("player-bottom", flipped ? "black" : "white");
  drawMoves();
  drawControls();
}

// Tells screen readers about the latest move. A running engine game would never stop talking.
function announce() {
  if (engineOnly() && !paused && !game.outcome) return;
  const san = game.sans.at(-1);
  element("announcement").textContent = san ? `${san}. ${statusText()}` : statusText();
}

function showNewGameError(message) {
  element("new-error").textContent = message;
  element("new-error").hidden = !message;
}


// ---- Buttons and events ----

function togglePause() {
  paused = !paused;
  render();
  scheduleEngine();
}

function flipBoard() {
  flipped = !flipped;
  cancelDrag();
  render();
}

element("board").addEventListener("click", clickSquare);
element("board").addEventListener("keydown", pressKey);
element("board").addEventListener("pointerdown", startDrag);
window.addEventListener("pointermove", moveDrag);
window.addEventListener("pointerup", endDrag);
window.addEventListener("pointercancel", () => { cancelDrag(); render(); });

element("promotion-choices").addEventListener("click", choosePromotion);
element("promotion-cancel").addEventListener("click", closePromotion);
element("promotion").addEventListener("cancel", () => { promotionMove = null; }); // Escape key

element("undo").addEventListener("click", takeBack);
element("flip").addEventListener("click", flipBoard);
element("pause").addEventListener("click", togglePause);
element("step").addEventListener("click", playEngineMove);
element("speed").addEventListener("change", scheduleEngine);
element("new-game").addEventListener("submit", startNewGame);
element("retry").addEventListener("click", retry);

buildBoard();
loadState();
