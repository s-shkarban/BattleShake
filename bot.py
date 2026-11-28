"""Pure move selection for the standard Battlesnake rules."""
from collections import deque
from time import perf_counter

from duel import duel_move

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


def cell_danger(snakes, you, width, height, food=frozenset()):
    """Return occupied cells, dangerous head moves, and attack targets."""
    occupied = set()
    for snake in snakes:
        body = snake["body"]
        can_eat = snake["id"] != you["id"] and any(
            target in food for _, target in neighbors(point(snake["head"]), width, height)
        )
        tail_moves = snake["health"] < 100 and not can_eat
        occupied.update(map(point, body[:-1] if tail_moves else body))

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


def escape_depth(body, target, health, food, hazards, enemy_cells, width, height,
                 hazard_damage):
    """Check up to two subsequent moves with our own tail advancing."""
    remaining_food = food - {target}
    next_body = (target,) + (body if target in food else body[:-1])

    def search(current_body, current_health, available_food, depth):
        if depth == 0:
            return 0
        occupied = set(current_body)
        tail = current_body[-1]
        tail_moves = tail not in current_body[:-1]
        best = 0
        for _, cell in neighbors(current_body[0], width, height):
            eating = cell in available_food
            if cell in enemy_cells or (
                cell in occupied and (cell != tail or eating or not tail_moves)
            ):
                continue
            new_health = 100 if eating else current_health - 1
            if cell in hazards:
                new_health -= hazard_damage
            if new_health <= 0:
                continue
            new_body = (cell,) + (current_body if eating else current_body[:-1])
            best = max(best, 1 + search(new_body, new_health, available_food - {cell},
                                        depth - 1))
            if best == depth:
                break
        return best

    return search(next_body, health, remaining_food, 2)


def duel_escape_depth(body, target, health, food, hazards, occupied, enemy,
                      width, height, hazard_damage):
    """Estimate the worst escape depth after a viable opponent reply."""
    enemy_body = tuple(map(point, enemy["body"]))
    our_length = len(body) + (target in food)
    worst = 2
    found_reply = False
    for _, reply in neighbors(enemy_body[0], width, height):
        eating = reply in food
        enemy_health = 100 if eating else enemy["health"] - 1
        if reply in hazards:
            enemy_health -= hazard_damage
        if reply in occupied or enemy_health <= 0:
            continue
        if reply == target:
            if len(enemy_body) + eating >= our_length:
                return 0
            continue
        found_reply = True
        projected = {reply, *(enemy_body if eating else enemy_body[:-1])}
        depth = escape_depth(body, target, health, food - {reply}, hazards,
                             projected, width, height, hazard_damage)
        worst = min(worst, depth)
        if worst == 0:
            break
    if found_reply:
        return worst
    return escape_depth(body, target, health, food, hazards, set(),
                        width, height, hazard_damage)


def legacy_move(game_state):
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
    occupied, threatened, attack = cell_danger(board["snakes"], you, width, height, food)
    body = tuple(map(point, you["body"]))
    enemy_cells = occupied - set(body)
    enemies = [snake for snake in board["snakes"] if snake["id"] != you["id"]]
    candidates = []
    for direction, target in neighbors(head, width, height):
        if target in occupied or (target == body[-1] and target in food):
            continue
        health = 100 if target in food else you["health"] - 1
        if target in hazards:
            health -= hazard_damage
        candidates.append((direction, target, health))

    if not candidates:
        return {"move": next(iter(dict(neighbors(head, width, height))), "up")}

    def safety(candidate):
        _, target, health = candidate
        return health > 0, target not in threatened

    best_priority = max(map(safety, candidates))
    finalists = [candidate for candidate in candidates if safety(candidate) == best_priority]
    best_direction = finalists[0][0]
    best_score = None
    food_blocked = occupied | hazards
    food_is_urgent = you["health"] <= 25
    for direction, target, health in finalists:
        if perf_counter() >= deadline:
            break
        escape = escape_depth(body, target, health, food, hazards, enemy_cells,
                              width, height, hazard_damage)
        if len(enemies) == 1:
            escape = min(escape, duel_escape_depth(
                body, target, health, food, hazards, occupied, enemies[0],
                width, height, hazard_damage,
            ))
        space = flood_fill(target, occupied, width, height, limit=1024)
        distance = bfs_distance(target, food, food_blocked - {target}, width, height)
        can_reach_food = distance is not None and distance <= health
        food_distance = -distance if can_reach_food else float("-inf")
        x, y = target
        interior_axes = int(0 < x < width - 1) + int(0 < y < height - 1)
        score = (escape, can_reach_food if food_is_urgent else False,
                 food_distance if food_is_urgent else 0,
                 space >= len(body) + (target in food), target in attack,
                 space, interior_axes, food_distance, health)
        if best_score is None or score > best_score:
            best_direction, best_score = direction, score
    return {"move": best_direction}


def move(game_state: dict) -> dict[str, str]:
    started = perf_counter()
    ruleset = game_state.get("game", {}).get("ruleset", {}).get("name", "standard")
    if ruleset == "standard" and len(game_state["board"]["snakes"]) == 2:
        return {"move": duel_move(game_state, started)}
    return legacy_move(game_state)
