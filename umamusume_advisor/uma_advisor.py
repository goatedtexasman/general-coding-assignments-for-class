#!/usr/bin/env python3
"""
Umamusume Training Advisor
==========================

A turn-by-turn helper for Career mode. You type in what the game shows you
(stat gains on each training, failure %, energy, mood, which support cards
are on each training) and it ranks your options: the 5 trainings, Rest,
Recreation, Infirmary and an optional Race.

It also has an "event" mode: type the effects of each event choice and it
tells you which one is worth the most for your build.

This is a heuristic, not a simulator. It encodes the usual community rules
of thumb:
  * Speed first, then the stats your distance needs, up to a target.
  * Raise friendship (bond) early so you get rainbow trainings later.
  * Don't train at high failure rates; rest instead.
  * Keep mood at Good/Great.
  * Stats past your target, and anything past the 1200 cap, are worth less.

Only the Python standard library is used. Run:
    python3 uma_advisor.py           # training turn
    python3 uma_advisor.py event     # pick an event choice
"""

from __future__ import annotations

import json
import os
import re
import sys
from dataclasses import dataclass, field

STATS = ["speed", "stamina", "power", "guts", "wit"]
STAT_CAP = 1200

# Words the parser understands for each stat (lower case).
ALIASES = {
    "speed": "speed", "spd": "speed", "spe": "speed", "sp": "speed",
    "stamina": "stamina", "sta": "stamina", "stam": "stamina",
    "power": "power", "pow": "power", "pwr": "power",
    "guts": "guts", "gut": "guts", "gts": "guts",
    "wit": "wit", "wis": "wit", "wisdom": "wit", "int": "wit", "wiz": "wit",
    "skill": "skill", "skillpts": "skill", "skillpoints": "skill", "pts": "skill",
    "energy": "energy", "en": "energy", "hp": "energy",
    "mood": "mood", "motivation": "mood",
    "bond": "bond", "friendship": "bond",
    "hint": "hint",
}

# Target stats per distance (roughly what a solid URA run aims for).
TARGETS = {
    "sprint": {"speed": 1100, "stamina": 400, "power": 900, "guts": 400, "wit": 650},
    "mile":   {"speed": 1100, "stamina": 500, "power": 850, "guts": 400, "wit": 650},
    "medium": {"speed": 1100, "stamina": 700, "power": 800, "guts": 400, "wit": 600},
    "long":   {"speed": 1000, "stamina": 950, "power": 750, "guts": 450, "wit": 550},
}

# How much one point of each stat is worth before target adjustments.
BASE_WEIGHT = {"speed": 1.0, "stamina": 0.85, "power": 0.9, "guts": 0.45, "wit": 0.75}

MOODS = ["awful", "bad", "normal", "good", "great"]

# Career is 72 turns before the finals: Junior 1-24, Classic 25-48, Senior 49-72.
TOTAL_TURNS = 72


# --------------------------------------------------------------------------- #
# Data
# --------------------------------------------------------------------------- #

@dataclass
class Training:
    name: str
    gains: dict                  # stat -> displayed gain, plus "skill"
    fail: float                  # failure %, 0-100
    cards_building: int = 0      # cards on it whose bond bar is NOT orange yet
    rainbows: int = 0            # cards giving friendship (rainbow) training
    hint: bool = False           # a "!" hint icon on one of the cards


@dataclass
class TurnState:
    turn: int
    distance: str
    energy: int
    mood: str
    stats: dict
    condition: bool = False      # has a bad status (Night Owl, Slacker, etc.)
    race_available: bool = False
    goal_race_now: bool = False
    summer_next: bool = False    # summer camp starts next turn
    trainings: list = field(default_factory=list)


# --------------------------------------------------------------------------- #
# Scoring
# --------------------------------------------------------------------------- #

def phase(turn: int) -> str:
    if turn <= 24:
        return "junior"
    if turn <= 48:
        return "classic"
    return "senior"


