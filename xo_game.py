"""
XO Neon - Tic-Tac-Toe with 3 modes
  1. Play vs Computer (Easy / Medium / Hard)
  2. Two players on the same device
  3. Online 1v1 with a room code (play from two different phones/laptops)

Run locally :  python xo_game.py          ->  http://localhost:8000
Live server :  gunicorn xo_game:app --workers 1 --threads 8 --bind 0.0.0.0:$PORT

NOTE: online rooms are kept in memory, so use ONE worker (--workers 1).
"""

import os
import random
import secrets
import sys
import threading
import time

from flask import Flask, jsonify, request

app = Flask(__name__)

# ---------------------------------------------------------------------------
# Game logic
# ---------------------------------------------------------------------------
LINES = [
    (0, 1, 2), (3, 4, 5), (6, 7, 8),   # rows
    (0, 3, 6), (1, 4, 7), (2, 5, 8),   # columns
    (0, 4, 8), (2, 4, 6),              # diagonals
]


def find_winner(board):
    """Return (symbol, winning_line) or (None, None)."""
    for a, b, c in LINES:
        if board[a] and board[a] == board[b] == board[c]:
            return board[a], [a, b, c]
    return None, None


def get_result(board):
    winner, line = find_winner(board)
    if winner:
        return {"winner": winner, "line": line, "draw": False}
    if all(board):
        return {"winner": None, "line": None, "draw": True}
    return {"winner": None, "line": None, "draw": False}


def minimax(board, player, ai, human):
    """Perfect-play score: +1 AI wins, -1 human wins, 0 draw."""
    winner, _ = find_winner(board)
    if winner == ai:
        return 1
    if winner == human:
        return -1
    if all(board):
        return 0

    scores = []
    for i in range(9):
        if not board[i]:
            board[i] = player
            nxt = human if player == ai else ai
            scores.append(minimax(board, nxt, ai, human))
            board[i] = ""
    return max(scores) if player == ai else min(scores)


def best_move(board, ai):
    human = "X" if ai == "O" else "O"
    empty = [i for i in range(9) if not board[i]]

    # Opening move: no need to search the whole tree
    if len(empty) >= 8:
        options = [i for i in (4, 0, 2, 6, 8) if i in empty]
        return random.choice(options)

    best_score, best_cells = -2, []
    for i in empty:
        board[i] = ai
        score = minimax(board, human, ai, human)
        board[i] = ""
        if score > best_score:
            best_score, best_cells = score, [i]
        elif score == best_score:
            best_cells.append(i)
    return random.choice(best_cells)


def pick_ai_move(board, ai, level):
    empty = [i for i in range(9) if not board[i]]
    if not empty:
        return None
    if level == "easy":
        return random.choice(empty)
    if level == "medium" and random.random() < 0.5:
        return random.choice(empty)
    return best_move(board, ai)


def valid_board(board):
    return (
        isinstance(board, list)
        and len(board) == 9
        and all(c in ("", "X", "O") for c in board)
    )


# ---------------------------------------------------------------------------
# API: computer opponent
# ---------------------------------------------------------------------------
@app.route("/api/ai-move", methods=["POST"])
def api_ai_move():
    data = request.get_json(silent=True) or {}
    board = data.get("board")
    ai = data.get("ai", "O")
    level = data.get("level", "hard")

    if not valid_board(board) or ai not in ("X", "O"):
        return jsonify({"error": "Invalid board"}), 400

    return jsonify({"move": pick_ai_move(list(board), ai, level)})


# ---------------------------------------------------------------------------
# API: online rooms (in memory)
# ---------------------------------------------------------------------------
rooms = {}
rooms_lock = threading.Lock()
ROOM_TTL = 60 * 60 * 3  # remove rooms idle for 3 hours


def cleanup_rooms():
    now = time.time()
    for code in [c for c, r in rooms.items() if now - r["updated"] > ROOM_TTL]:
        del rooms[code]


def new_code():
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # no confusing 0/O/1/I
    while True:
        code = "".join(secrets.choice(alphabet) for _ in range(4))
        if code not in rooms:
            return code


