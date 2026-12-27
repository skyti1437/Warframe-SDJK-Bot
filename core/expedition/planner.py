"""Adaptive relic decisions. One selection per player per round, even in a squad."""

import math
from functools import cache
from typing import NamedTuple

from .catalog import ERA_ORDER, Catalog, Options

# Cost is per person, from intact. Each common/uncommon figure is for one slot.
GRADES = ("完整", "优良", "无瑕", "光辉")
COSTS = (0, 25, 50, 100)
ODDS = (
    (0.76 / 3, 0.22 / 2, 0.02),
    (0.70 / 3, 0.26 / 2, 0.04),
    (0.60 / 3, 0.34 / 2, 0.06),
    (0.50 / 3, 0.40 / 2, 0.10),
)


def probability(p: float, squad: int) -> float:
    return 1 - (1 - p) ** squad


class Score(NamedTuple):
    finish: float
    expected: float
    hit: float = 0.0
    index: int = -1
    grade: int = 0
    order: tuple[int, ...] = ()


def _objective(finish: float, expected: float, prefer_finish: bool) -> tuple:
    pair = (round(finish, 12), round(expected, 12))
    return pair if prefer_finish else pair[::-1]


def _candidates(catalog, item, options, remaining):
    if options.stock is not None:
        return dict(options.stock)
    # All farmable relics in this snapshot have at most one slot per set.
    # A common intact slot beats even a radiant uncommon; with unlimited
    # copies, a worse slot is dominated. Keep all multi-hit relics if added.
    singles = {}
    choices = {}
    for label, slots in item["relics"].items():
        places = catalog.sources.get(label)
        if not places:
            continue
        targets = [(part, rank) for part, rank in slots if part in remaining]
        if len(targets) > 1:
            choices[label] = options.rounds
        elif targets:
            part, rank = targets[0]
            score = (
                rank,
                "储藏库" in places[0][0],
                "捕获" not in places[0][0],
                -max(p[1] for p in places),
                ERA_ORDER.index(label[:2]),
                label,
            )
            if part not in singles or score < singles[part]:
                singles[part] = score
    for score in singles.values():
        choices[score[-1]] = options.rounds
    return choices


def plan(catalog: Catalog, options: Options) -> dict:
    item = catalog.items[options.target]
    remaining = options.remaining(len(item["parts"]))
    candidates = _candidates(catalog, item, options, remaining)
    # Different relics can contain exactly the same relevant slots. Treat
    # them as one stock pool, and only pick a physical copy for display.
    pools = {}
    for label in candidates:
        signature = tuple((p, r) for p, r in item["relics"][label] if p in remaining)
        if signature:
            pools.setdefault(signature, []).append(label)
    slots = tuple(pools)
    counts = tuple(sum(candidates[label] for label in pool) for pool in pools.values())
    masks = [sum(1 << part for part, _ in row) for row in slots]
    prefer_finish = options.goal == "finish"
    team = options.squad
    useful = {part for row in slots for part, _ in row}
    missing = [part for part in remaining if part not in useful]
    result = {
        "target": options.target,
        "remaining": list(remaining),
        "unavailable": missing,
        "status": "ready" if remaining else "complete",
        "finish": 0.0 if remaining else 1.0,
        "expected": 0.0,
        "route": [],
        "comparison": [],
    }
    if not remaining or len(missing) == len(remaining):
        if remaining:
            result["status"] = "no_relic"
        return result

    @cache
    def canonical(need, left, inventory):
        # Merge equivalent states. Copies beyond the horizon and stocks
        # without relevant rewards cannot affect any subsequent decision.
        capped = tuple(
            min(count, left) if need & mask else 0
            for count, mask in zip(inventory, masks, strict=True)
        )
        return min(left, sum(capped)), capped

    def state(need, left, budget, inventory):
        left, capped = canonical(need, left, inventory)
        return need, left, min(budget, 4 * left), capped

    def spend(need, left, budget, inventory, index, grade, claimed=0):
        counts = list(inventory)
        counts[index] -= 1
        return state(need & ~claimed, left - 1, budget - COSTS[grade] // 25, tuple(counts))

    @cache
    def solve(need, left, budget, inventory):
        if not need or not left:
            return Score(float(not need), 0.0)
        best = Score(0.0, 0.0)
        best_key = (-1.0,)
        for index, count in enumerate(inventory):
            if not count:
                continue
            targets = [(p, r) for p, r in slots[index] if need & (1 << p)]
            # Refining an all-common goal spends traces to reduce its odds.
            grades = range(4) if any(r > 0 for _, r in targets) else (0,)
            for grade in grades:
                if COSTS[grade] > budget * 25:
                    break
                miss = solve(*spend(need, left, budget, inventory, index, grade))
                outcomes = []
                for part, rank in targets:
                    future = solve(*spend(need, left, budget, inventory, index, grade, 1 << part))
                    key = _objective(future.finish, 1 + future.expected, prefer_finish)
                    outcomes.append((key, part, rank, future))
                # Several rewards can appear at once. Choose the one with
                # the best remaining plan. P(choose i) = P(no higher priority
                # roll) - P(neither higher priority nor i), not P(i appears).
                outcomes.sort(key=lambda row: row[0], reverse=True)
                finish = expected = total = 0.0
                none = 1.0
                for _, _, rank, future in outcomes:
                    total += ODDS[grade][rank]
                    after = (1 - total) ** team
                    chosen = none - after
                    finish += chosen * future.finish
                    expected += chosen * (1 + future.expected)
                    none = after
                finish += none * miss.finish
                expected += none * miss.expected
                hit = 1 - none
                key = (*_objective(finish, expected, prefer_finish), round(hit, 12), -grade)
                if key > best_key:
                    best_key = key
                    best = Score(finish, expected, hit, index, grade, tuple(x[1] for x in outcomes))
        return best

    current = state(sum(1 << p for p in remaining), options.rounds, options.traces // 25, counts)
    try:
        optimum = solve(*current)
        result.update(finish=optimum.finish, expected=optimum.expected)
        while (decision := solve(*current)).index >= 0:
            i, g = decision.index, decision.grade
            label = next(name for name in pools[slots[i]] if candidates[name])
            candidates[label] -= 1
            ranks = dict(slots[i])
            result["route"].append(
                {
                    "relic": label,
                    "grade": GRADES[g],
                    "cost": COSTS[g],
                    "hit": decision.hit,
                    "order": list(decision.order),
                    "rank": [ranks[p] for p in decision.order],
                }
            )
            if len(result["route"]) == 1:
                for grade, cost in enumerate(COSTS):
                    single = sum(ODDS[grade][ranks[p]] for p in decision.order)
                    hit = probability(single, team)
                    result["comparison"].append(
                        {
                            "grade": GRADES[grade],
                            "cost": cost,
                            "solo": single,
                            "hit": hit,
                            "rounds90": math.ceil(math.log(0.1) / math.log1p(-hit)),
                        }
                    )
            # The displayed path is conditional on missing every earlier
            # target. A successful pick always requires a new calculation.
            current = spend(*current, i, g)
    finally:
        solve.cache_clear()
        canonical.cache_clear()
    return result
