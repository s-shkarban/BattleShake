from flask import Flask, request

from bot import move

app = Flask(__name__)


@app.get("/")
def info():
    return {"apiversion": "1", "color": "#3659a2", "head": "default",
            "tail": "default"}


@app.post("/start")
@app.post("/end")
def lifecycle():
    return {}


@app.post("/move")
def handle_move():
    return move(request.get_json())