def room_state(room, pid):
    me = None
    if room["players"]["X"] == pid:
        me = "X"
    elif room["players"]["O"] == pid:
        me = "O"
    res = get_result(room["board"])
    return {
        "board": room["board"],
        "turn": room["turn"],
        "me": me,
        "joined": room["players"]["O"] is not None,
        "winner": res["winner"],
        "line": res["line"],
        "draw": res["draw"],
        "over": bool(res["winner"] or res["draw"]),
        "scores": room["scores"],
    }


@app.route("/api/room/create", methods=["POST"])
def room_create():
    pid = (request.get_json(silent=True) or {}).get("pid")
    if not pid:
        return jsonify({"error": "Missing player id"}), 400
    with rooms_lock:
        cleanup_rooms()
        code = new_code()
        rooms[code] = {
            "board": [""] * 9,
            "turn": "X",
            "players": {"X": pid, "O": None},
            "scores": {"X": 0, "O": 0, "D": 0},
            "updated": time.time(),
        }
    return jsonify({"code": code})


@app.route("/api/room/join", methods=["POST"])
def room_join():
    data = request.get_json(silent=True) or {}
    pid = data.get("pid")
    code = str(data.get("code", "")).strip().upper()
    with rooms_lock:
        room = rooms.get(code)
        if not room:
            return jsonify({"error": "Room not found. Check the code."}), 404
        if pid in room["players"].values():
            pass  # rejoining
        elif room["players"]["O"] is None:
            room["players"]["O"] = pid
        else:
            return jsonify({"error": "This room is already full."}), 409
        room["updated"] = time.time()
    return jsonify({"code": code})


@app.route("/api/room/<code>", methods=["GET"])
def room_get(code):
    pid = request.args.get("pid")
    with rooms_lock:
        room = rooms.get(code.upper())
        if not room:
            return jsonify({"error": "Room closed"}), 404
        return jsonify(room_state(room, pid))


@app.route("/api/room/<code>/move", methods=["POST"])
def room_move(code):
    data = request.get_json(silent=True) or {}
    pid, idx = data.get("pid"), data.get("index")
    with rooms_lock:
        room = rooms.get(code.upper())
        if not room:
            return jsonify({"error": "Room closed"}), 404
        state = room_state(room, pid)
        ok = (
            state["me"] == room["turn"]
            and state["joined"]
            and not state["over"]
            and isinstance(idx, int)
            and 0 <= idx <= 8
            and not room["board"][idx]
        )
        if ok:
            room["board"][idx] = state["me"]
            res = get_result(room["board"])
            if res["winner"]:
                room["scores"][res["winner"]] += 1
            elif res["draw"]:
                room["scores"]["D"] += 1
            else:
                room["turn"] = "O" if room["turn"] == "X" else "X"
            room["updated"] = time.time()
        return jsonify(room_state(room, pid))


@app.route("/api/room/<code>/restart", methods=["POST"])
def room_restart(code):
    pid = (request.get_json(silent=True) or {}).get("pid")
    with rooms_lock:
        room = rooms.get(code.upper())
        if not room:
            return jsonify({"error": "Room closed"}), 404
        if get_result(room["board"])["winner"] or all(room["board"]):
            room["board"] = [""] * 9
            room["turn"] = "X"
            room["updated"] = time.time()
        return jsonify(room_state(room, pid))


# ---------------------------------------------------------------------------
# Web page (HTML + CSS + JavaScript)
# ---------------------------------------------------------------------------
@app.route("/")
def home():
    version = f"{sys.version_info.major}.{sys.version_info.minor}"
    return PAGE.replace("PY_VERSION", version)


@app.route("/health")
def health():
    return "ok"


