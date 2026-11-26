"""Pure move selection for the standard Battlesnake rules."""
from collections import deque
from time import perf_counter

DIRECTIONS = {"up": (0, 1), "down": (0, -1),
              "left": (-1, 0), "right": (1, 0)}


def point(cell):
    return cell["x"], cell["y"]


def neighbors(cell, width, height):
    x, y = cell
    for direction, (dx, dy) in DIRECTIONS.items():
        target = x + dx, y + dy
        if 0 <= target[0] < width and 0 <= target[1] < height:
            yield direction, target


def cell_danger(snakes, you, width, height):
    """Return occupied cells, dangerous head moves, and attack targets."""
    occupied = set()
    for snake in snakes:
        body = snake["body"]
        occupied.update(map(point, body[:-1] if snake["health"] < 100 else body))

    threatened = set()
    attack = set()
    for snake in snakes:
        if snake["id"] == you["id"]:
            continue
        targets = threatened if len(snake["body"]) >= len(you["body"]) else attack
        targets.update(
            target for _, target in neighbors(point(snake["head"]), width, height)
            if target not in occupied
        )
    return occupied, threatened, attack - threatened


def flood_fill(start, blocked, width, height, limit=256):
    """Count reachable cells up to limit, including the starting cell."""
    if start in blocked or limit <= 0:
        return 0
    seen = {start}
    queue = deque([start])
    while queue and len(seen) < limit:
        for _, target in neighbors(queue.popleft(), width, height):
            if target not in blocked and target not in seen:
                seen.add(target)
                queue.append(target)
                if len(seen) == limit:
                    break
    return len(seen)


def bfs_distance(start, goals, blocked, width, height, limit=256):
    """Return the shortest discovered distance to any goal, or None."""
    if start in blocked or not goals:
        return None
    seen = {start}
    queue = deque([(start, 0)])
    for _ in range(limit):
        if not queue:
            break
        cell, distance = queue.popleft()
        if cell in goals:
            return distance
        for _, target in neighbors(cell, width, height):
            if target not in seen and target not in blocked:
                seen.add(target)
                queue.append((target, distance + 1))
    return None


def move(game_state):
    deadline = perf_counter() + 0.04
    board = game_state["board"]
    you = game_state["you"]
    width, height = board["width"], board["height"]
    head = point(you["head"])
    food = set(map(point, board["food"]))
    hazards = set(map(point, board.get("hazards", [])))
    hazard_damage = game_state.get("game", {}).get("ruleset", {}).get(
        "settings", {}
    ).get("hazardDamagePerTurn", 14)
    occupied, threatened, attack = cell_danger(board["snakes"], you, width, height)
    candidates = []
    for direction, target in neighbors(head, width, height):
        if target in occupied:
            continue
        health = 100 if target in food else you["health"] - 1
        if target in hazards:
            health -= hazard_damage
        candidates.append((direction, target, health))

    if not candidates:
        return {"move": next(iter(dict(neighbors(head, width, height))), "up")}

    def safety(candidate):
        _, target, health = candidate
        return health > 0, target not in threatened, target in attack

    best_priority = max(map(safety, candidates))
    finalists = [candidate for candidate in candidates if safety(candidate) == best_priority]
    best_direction = finalists[0][0]
    best_score = None
    for direction, target, health in finalists:
        if perf_counter() >= deadline:
            break
        space = flood_fill(target, occupied, width, height, limit=width * height)
        distance = bfs_distance(target, food, occupied | (hazards - {target}),
                                width, height)
        score = (space, distance is not None and distance <= health,
                 -distance if distance is not None else 0, health)
        if best_score is None or score > best_score:
            best_direction, best_score = direction, score
    return {"move": best_direction}
