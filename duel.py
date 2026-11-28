"""Standard duel search on flat cell indices and integer bitboards."""
from dataclasses import dataclass
from functools import lru_cache
from time import perf_counter
from typing import Any, NamedTuple, Optional

NAMES = ("up", "down", "left", "right")
WIN, LOSS, DRAW = 100_000, -100_000, -50_000
INF = 200_000


class Snake(NamedTuple):
    body: tuple[int, ...]
    health: int


class Position(NamedTuple):
    ours: Snake
    theirs: Snake
    food: int


def mask(cells: tuple[int, ...]) -> int:
    bits = 0
    for cell in cells:
        if cell >= 0:
            bits |= 1 << cell
    return bits


@dataclass(frozen=True)
class FastBoard:
    width: int
    height: int
    steps: tuple[tuple[int, ...], ...]
    full: int
    left: int
    right: int
    centrality: tuple[int, ...]

    def expand(self, bits: int) -> int:
        return (((bits & ~self.right) << 1) | ((bits & ~self.left) >> 1)
                | (bits << self.width) | (bits >> self.width)) & self.full


@lru_cache(maxsize=16)
def geometry(width: int, height: int) -> FastBoard:
    steps = []
    left = right = 0
    centrality = []
    for cell in range(width * height):
        y, x = divmod(cell, width)
        steps.append((cell + width if y + 1 < height else -1,
                      cell - width if y else -1,
                      cell - 1 if x else -1,
                      cell + 1 if x + 1 < width else -1))
        if x == 0:
            left |= 1 << cell
        if x == width - 1:
            right |= 1 << cell
        centrality.append(-abs(2 * x - width + 1) - abs(2 * y - height + 1))
    return FastBoard(width, height, tuple(steps), (1 << (width * height)) - 1,
                     left, right, tuple(centrality))


def advance(snake: Snake, target: int, food: int, hazards: int, damage: int) -> Snake:
    body = (target,) + snake.body[:-1]
    if target < 0:
        return Snake(body, 0)
    bit = 1 << target
    if food & bit:
        return Snake(body + (body[-1],), 100)
    return Snake(body, snake.health - 1 - (damage if hazards & bit else 0))


def resolve(ours: Snake, theirs: Snake, food: int) -> tuple[Position, Optional[int]]:
    a, b = ours.body[0], theirs.body[0]
    alive_a, alive_b = ours.health > 0, theirs.health > 0
    hits_a = a in ours.body[1:] or (alive_b and a in theirs.body[1:])
    hits_b = b in theirs.body[1:] or (alive_a and b in ours.body[1:])
    clash = alive_a and alive_b and a == b
    alive_a = alive_a and not hits_a and (not clash or len(ours.body) > len(theirs.body))
    alive_b = alive_b and not hits_b and (not clash or len(theirs.body) > len(ours.body))
    outcome = None if alive_a and alive_b else WIN if alive_a else LOSS if alive_b else DRAW
    eaten = (1 << a if a >= 0 else 0) | (1 << b if b >= 0 else 0)
    return Position(ours, theirs, food & ~eaten), outcome


def voronoi(board: FastBoard, position: Position) -> tuple[int, int, int, int]:
    """Expand both fronts by distance, letting wavefronts cross contested cells."""
    a, b = position.ours, position.theirs
    free = board.full & ~(mask(a.body) | mask(b.body))
    front_a, front_b = 1 << a.body[0], 1 << b.body[0]
    seen_a, seen_b = front_a, front_b
    territory = 0
    distance_a = distance_b = 0 if not position.food else board.width * board.height
    depth = 0
    while front_a or front_b:
        territory += ((front_a & ~seen_b).bit_count()
                      - (front_b & ~seen_a).bit_count())
        if front_a & position.food:
            distance_a = min(distance_a, depth)
        if front_b & position.food:
            distance_b = min(distance_b, depth)
        front_a = board.expand(front_a) & free & ~seen_a
        front_b = board.expand(front_b) & free & ~seen_b
        seen_a |= front_a
        seen_b |= front_b
        depth += 1
    return territory, distance_a, distance_b, seen_a.bit_count()


def food_value(distance: int, health: int, shorter: bool) -> int:
    """Keep food valuable at full health, especially when behind in length."""
    urgency = 8 + 8 * shorter + max(0, 85 - health) // 3
    return urgency * max(0, 6 - distance) - (80 if distance > health else 0)