def stat_weight(stat: str, current: int, distance: str) -> float:
    """Value of one more point of `stat` given where it is now."""
    if current >= STAT_CAP:
        return 0.0
    target = TARGETS[distance][stat]
    w = BASE_WEIGHT[stat]
    if current >= target:
        return w * 0.25          # past target: still a little useful
    # Further below target -> a bit more urgent.
    shortfall = (target - current) / target
    return w * (0.85 + 0.3 * shortfall)


def stat_value(gains: dict, state: TurnState) -> float:
    total = 0.0
    for stat in STATS:
        g = gains.get(stat, 0)
        if not g:
            continue
        cur = state.stats.get(stat, 0)
        if g > 0:
            room = max(0, STAT_CAP - cur)
            g = min(g, room)
        total += g * stat_weight(stat, cur, state.distance)
    total += gains.get("skill", 0) * 0.4
    return total


def friendship_value(cards_building: int, turn: int) -> float:
    """Bond matters most early; by Senior year it barely matters."""
    p = phase(turn)
    per_card = {"junior": 7.0, "classic": 4.0, "senior": 0.8}[p]
    return cards_building * per_card


def mood_step_value(turn: int, typical_gain: float) -> float:
    """One mood step changes training gains by about 10% for the rest of the run."""
    turns_left = max(1, TOTAL_TURNS - turn)
    return typical_gain * 0.10 * min(turns_left, 10)


def score_training(t: Training, state: TurnState) -> tuple[float, list[str]]:
    notes = []
    gain = stat_value(t.gains, state)
    bond = friendship_value(t.cards_building, state.turn)
    hint = 6.0 if t.hint else 0.0
    rainbow = 4.0 * t.rainbows   # gains already include it; small bonus for bond upkeep
    energy = 0.0
    if t.name == "wit":
        # Wit training gives energy back instead of costing it.
        energy = 4.0 if state.energy < 70 else 1.0

    success_value = gain + bond + hint + rainbow + energy
    p = t.fail / 100.0
    # A failure loses the turn, drops mood and can give a bad status.
    fail_cost = 15.0 + mood_step_value(state.turn, 25.0) * 0.5
    score = (1 - p) * success_value - p * fail_cost

    if t.rainbows:
        notes.append(f"{t.rainbows} rainbow")
    if t.cards_building:
        notes.append(f"{t.cards_building} card(s) to bond")
    if t.hint:
        notes.append("hint")
    if t.fail >= 20:
        notes.append(f"RISKY {t.fail:.0f}% fail")
        score -= 10
    elif t.fail >= 10:
        notes.append(f"{t.fail:.0f}% fail")
    return score, notes


def score_rest(state: TurnState, best_train: float) -> tuple[float, list[str]]:
    deficit = max(0, 60 - state.energy)
    score = deficit * 0.9
    notes = [f"energy {state.energy}"]
    if state.summer_next and state.energy < 70:
        score += 12
        notes.append("summer camp next: go in full")
    if state.energy < 30:
        score += 15
    return score, notes


def score_recreation(state: TurnState, best_train: float) -> tuple[float, list[str]]:
    idx = MOODS.index(state.mood)
    if idx >= 4:
        return -99, ["mood already Great"]
    steps_below_good = max(0, 3 - idx)
    typical = max(best_train, 20)
    score = mood_step_value(state.turn, typical) * (0.4 + 0.4 * steps_below_good)
    score += max(0, 50 - state.energy) * 0.2   # small energy refund too
    return score, [f"mood {state.mood}"]


def score_race(state: TurnState) -> tuple[float, list[str]]:
    if not state.race_available:
        return -99, []
    # Stats + skill points + fans, minus the energy hit.
    score = 22.0
    if state.energy < 40:
        score -= 10
    if phase(state.turn) == "junior":
        score -= 5   # Junior races give little; build bond instead
    return score, ["stats + skill pts + fans"]