PAGE = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>XO Neon</title>
<style>
:root {
  --bg: #07070f;
  --panel: #10101f;
  --cell: #14142a;
  --text: #eaf2ff;
  --muted: #7b86a8;
  --x: #00f0ff;
  --o: #ff2bd6;
  --win: #b6ff3b;
}
* { box-sizing: border-box; -webkit-tap-highlight-color: transparent; }
html, body { margin: 0; min-height: 100%; }
body {
  font-family: "Trebuchet MS", "Segoe UI", system-ui, sans-serif;
  color: var(--text);
  background:
    radial-gradient(circle at 15% 10%, rgba(0,240,255,.14), transparent 40%),
    radial-gradient(circle at 85% 90%, rgba(255,43,214,.14), transparent 40%),
    var(--bg);
  display: flex; justify-content: center; align-items: flex-start;
  padding: 24px 16px 40px;
}
.app { width: 100%; max-width: 420px; text-align: center; }
h1 {
  margin: 8px 0 4px; font-size: 56px; letter-spacing: 6px; font-weight: 900;
}
h1 .x { color: var(--x); text-shadow: 0 0 12px var(--x), 0 0 34px var(--x); }
h1 .o { color: var(--o); text-shadow: 0 0 12px var(--o), 0 0 34px var(--o); }
.tag { color: var(--muted); margin: 0 0 26px; font-size: 15px; }
.screen { display: none; }
.screen.active { display: block; }

.mode {
  display: block; width: 100%; text-align: left; cursor: pointer;
  background: var(--panel); color: var(--text);
  border: 1.5px solid #26264a; border-radius: 16px;
  padding: 16px 18px; margin-bottom: 12px; font: inherit;
  transition: border-color .15s, box-shadow .15s, transform .15s;
}
.mode:hover, .mode:focus-visible {
  outline: none; transform: translateY(-2px);
  border-color: var(--x); box-shadow: 0 0 18px rgba(0,240,255,.35);
}
.mode.pink:hover, .mode.pink:focus-visible { border-color: var(--o); box-shadow: 0 0 18px rgba(255,43,214,.35); }
.mode.lime:hover, .mode.lime:focus-visible { border-color: var(--win); box-shadow: 0 0 18px rgba(182,255,59,.3); }
.mode b { display: block; font-size: 18px; margin-bottom: 3px; }
.mode span { color: var(--muted); font-size: 14px; }

.pills { display: flex; gap: 8px; justify-content: center; margin: 6px 0 18px; }
.pill {
  flex: 1; padding: 10px 0; border-radius: 12px; cursor: pointer; font: inherit;
  background: var(--panel); color: var(--muted); border: 1.5px solid #26264a;
}
.pill.on { color: var(--bg); background: var(--x); border-color: var(--x); box-shadow: 0 0 16px rgba(0,240,255,.5); font-weight: 700; }

.scorebar { display: flex; gap: 10px; margin-bottom: 14px; }
.score {
  flex: 1; background: var(--panel); border: 1.5px solid #26264a;
  border-radius: 14px; padding: 8px 4px; transition: .2s;
}
.score small { display: block; color: var(--muted); font-size: 12px; }
.score strong { font-size: 26px; }
.score.px strong { color: var(--x); text-shadow: 0 0 10px var(--x); }
.score.po strong { color: var(--o); text-shadow: 0 0 10px var(--o); }
.score.active.px { border-color: var(--x); box-shadow: 0 0 16px rgba(0,240,255,.4); }
.score.active.po { border-color: var(--o); box-shadow: 0 0 16px rgba(255,43,214,.4); }

#status { font-size: 20px; font-weight: 700; min-height: 30px; margin: 4px 0 14px; }
#roomInfo { color: var(--muted); font-size: 14px; margin-bottom: 8px; min-height: 20px; }
#roomInfo b { color: var(--win); letter-spacing: 4px; font-size: 18px; }