def evaluate(board: FastBoard, position: Position) -> int:
    ours, theirs, food = position
    length = len(ours.body) - len(theirs.body)
    territory, food_a, food_b, room = voronoi(board, position)
    score = 10 * territory + 52 * length + 45 * max(-2, min(2, length))
    score += (ours.health - theirs.health) // 2
    if food:
        score += food_value(food_a, ours.health, length < 0)
        score -= food_value(food_b, theirs.health, length > 0)

    y, x = divmod(ours.body[0], board.width)
    ey, ex = divmod(theirs.body[0], board.width)
    if length < 0 and abs(x - ex) + abs(y - ey) <= 4:
        score -= 30 * ((x in (0, board.width - 1)) + (y in (0, board.height - 1)))
    if room < 2 * len(ours.body):
        ty, tx = divmod(ours.body[-1], board.width)
        score += 4 * max(0, 5 - abs(x - tx) - abs(y - ty))
        score -= 18 * max(0, len(ours.body) - room)
    return max(DRAW + 1, min(-DRAW - 1, score))


class SearchExpired(Exception):
    pass


class SearchEngine:
    def __init__(self, board: FastBoard, hazards: int, damage: int, deadline: float):
        self.board = board
        self.hazards = hazards
        self.damage = damage
        self.deadline = deadline

    def check_time(self) -> None:
        if perf_counter() >= self.deadline:
            raise SearchExpired

    def options(self, snake: Snake, blocked: int, food: int,
                preferred: int = -1) -> list[tuple[int, Snake]]:
        choices = []
        wall_added = False
        for direction, target in enumerate(self.board.steps[snake.body[0]]):
            if target < 0:
                if wall_added:
                    continue
                wall_added = True
                rank = (False, False, False, -INF)
            else:
                bit = 1 << target
                rank = (True, not blocked & bit, bool(food & bit),
                        self.board.centrality[target])
            choices.append(((direction == preferred, *rank), direction, target))
        choices.sort(reverse=True)
        return [(direction, advance(snake, target, food, self.hazards, self.damage))
                for _, direction, target in choices]

    def search(self, position: Position, depth: int, ply: int,
               alpha: int, beta: int, preferred: int = -1) -> tuple[int, int]:
        self.check_time()
        ours, theirs, food = position
        blocked = mask(ours.body[:-1]) | mask(theirs.body[:-1])
        our_moves = self.options(ours, blocked, food, preferred)
        replies = self.options(theirs, blocked, food)
        best, best_move = -INF, our_moves[0][0]
        for direction, candidate in our_moves:
            worst = beta
            for _, reply in replies:
                self.check_time()
                child, terminal = resolve(candidate, reply, food)
                if terminal == WIN:
                    score = WIN - ply
                elif terminal == LOSS:
                    score = LOSS + ply
                elif terminal == DRAW:
                    score = DRAW
                elif depth == 1:
                    score = evaluate(self.board, child)
                else:
                    score, _ = self.search(child, depth - 1, ply + 1, alpha, worst)
                worst = min(worst, score)
                if worst <= alpha:
                    break
            if worst > best:
                best, best_move = worst, direction
            alpha = max(alpha, best)
            if alpha >= beta:
                break
        return best, best_move

    def choose(self, position: Position) -> str:
        blocked = mask(position.ours.body[:-1]) | mask(position.theirs.body[:-1])
        direction = self.options(position.ours, blocked, position.food)[0][0]
        depth = 1
        while True:
            try:
                score, selected = self.search(position, depth, 0, -INF, INF, direction)
                self.check_time()
            except SearchExpired:
                return NAMES[direction]
            direction = selected
            if score >= WIN - depth or score <= LOSS + depth:
                return NAMES[direction]
            depth += 1


def duel_move(state: dict[str, Any], started: float) -> str:
    data = state["board"]
    width, height = data["width"], data["height"]
    game = state.get("game", {})
    you = state["you"]
    enemy = next(snake for snake in data["snakes"] if snake["id"] != you["id"])

    def encode(cell: dict[str, int]) -> int:
        return cell["x"] + cell["y"] * width

    def snake_from_json(snake: dict[str, Any]) -> Snake:
        return Snake(tuple(encode(cell) for cell in snake["body"]), snake["health"])

    try:
        latency = max(0, int(you.get("latency") or 0))
    except (TypeError, ValueError):
        latency = 0
    timeout = game.get("timeout", 500)
    margin = min(max(50, latency + 25), timeout * 0.65)
    budget = max(1, min(350, timeout - margin))
    settings = game.get("ruleset", {}).get("settings", {})
    hazards = mask(tuple(map(encode, data.get("hazards", ()))))
    food = mask(tuple(map(encode, data["food"])))
    engine = SearchEngine(geometry(width, height), hazards,
                          settings.get("hazardDamagePerTurn", 0),
                          started + budget / 1000)
    return engine.choose(Position(snake_from_json(you), snake_from_json(enemy), food))