def recommend(state: TurnState) -> list[tuple[str, float, list[str]]]:
    results = []
    if state.goal_race_now:
        return [("RACE (goal race)", 999, ["required objective: race now"])]
    if state.condition:
        results.append(("Infirmary", 60.0, ["clear the bad status first"]))

    for t in state.trainings:
        s, n = score_training(t, state)
        results.append((f"Train {t.name.capitalize()}", s, n))
    best_train = max((r[1] for r in results if r[0].startswith("Train")), default=0)

    for name, fn in (("Rest", score_rest), ("Recreation", score_recreation)):
        s, n = fn(state, best_train)
        results.append((name, s, n))
    s, n = score_race(state)
    if s > -99:
        results.append(("Race (optional)", s, n))

    results.sort(key=lambda r: r[1], reverse=True)
    return results


def tips(state: TurnState) -> list[str]:
    out = []
    p = phase(state.turn)
    if p == "junior":
        out.append("Junior year: favor trainings with lots of cards to build bond.")
    elif p == "classic":
        out.append("Classic year: start taking rainbow trainings for your main stats.")
    else:
        out.append("Senior year: chase raw stat gains; bond hardly matters now.")
    lacking = [s for s in STATS
               if state.stats.get(s, 0) < TARGETS[state.distance][s] * 0.6]
    if lacking and state.turn > 36:
        out.append("Behind on: " + ", ".join(lacking) + ".")
    if state.energy < 50:
        out.append("Energy below 50: failure rates climb fast. Wit training refunds energy.")
    if MOODS.index(state.mood) < 3:
        out.append("Mood below Good: every training gives less. Fix it soon.")
    return out


# --------------------------------------------------------------------------- #
# Event choices
# --------------------------------------------------------------------------- #

def score_event_option(effects: dict, state: TurnState) -> float:
    score = stat_value(effects, state)
    e = effects.get("energy", 0)
    # Energy is worth more the emptier you are.
    score += e * (0.9 if state.energy < 50 else 0.4 if state.energy < 80 else 0.1)
    score += effects.get("mood", 0) * mood_step_value(state.turn, 25)
    score += effects.get("bond", 0) * 0.5 * (1 if phase(state.turn) != "senior" else 0.2)
    score += effects.get("hint", 0) * 6
    return score


# --------------------------------------------------------------------------- #
# Input helpers
# --------------------------------------------------------------------------- #

TOKEN = re.compile(r"([a-z]+)\s*[=:+]?\s*(-?\d+)")


def parse_effects(text: str) -> dict:
    """'spd 12 pow+5 skill 4 energy -10' -> {'speed':12,'power':5,...}"""
    out: dict = {}
    for word, num in TOKEN.findall(text.lower()):
        key = ALIASES.get(word)
        if key is None:
            print(f"  (ignoring unknown word '{word}')")
            continue
        out[key] = out.get(key, 0) + int(num)
    return out


def ask(prompt: str, default=None, cast=str, choices=None):
    while True:
        suffix = f" [{default}]" if default is not None else ""
        raw = input(f"{prompt}{suffix}: ").strip()
        if not raw and default is not None:
            raw = str(default)
        try:
            val = cast(raw)
        except ValueError:
            print("  Please enter a valid value.")
            continue
        if choices and val not in choices:
            print(f"  Choose one of: {', '.join(choices)}")
            continue
        return val


def yes(prompt: str, default=False) -> bool:
    d = "y" if default else "n"
    return ask(prompt + " (y/n)", d).lower().startswith("y")


SAVE_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".uma_last.json")


def load_last() -> dict:
    try:
        with open(SAVE_FILE) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def save_last(data: dict) -> None:
    try:
        with open(SAVE_FILE, "w") as f:
            json.dump(data, f)
    except OSError:
        pass


