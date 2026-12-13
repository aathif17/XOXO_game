# XO Neon - Tic-Tac-Toe in Python (Flask)

A neon-style XO game with three modes:

1. **Play the computer** - Easy, Medium or Hard (Hard never loses)
2. **Two players, one device** - take turns on the same screen
3. **Online with a friend** - create a room, share the 4-letter code, play from two devices

## Files

| File | Purpose |
|------|---------|
| `xo_game.py` | The whole app: game logic, API and web page |
| `requirements.txt` | Python packages to install |
| `Procfile` | Start command for hosts like Render, Railway or Heroku |

## Requirements

- Python 3.9 or newer
- Packages: Flask, gunicorn (gunicorn is only needed on a live server)

## Run on your computer

```bash
python -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate
pip install -r requirements.txt
python xo_game.py
```

Open http://localhost:8000 in your browser.

To test online mode, open the site in two browser tabs (or two devices on the same Wi-Fi using `http://YOUR-PC-IP:8000`).

## Run on a live server

```bash
pip install -r requirements.txt
gunicorn xo_game:app --workers 1 --threads 8 --bind 0.0.0.0:$PORT
```

- Set the `PORT` environment variable if your host gives you one. If it is not set, use `--bind 0.0.0.0:8000`.
- On Render, Railway or Heroku, the `Procfile` is used automatically.
- Health check URL: `/health`

**Important:** keep `--workers 1`. Online rooms are stored in memory, so several workers would not share rooms. Rooms are lost when the server restarts.

## How to play online

1. Player 1 taps **Play online with a friend**, then **Create a room**.
2. Player 1 sends the 4-letter code to a friend.
3. Player 2 taps **Play online with a friend**, types the code, then taps **Join room**.
4. X (the room creator) goes first. After a round, either player can tap **Play again**.

## API (for learning)

| Route | Method | What it does |
|-------|--------|--------------|
| `/` | GET | The game page |
| `/api/ai-move` | POST | Returns the computer's move for a board and level |
| `/api/room/create` | POST | Creates an online room |
| `/api/room/join` | POST | Joins a room by code |
| `/api/room/<code>` | GET | Current state of a room |
| `/api/room/<code>/move` | POST | Plays a move in a room |
| `/api/room/<code>/restart` | POST | Starts a new round |

## How the Hard computer works

It uses the **minimax algorithm**: it tries every possible future move, assumes you also play your best, and picks the move with the best outcome. In Tic-Tac-Toe the best you can get against it is a draw.
