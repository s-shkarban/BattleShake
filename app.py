import os

from flask import Flask, request

from bot import legacy_move, move

app = Flask(__name__)


@app.get("/")
def info():
    return {"apiversion": "1", "color": "#3659a2", "head": "do-sammy",
            "tail": "do-sammy"}


@app.post("/start")
@app.post("/end")
def lifecycle():
    return {}


@app.post("/move")
def handle_move():
    choose_move = legacy_move if os.environ.get("BATTLESNAKE_LEGACY") == "1" else move
    return choose_move(request.get_json())