def read_base_state(last: dict) -> TurnState:
    print("\n--- Your horse girl ---")
    distance = ask("Distance (sprint/mile/medium/long)",
                   last.get("distance", "medium"), str.lower, list(TARGETS))
    turn = ask("Turn number (1-72; Junior 1-24, Classic 25-48, Senior 49-72)",
               last.get("turn", 1), int)
    stats_line = ask("Current stats as 'spd sta pow guts wit' (e.g. 450 300 350 200 280)",
                     last.get("stats_line", "100 100 100 100 100"))
    nums = [int(x) for x in re.findall(r"\d+", stats_line)][:5]
    nums += [100] * (5 - len(nums))
    stats = dict(zip(STATS, nums))
    energy = ask("Energy (0-100)", 100, int)
    mood = ask("Mood (awful/bad/normal/good/great)", "normal", str.lower, MOODS)
    last.update(distance=distance, turn=turn, stats_line=stats_line)
    return TurnState(turn=turn, distance=distance, energy=energy, mood=mood, stats=stats)


def read_turn() -> TurnState:
    last = load_last()
    state = read_base_state(last)
    state.goal_race_now = yes("Is this turn a required goal race?")
    if state.goal_race_now:
        save_last(last)
        return state
    state.condition = yes("Do you have a bad status condition (Night Owl, Slacker, Migraine...)?")
    state.race_available = yes("Is there an optional race you could enter?")
    state.summer_next = yes("Does summer camp start next turn?")

    print("\n--- Trainings ---")
    print("For each training type the gains shown on screen, e.g. 'spd 14 pow 6 skill 3'.")
    print("Press Enter on the gains line to skip a training.\n")
    for name in STATS:
        line = input(f"{name.capitalize()} training gains: ").strip()
        if not line:
            continue
        gains = parse_effects(line)
        fail = ask("  Failure %", 0, float)
        building = ask("  Cards on it whose bond bar is NOT orange yet", 0, int)
        rainbows = ask("  Rainbow (friendship) cards on it", 0, int)
        hint = yes("  Any '!' hint icon?")
        state.trainings.append(Training(name, gains, fail, building, rainbows, hint))
    save_last(last)
    return state


def print_results(state: TurnState) -> None:
    results = recommend(state)
    print("\n=================== RECOMMENDATION ===================")
    best = results[0]
    print(f">>> {best[0]}   (score {best[1]:.1f})")
    if best[2]:
        print("    " + "; ".join(best[2]))
    print("\nAll options:")
    for name, score, notes in results:
        extra = f"  - {', '.join(notes)}" if notes else ""
        print(f"  {score:7.1f}  {name}{extra}")
    t = tips(state)
    if t:
        print("\nTips:")
        for line in t:
            print("  * " + line)
    print("======================================================\n")


def event_mode() -> None:
    last = load_last()
    state = read_base_state(last)
    save_last(last)
    print("\nType each choice's effects, e.g. 'spd 10 energy -10 skill 15 hint 1 mood 1'.")
    print("Words: speed stamina power guts wit skill energy mood bond hint. Blank line = done.")
    options = []
    i = 1
    while True:
        line = input(f"Choice {i}: ").strip()
        if not line:
            break
        options.append((i, line, score_event_option(parse_effects(line), state)))
        i += 1
    if not options:
        return
    options.sort(key=lambda o: o[2], reverse=True)
    print(f"\n>>> Pick choice {options[0][0]}  ({options[0][1]})")
    for n, line, s in options:
        print(f"  {s:7.1f}  choice {n}: {line}")
    print()


def main(argv: list[str]) -> None:
    print("Umamusume Training Advisor  (Ctrl+C to quit)")
    try:
        if len(argv) > 1 and argv[1].lower().startswith("ev"):
            event_mode()
            return
        while True:
            print_results(read_turn())
            if not yes("Next turn?", True):
                break
    except (KeyboardInterrupt, EOFError):
        print("\nBye!")


if __name__ == "__main__":
    main(sys.argv)