#board {
  display: grid; grid-template-columns: repeat(3, 1fr); gap: 10px;
  margin: 0 auto 20px; max-width: 360px;
}
.cell {
  aspect-ratio: 1; border-radius: 16px; border: 1.5px solid #26264a;
  background: var(--cell); font: inherit; font-size: 56px; font-weight: 900;
  cursor: pointer; color: var(--text); transition: background .15s, transform .1s;
}
.cell:hover:not(:disabled) { background: #1d1d3a; }
.cell:active:not(:disabled) { transform: scale(.96); }
.cell:disabled { cursor: default; }
.cell.X { color: var(--x); text-shadow: 0 0 14px var(--x), 0 0 30px var(--x); }
.cell.O { color: var(--o); text-shadow: 0 0 14px var(--o), 0 0 30px var(--o); }
.cell.pop { animation: pop .25s ease-out; }
.cell.win {
  border-color: var(--win); background: rgba(182,255,59,.1);
  box-shadow: 0 0 22px rgba(182,255,59,.55);
  animation: pulse 1s ease-in-out infinite;
}
@keyframes pop { from { transform: scale(.4); opacity: 0; } to { transform: scale(1); opacity: 1; } }
@keyframes pulse { 50% { box-shadow: 0 0 34px rgba(182,255,59,.9); } }

.row { display: flex; gap: 10px; }
.btn {
  flex: 1; padding: 13px; border-radius: 12px; font: inherit; font-weight: 700;
  cursor: pointer; border: 1.5px solid var(--x); color: var(--x); background: transparent;
  transition: .15s;
}
.btn:hover { background: var(--x); color: var(--bg); box-shadow: 0 0 18px rgba(0,240,255,.6); }
.btn.ghost { border-color: #26264a; color: var(--muted); }
.btn.ghost:hover { background: #1b1b36; color: var(--text); box-shadow: none; }

.field {
  width: 100%; padding: 14px; margin-bottom: 12px; border-radius: 12px;
  background: var(--panel); border: 1.5px solid #26264a; color: var(--text);
  font: inherit; font-size: 22px; text-align: center; letter-spacing: 8px; text-transform: uppercase;
}
.field:focus { outline: none; border-color: var(--x); box-shadow: 0 0 14px rgba(0,240,255,.35); }
.err { color: #ff6b8a; min-height: 22px; margin: 4px 0 10px; font-size: 14px; }
.foot { margin-top: 26px; color: #4a5272; font-size: 12px; }

@media (prefers-reduced-motion: reduce) { * { animation: none !important; transition: none !important; } }
@media (max-width: 380px) { .cell { font-size: 44px; } h1 { font-size: 44px; } }
</style>
</head>
<body>
<div class="app">
  <h1><span class="x">X</span><span class="o">O</span></h1>
  <p class="tag">Pick how you want to play</p>

  <!-- MENU -->
  <section id="menu" class="screen active">
    <button class="mode" onclick="showLevels()"><b>Play the computer</b><span>Solo game. Choose easy, medium or hard.</span></button>
    <button class="mode pink" onclick="startLocal()"><b>Two players, one device</b><span>Take turns on the same screen.</span></button>
    <button class="mode lime" onclick="show('online')"><b>Play online with a friend</b><span>Share a room code and play from two devices.</span></button>
  </section>

  <!-- DIFFICULTY -->
  <section id="levels" class="screen">
    <p class="tag">Choose difficulty</p>
    <div class="pills">
      <button class="pill" data-level="easy" onclick="startAI('easy')">Easy</button>
      <button class="pill" data-level="medium" onclick="startAI('medium')">Medium</button>
      <button class="pill on" data-level="hard" onclick="startAI('hard')">Hard</button>
    </div>
    <button class="btn ghost" style="width:100%" onclick="show('menu')">Back</button>
  </section>

  <!-- ONLINE LOBBY -->
  <section id="online" class="screen">
    <button class="mode" onclick="createRoom()"><b>Create a room</b><span>You get a 4-letter code to send to your friend.</span></button>
    <p class="tag" style="margin:14px 0 10px">or join a friend's room</p>
    <input id="codeInput" class="field" maxlength="4" placeholder="CODE" autocomplete="off">
    <button class="btn" style="width:100%" onclick="joinRoom()">Join room</button>
    <div id="lobbyErr" class="err"></div>
    <button class="btn ghost" style="width:100%" onclick="show('menu')">Back</button>
  </section>

  <!-- GAME -->
  <section id="game" class="screen">
    <div id="roomInfo"></div>
    <div class="scorebar">
      <div class="score px" id="sx"><small id="nx">X</small><strong id="vx">0</strong></div>
      <div class="score" id="sd"><small>Draws</small><strong id="vd">0</strong></div>
      <div class="score po" id="so"><small id="no">O</small><strong id="vo">0</strong></div>
    </div>
    <div id="status"></div>
    <div id="board"></div>
    <div class="row">
      <button class="btn" id="againBtn" onclick="playAgain()">Play again</button>
      <button class="btn ghost" onclick="leave()">Menu</button>
    </div>
  </section>

  <div class="foot">Running on Python PY_VERSION</div>
</div>

<script>
const LINES = [[0,1,2],[3,4,5],[6,7,8],[0,3,6],[1,4,7],[2,5,8],[0,4,8],[2,4,6]];
const PID = sessionStorage.getItem("pid") || (() => {
  const id = Math.random().toString(36).slice(2) + Date.now().toString(36);
  sessionStorage.setItem("pid", id); return id;
})();

let S = freshState();
function freshState() {
  return { mode: null, level: "hard", board: Array(9).fill(""), turn: "X",
           over: false, busy: false, line: [], scores: {X:0,O:0,D:0},
           me: null, code: null, joined: false, timer: null, lastBoard: "" };
}

const $ = id => document.getElementById(id);

function show(id) {
  document.querySelectorAll(".screen").forEach(s => s.classList.remove("active"));
  $(id).classList.add("active");
  $("lobbyErr").textContent = "";
}
function showLevels() { show("levels"); }

/* ---------- starting games ---------- */
function startAI(level) {
  stopPoll();
  S = freshState(); S.mode = "ai"; S.level = level; S.me = "X";
  $("nx").textContent = "You (X)"; $("no").textContent = "Computer (O)";
  $("roomInfo").textContent = "";
  show("game"); render();
}
function startLocal() {
  stopPoll();
  S = freshState(); S.mode = "local";
  $("nx").textContent = "Player X"; $("no").textContent = "Player O";
  $("roomInfo").textContent = "";
  show("game"); render();
}

/* ---------- local rules (computer + two players) ---------- */
function check(board) {
  for (const [a,b,c] of LINES)
    if (board[a] && board[a] === board[b] && board[a] === board[c])
      return { winner: board[a], line: [a,b,c], draw: false };
  return { winner: null, line: [], draw: board.every(Boolean) };
}

function finishLocal(res) {
  S.over = true; S.line = res.line;
  if (res.winner) S.scores[res.winner]++; else S.scores.D++;
}

async function onCell(i) {
  if (S.mode === "online") return onlineMove(i);
  if (S.over || S.busy || S.board[i]) return;
  if (S.mode === "ai" && S.turn !== "X") return;

  place(i);
  if (S.mode === "ai" && !S.over) await computerTurn();
}

function place(i) {
  S.board[i] = S.turn;
  S.popIndex = i;
  const res = check(S.board);
  if (res.winner || res.draw) finishLocal(res);
  else S.turn = S.turn === "X" ? "O" : "X";
  render();
}

async function computerTurn() {
  S.busy = true; render();
  await new Promise(r => setTimeout(r, 450));   // small pause so it feels natural
  try {
    const r = await fetch("/api/ai-move", {
      method: "POST", headers: {"Content-Type": "application/json"},
      body: JSON.stringify({ board: S.board, ai: "O", level: S.level })
    });
    const data = await r.json();
    S.busy = false;
    if (data.move !== null && data.move !== undefined) place(data.move);
  } catch (e) {
    S.busy = false; $("status").textContent = "Could not reach the server.";
  }
}

function playAgain() {
  if (S.mode === "online") return onlineRestart();
  S.board = Array(9).fill(""); S.line = []; S.over = false; S.busy = false; S.popIndex = -1;
  // In computer mode the loser of the last round starts; otherwise X starts
  S.turn = "X"; render();
}

/* ---------- online ---------- */
async function api(url, body) {
  const r = await fetch(url, {
    method: "POST", headers: {"Content-Type": "application/json"},
    body: JSON.stringify(Object.assign({ pid: PID }, body || {}))
  });
  return { ok: r.ok, data: await r.json() };
}

async function createRoom() {
  const { ok, data } = await api("/api/room/create");
  if (!ok) { $("lobbyErr").textContent = data.error || "Could not create room."; return; }
  enterRoom(data.code);
}
async function joinRoom() {
  const code = $("codeInput").value.trim().toUpperCase();
  if (code.length !== 4) { $("lobbyErr").textContent = "Enter the 4-letter code."; return; }
  const { ok, data } = await api("/api/room/join", { code });
  if (!ok) { $("lobbyErr").textContent = data.error || "Could not join."; return; }
  enterRoom(data.code);
}
function enterRoom(code) {
  stopPoll();
  S = freshState(); S.mode = "online"; S.code = code;
  $("nx").textContent = "X"; $("no").textContent = "O";
  show("game"); render();
  poll(); S.timer = setInterval(poll, 1000);
}
function stopPoll() { if (S && S.timer) { clearInterval(S.timer); S.timer = null; } }

function applyRoom(d) {
  const changed = JSON.stringify(d.board) !== S.lastBoard;
  S.lastBoard = JSON.stringify(d.board);
  S.board = d.board; S.turn = d.turn; S.me = d.me; S.joined = d.joined;
  S.over = d.over; S.line = d.line || []; S.scores = d.scores; S.winner = d.winner; S.draw = d.draw;
  $("nx").textContent = d.me === "X" ? "You (X)" : "Friend (X)";
  $("no").textContent = d.me === "O" ? "You (O)" : "Friend (O)";
  render(changed);
}
async function poll() {
  if (S.mode !== "online") return;
  try {
    const r = await fetch(`/api/room/${S.code}?pid=${PID}`);
    if (!r.ok) { stopPoll(); $("status").textContent = "This room was closed."; return; }
    applyRoom(await r.json());
  } catch (e) { /* network hiccup, try again on next tick */ }
}
async function onlineMove(i) {
  if (S.over || !S.joined || S.me !== S.turn || S.board[i]) return;
  const { ok, data } = await api(`/api/room/${S.code}/move`, { index: i });
  if (ok) applyRoom(data);
}
async function onlineRestart() {
  const { ok, data } = await api(`/api/room/${S.code}/restart`);
  if (ok) applyRoom(data);
}

function leave() { stopPoll(); S = freshState(); show("menu"); }

/* ---------- drawing the screen ---------- */
function render() {
  const el = $("board");
  el.innerHTML = "";
  S.board.forEach((v, i) => {
    const b = document.createElement("button");
    b.className = "cell" + (v ? " " + v : "") + (S.line.includes(i) ? " win" : "");
    if (v && i === S.popIndex) b.classList.add("pop");
    b.textContent = v;
    b.setAttribute("aria-label", `Cell ${i + 1}` + (v ? `, ${v}` : ", empty"));
    b.disabled = !!v || S.over || !canClick();
    b.onclick = () => onCell(i);
    el.appendChild(b);
  });

  $("vx").textContent = S.scores.X; $("vo").textContent = S.scores.O; $("vd").textContent = S.scores.D;
  $("sx").classList.toggle("active", !S.over && S.turn === "X");
  $("so").classList.toggle("active", !S.over && S.turn === "O");
  $("status").textContent = statusText();
  $("againBtn").style.visibility = S.over ? "visible" : "hidden";

  if (S.mode === "online")
    $("roomInfo").innerHTML = `Room code: <b>${S.code}</b>`;
}

function canClick() {
  if (S.mode === "ai") return S.turn === "X" && !S.busy;
  if (S.mode === "online") return S.joined && S.me === S.turn;
  return true;
}

function statusText() {
  if (S.mode === "online" && !S.joined) return "Waiting for your friend to join...";
  if (S.over) {
    const w = S.mode === "online" ? S.winner : check(S.board).winner;
    if (!w) return "It's a draw!";
    if (S.mode === "ai") return w === "X" ? "You win! 🎉" : "Computer wins";
    if (S.mode === "online") return w === S.me ? "You win! 🎉" : "Your friend wins";
    return `${w} wins! 🎉`;
  }
  if (S.mode === "ai") return S.busy ? "Computer is thinking..." : "Your turn (X)";
  if (S.mode === "online") return S.turn === S.me ? `Your turn (${S.me})` : "Friend's turn...";
  return `${S.turn}'s turn`;
}

$("codeInput").addEventListener("keydown", e => { if (e.key === "Enter") joinRoom(); });
</script>
</body>
</html>
"""


# ---------------------------------------------------------------------------
# Start the server
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    port = int(os.environ.get("PORT", 8000))
    # debug=False is important on a live server
    app.run(host="0.0.0.0", port=port, debug=False)
