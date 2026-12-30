#!/usr/bin/env python3
"""House plan (JSON) -> checked layout: walls, openings, furniture, walking blockers, tour and a 2D drawing.

    python3 layout.py plan.json out_dir          writes out_dir/layout.json and out_dir/drawing.svg

Plain Python, no packages. Exit code 1 means the plan cannot be built; read the ERROR lines.
Plan coordinates are metres: x runs left to right, y runs back to front, the street is at large y.
"""
import json
import math
import os
import sys
from collections import deque

WALL_IN, WALL_OUT = 0.12, 0.20
RADIUS = 0.18  # half the width of the walker; must match viewer/main.js
CELL = 0.05
SIDES = ("back", "front", "left", "right")
OUTDOOR = {"terrace", "verandah"}
TYPES = {"living", "dining", "kitchen", "bedroom", "bathroom", "lobby", "stairs", "store"} | OUTDOOR
STAIR_STEPS = 9  # treads in each of the two flights
TREAD_MIN, TREAD_MAX = 0.24, 0.30


class Plan:
    def __init__(self, data):
        self.data = data
        self.errors, self.warnings = [], []
        self.H = data.get("wall_height", 3.0)
        self.slab = 0.2
        self.rooms = []
        for level, floor in enumerate(data["floors"]):
            for r in floor["rooms"]:
                if r["type"] not in TYPES:
                    self.errors.append(f"room {r['id']}: unknown type {r['type']!r}; use one of {sorted(TYPES)}")
                self.rooms.append(dict(r, level=level, name=r.get("name", r["id"].capitalize()),
                                       x0=r["x"], y0=r["y"], x1=r["x"] + r["w"], y1=r["y"] + r["d"]))
        self.levels = len(data["floors"])
        self.open = {(lv, frozenset(p)) for lv, f in enumerate(data["floors"]) for p in f.get("open", [])}

    def level_rooms(self, level):
        return [r for r in self.rooms if r["level"] == level]

    def room(self, level, rid):
        for r in self.level_rooms(level):
            if r["id"] == rid:
                return r
        self.errors.append(f"floor {level}: no room with id {rid!r}")
        return None


def side_line(r, side):
    """the wall line of one side of a room: axis the line runs along, its position, start and end"""
    if side == "back":
        return "x", r["y0"], r["x0"], r["x1"]
    if side == "front":
        return "x", r["y1"], r["x0"], r["x1"]
    if side == "left":
        return "y", r["x0"], r["y0"], r["y1"]
    return "y", r["x1"], r["y0"], r["y1"]


def on_line(axis, pos, a, b, half):
    """a strip of half-width `half` around a wall line, as [x0, y0, x1, y1]"""
    return [a, pos - half, b, pos + half] if axis == "x" else [pos - half, a, pos + half, b]


def check_rooms(p):
    for i, a in enumerate(p.rooms):
        if a["w"] < 0.9 or a["d"] < 0.9:
            p.errors.append(f"room {a['id']}: smaller than 0.9 m")
        for b in p.rooms[i + 1:]:
            if a["level"] == b["level"] and min(a["x1"], b["x1"]) - max(a["x0"], b["x0"]) > 0.01 \
                    and min(a["y1"], b["y1"]) - max(a["y0"], b["y0"]) > 0.01:
                p.errors.append(f"rooms {a['id']} and {b['id']} overlap")
    plot = p.data["plot"]
    for r in p.rooms:
        if r["x0"] < 0 or r["y0"] < 0 or r["x1"] > plot["width"] + 0.001 or r["y1"] > plot["depth"] + 0.001:
            p.errors.append(f"room {r['id']} goes outside the plot ({plot['width']} x {plot['depth']} m)")


def openings(p):
    """doors and windows as {level, kind, axis, pos, a, b, sill, head, rooms}"""
    out = []
    for level, floor in enumerate(p.data["floors"]):
        for door in floor.get("doors", []):
            names = door["between"]
            first = p.room(level, names[0])
            if not first:
                continue
            bath = any(n != "outside" and (p.room(level, n) or {}).get("type") == "bathroom" for n in names)
            width = door.get("width", 0.75 if bath else 0.9)
            if names[1] == "outside":
                if "side" not in door:
                    p.errors.append(f"door of {names[0]} to outside needs a \"side\"")
                    continue
                axis, pos, lo, hi = side_line(first, door["side"])
            else:
                other = p.room(level, names[1])
                if not other:
                    continue
                for side in SIDES:
                    axis, pos, lo, hi = side_line(first, side)
                    hit = [side_line(other, s) for s in SIDES]
                    match = [(max(lo, c), min(hi, d)) for ax, q, c, d in hit
                             if ax == axis and abs(q - pos) < 0.01 and min(hi, d) - max(lo, c) >= width + 0.099]
                    if match:
                        lo, hi = match[0]
                        break
                else:
                    p.errors.append(f"door {names[0]}-{names[1]}: the rooms do not share a wall at least {width + 0.1:.2f} m long")
                    continue
            room_for = hi - lo - width
            if room_for < 0.099:
                p.errors.append(f"door {names}: wall of {hi - lo:.2f} m is too short for a {width} m door")
                continue
            a = lo + min(room_for, max(0.0, room_for * door["at"])) if "at" in door else lo + min(0.14, room_for / 2)
            out.append({"level": level, "kind": "door", "axis": axis, "pos": pos, "a": a, "b": a + width, "sill": 0.0,
                        "head": door.get("head", 2.1), "rooms": names, "main": names[1] == "outside"})
        for win in floor.get("windows", []):
            r = p.room(level, win["room"])
            if not r:
                continue
            axis, pos, lo, hi = side_line(r, win["side"])
            width = min(win.get("width", 1.5), hi - lo - 0.3)
            if width < 0.4:
                p.warnings.append(f"window of {win['room']}: wall too short, skipped")
                continue
            a = lo + 0.15 + (hi - lo - 0.3 - width) * win.get("at", 0.5)
            out.append({"level": level, "kind": "window", "axis": axis, "pos": pos, "a": a, "b": a + width,
                        "sill": win.get("sill", 0.9), "head": win.get("head", 2.1), "rooms": [win["room"], "outside"], "main": False})
    for i, o in enumerate(out):
        for q in out[i + 1:]:
            if o["level"] == q["level"] and o["axis"] == q["axis"] and abs(o["pos"] - q["pos"]) < 0.01 \
                    and min(o["b"], q["b"]) - max(o["a"], q["a"]) > 0.001:
                p.errors.append(f"{o['kind']} {o['rooms']} and {q['kind']} {q['rooms']} overlap on the same wall")
    return out


def walls(p):
    """wall pieces from the room edges: {level, axis, pos, a, b, t, kind: full|parapet, rooms}"""
    out = []
    for level in range(p.levels):
        lines = {}
        for r in p.level_rooms(level):
            for side in SIDES:
                axis, pos, a, b = side_line(r, side)
                lines.setdefault((axis, round(pos, 2)), []).append((a, b, r))
        for (axis, pos), spans in lines.items():
            cuts = sorted({round(v, 3) for a, b, _ in spans for v in (a, b)})
            for a, b in zip(cuts, cuts[1:]):
                here = [r for s, e, r in spans if s <= a + 0.001 and e >= b - 0.001]
                if not here:
                    continue
                if len(here) == 2 and (level, frozenset(r["id"] for r in here)) in p.open:
                    continue
                outdoor = [r for r in here if r["type"] in OUTDOOR]
                if len(outdoor) == len(here):  # nothing indoors on either side
                    if len(here) == 2 or here[0]["type"] == "verandah":
                        continue
                    kind, t = "parapet", WALL_IN
                else:
                    kind, t = "full", WALL_OUT if len(here) == 1 or outdoor else WALL_IN
                out.append({"level": level, "axis": axis, "pos": pos, "a": a, "b": b, "t": t, "kind": kind,
                            "rooms": [r["id"] for r in here]})
    return out


def clear_rect(r, wall_list):
    """the inside of a room, wall faces to wall faces"""
    edge = {}
    for side in SIDES:
        axis, pos, a, b = side_line(r, side)
        edge[side] = max([w["t"] / 2 for w in wall_list if w["level"] == r["level"] and w["axis"] == axis
                          and abs(w["pos"] - pos) < 0.02 and min(b, w["b"]) - max(a, w["a"]) > 0.05] or [0.0])
    return [r["x0"] + edge["left"], r["y0"] + edge["back"], r["x1"] - edge["right"], r["y1"] - edge["front"]]


# ---------------------------------------------------------------- furniture placement
# A wall side gives a local frame: u runs along the wall, v comes out from it into the room.
def frame(clear, side):
    x0, y0, x1, y1 = clear
    origin, U, V = {"back": ((x0, y0), (1, 0), (0, 1)), "front": ((x1, y1), (-1, 0), (0, -1)),
                    "left": ((x0, y1), (0, -1), (1, 0)), "right": ((x1, y0), (0, 1), (-1, 0))}[side]
    length = x1 - x0 if side in ("back", "front") else y1 - y0
    depth = y1 - y0 if side in ("back", "front") else x1 - x0
    return origin, U, V, length, depth


def to_plan(clear, side, u0, v0, u1, v1):
    (ox, oy), U, V, _, _ = frame(clear, side)
    pts = [(ox + U[0] * u + V[0] * v, oy + U[1] * u + V[1] * v) for u, v in ((u0, v0), (u1, v1))]
    return [min(pts[0][0], pts[1][0]), min(pts[0][1], pts[1][1]), max(pts[0][0], pts[1][0]), max(pts[0][1], pts[1][1])]


def overlap(a, b, gap=0.0):
    return a[0] < b[2] + gap - 0.005 and a[2] > b[0] - gap + 0.005 and a[1] < b[3] + gap - 0.005 and a[3] > b[1] - gap + 0.005


class Room:
    def __init__(self, p, r, wall_list, ops):
        self.p, self.r = p, r
        self.clear = clear_rect(r, wall_list)
        self.items = []
        self.doors, self.windows, self.open_sides, self.keep = [], [], set(), []
        x0, y0, x1, y1 = self.clear
        for o in ops:
            if o["level"] != r["level"] or r["id"] not in o["rooms"]:
                continue
            for side in SIDES:
                axis, pos, a, b = side_line(r, side)
                if axis == o["axis"] and abs(pos - o["pos"]) < 0.02 and o["a"] >= a - 0.01 and o["b"] <= b + 0.01:
                    if o["kind"] == "window":
                        self.windows.append((side, o["a"], o["b"]))
                    else:
                        swing = o["b"] - o["a"]
                        strip = on_line(axis, o["pos"], o["a"], o["b"], swing)
                        self.keep.append([max(strip[0], x0), max(strip[1], y0), min(strip[2], x1), min(strip[3], y1)])
                        self.doors.append((side, o["a"], o["b"]))
        for side in SIDES:
            axis, pos, a, b = side_line(r, side)
            gaps = [(a, b)]
            for w in wall_list:
                if w["level"] == r["level"] and w["axis"] == axis and abs(w["pos"] - pos) < 0.02:
                    gaps = [g for s, e in gaps for g in ((s, min(e, w["a"])), (max(s, w["b"]), e)) if g[1] - g[0] > 0.01]
            for s, e in gaps:
                if e - s > 0.6:  # no wall here: leave a way through
                    self.open_sides.add(side)
                    strip = on_line(axis, pos, s, e, 0.45)
                    self.keep.append([max(strip[0], x0), max(strip[1], y0), min(strip[2], x1), min(strip[3], y1)])

    def free(self, rect, height, side=None, ignore_keep=False):
        x0, y0, x1, y1 = self.clear
        if rect[0] < x0 - 0.005 or rect[1] < y0 - 0.005 or rect[2] > x1 + 0.005 or rect[3] > y1 + 0.005:
            return False
        if not ignore_keep and any(overlap(rect, k) for k in self.keep):
            return False
        if any(overlap(rect, i["rect"]) for i in self.items if i["solid"]):
            return False
        for wside, a, b in self.windows:  # nothing tall in front of glass
            axis, pos, _, _ = side_line(self.r, wside)
            if height > 1.0 and overlap(rect, on_line(axis, pos, a, b, 0.55)):
                return False
        return True

    def walkable(self, extra):
        """doors and open sides stay connected to each other with `extra` in place"""
        x0, y0, x1, y1 = self.clear
        solids = [i["rect"] for i in self.items if i["solid"]] + [extra]
        nx, ny = max(1, int((x1 - x0) / 0.08)), max(1, int((y1 - y0) / 0.08))

        def open_cell(i, j):
            px, py = x0 + (i + 0.5) * (x1 - x0) / nx, y0 + (j + 0.5) * (y1 - y0) / ny
            return not any(a - 0.16 < px < c + 0.16 and b - 0.16 < py < d + 0.16 for a, b, c, d in solids)

        goals = []
        for k in self.keep:
            cells = {(i, j) for i in range(nx) for j in range(ny)
                     if k[0] - 0.05 <= x0 + (i + 0.5) * (x1 - x0) / nx <= k[2] + 0.05
                     and k[1] - 0.05 <= y0 + (j + 0.5) * (y1 - y0) / ny <= k[3] + 0.05 and open_cell(i, j)}
            if not cells:
                return False
            goals.append(cells)
        if not goals:
            return True
        seen, todo = set(goals[0]), deque(goals[0])
        while todo:
            i, j = todo.popleft()
            for n in ((i + 1, j), (i - 1, j), (i, j + 1), (i, j - 1)):
                if 0 <= n[0] < nx and 0 <= n[1] < ny and n not in seen and open_cell(*n):
                    seen.add(n)
                    todo.append(n)
        return all(seen & g for g in goals)

    def add(self, kind, side, u0, v0, w, d, height, solid=True, check=True, **opts):
        rect = to_plan(self.clear, side, u0, v0, u0 + w, v0 + d)
        if check and solid and not (self.free(rect, height, side) and self.walkable(rect)):
            return None
        item = dict(opts, type=kind, side=side, u0=round(u0, 3), v0=round(v0, 3), w=round(w, 3), d=round(d, 3),
                    height=height, solid=solid, rect=[round(v, 3) for v in rect], room=self.r["id"], level=self.r["level"])
        self.items.append(item)
        return item

    def against_wall(self, kind, sizes, height, sides=None, align=("mid", "start", "end"), front=0.0, **opts):
        """try each size (width, depth) on each wall until one fits; `front` is free space wanted in front"""
        sides = sides or self.ranked()
        for w, d in sizes:
            for side in sides:
                if side in self.open_sides:
                    continue
                _, _, _, length, depth = frame(self.clear, side)
                if w > length + 0.001 or d + front > depth + 0.001:
                    continue
                places = {"mid": (length - w) / 2, "start": 0.0, "end": length - w}
                tries = [places[a] for a in align] + [i * 0.15 for i in range(int((length - w) / 0.15) + 1)]
                for u in tries:
                    if front and not self.free(to_plan(self.clear, side, u, d, u + w, d + front), 0.0, ignore_keep=True):
                        continue
                    item = self.add(kind, side, u, 0.0, w, d, height, **opts)
                    if item:
                        return item
        return None

    def ranked(self):
        """walls with the fewest doors and windows first, longer first among equals"""
        def score(side):
            return (sum(s == side for s, _, _ in self.doors), sum(s == side for s, _, _ in self.windows),
                    -frame(self.clear, side)[3])
        return sorted(SIDES, key=score)

    def need(self, item, what):
        if not item:
            x0, y0, x1, y1 = self.clear
            self.p.errors.append(f"room {self.r['id']}: no place for the {what} in {x1 - x0:.2f} x {y1 - y0:.2f} m; "
                                 "make the room bigger or move a door")
        return item

    def want(self, item, what):
        if not item:
            self.p.warnings.append(f"room {self.r['id']}: left out the {what}, not enough space")
        return item


def bedroom(rm):
    head_sides = sorted(rm.ranked(), key=lambda s: any(w[0] == s for w in rm.windows) + 2 * any(x[0] == s for x in rm.doors))
    # size includes a night table on each side of the bed
    bed = rm.need(rm.against_wall("bed", [(2.5, 2.1), (2.1, 2.1), (1.55, 2.0), (1.0, 2.0)], 0.9, sides=head_sides, front=0.45), "bed")
    rm.want(rm.against_wall("wardrobe", [(2.4, 0.6), (1.8, 0.6), (1.2, 0.55), (0.9, 0.5)], 2.3, align=("start", "end", "mid"), front=0.55),
            "wardrobe")
    if bed:
        rm.add("rug", bed["side"], bed["u0"], 0.9, bed["w"], min(1.7, frame(rm.clear, bed["side"])[4] - 0.95), 0.01,
               solid=False)


def bathroom(rm):
    toilet = rm.r.get("toilet", "english")
    x0, y0, x1, y1 = rm.clear
    ends = ["left", "right"] if x1 - x0 >= y1 - y0 else ["back", "front"]  # short walls first: bathe at one end
    others = [s for s in SIDES if s not in ends]
    door_far = sorted(ends, key=lambda s: any(d[0] == s for d in rm.doors))
    across = frame(rm.clear, door_far[0])[3]
    size = [(0.7, 0.75), (0.65, 0.7), (0.55, 0.65)] if toilet == "english" else [(0.85, 1.0), (0.75, 0.9), (0.65, 0.8)]

    def arrange(end, depth):
        """shower at one end, then toilet and basin outside the wet area; a smaller shower leaves them more room"""
        rm.items.clear()
        shower = None
        if depth:
            shower = rm.add("shower", end, 0.0, 0.0, frame(rm.clear, end)[3], depth, 0.02, solid=False)
            if not shower or any(overlap(shower["rect"], k) for k in rm.keep):
                return False
            rm.keep.append(shower["rect"])
        other_end = [e for e in door_far if e != end]
        wc = rm.against_wall("toilet", size, 0.8 if toilet == "english" else 0.3, sides=others + other_end + [end],
                             align=("start", "end", "mid"), style=toilet)
        basin = rm.against_wall("basin", [(0.6, 0.45), (0.5, 0.4), (0.4, 0.32)], 0.9, sides=others[::-1] + other_end + [end],
                                align=("end", "start", "mid"))
        if shower:
            rm.keep.remove(shower["rect"])
        return bool(wc and basin)

    if any(arrange(end, depth) for depth in (1.3, 1.1, 0.9, 0.8, 0.7) for end in door_far):
        return
    if arrange(door_far[0], 0):
        rm.p.warnings.append(f"room {rm.r['id']}: left out the shower area, not enough space")
    else:
        rm.need(None, f"{toilet} toilet and wash basin")


def kitchen(rm):
    sides = [s for s in rm.ranked() if s not in rm.open_sides]
    sides.sort(key=lambda s: -frame(rm.clear, s)[3])
    main = None
    for side in sides:
        length = frame(rm.clear, side)[3]
        for w in [v / 10 for v in range(int(length * 10), 17, -3)]:
            main = rm.against_wall("counter", [(w, 0.6)], 0.9, sides=[side], align=("start", "end", "mid"), front=0.8)
            if main:
                break
        if main:
            break
    rm.need(main, "kitchen counter")
    if main:
        rm.want(rm.against_wall("fridge", [(0.7, 0.68)], 1.75, align=("start", "end"), front=0.6), "fridge")


def living(rm):
    tv = rm.against_wall("tv_wall", [(2.2, 0.4), (1.6, 0.4), (1.2, 0.35)], 0.6, align=("mid", "start", "end"))
    rm.want(tv, "TV unit")
    side = {"back": "front", "front": "back", "left": "right", "right": "left"}[tv["side"]] if tv else rm.ranked()[0]
    _, _, _, length, depth = frame(rm.clear, side)
    sofa = None
    for w, d in ((2.4, 0.95), (2.1, 0.9), (1.7, 0.85)):
        for v0 in sorted({round(max(0.0, min(depth - d, depth - 3.2 - d)), 2), 0.0, 0.3}):
            for u in ((length - w) / 2, 0.1, length - w - 0.1):
                sofa = sofa or (rm.add("sofa", side, u, v0, w, d, 0.85) if u >= 0 and v0 + d <= depth else None)
    rm.want(sofa, "sofa")
    if sofa:
        rm.want(rm.add("coffee_table", side, sofa["u0"] + sofa["w"] / 2 - 0.4, sofa["v0"] + sofa["d"] + 0.4, 0.8, 0.8, 0.4),
                "coffee table")
    rm.want(rm.against_wall("plant", [(0.5, 0.5)], 0.9, align=("start", "end")), "plant")


def dining(rm):
    x0, y0, x1, y1 = rm.clear
    side = "back" if x1 - x0 >= y1 - y0 else "left"
    _, _, _, length, depth = frame(rm.clear, side)
    table = None
    for w, d in ((2.2, 2.0), (1.7, 1.9), (1.4, 1.6), (1.1, 1.5)):  # table with its chairs
        for u in ((length - w) / 2, 0.05, length - w - 0.05):
            for v in ((depth - d) / 2, 0.05, depth - d - 0.05):
                if not table and min(u, v) >= -0.001:
                    table = rm.add("dining_table", side, u, v, w, d, 0.76)
    rm.need(table, "dining table")


def lobby(rm):
    rm.against_wall("seat", [(1.5, 0.8), (1.1, 0.75)], 0.8, align=("start", "end", "mid"))
    rm.against_wall("plant", [(0.5, 0.5)], 0.9, align=("start", "end"))


def terrace(rm):
    rm.against_wall("planter", [(0.5, 0.5)], 0.9, align=("start",))
    rm.against_wall("planter", [(0.5, 0.5)], 0.9, align=("end",))
    x0, y0, x1, y1 = rm.clear
    if x1 - x0 > 2.4 and y1 - y0 > 2.2:
        rm.add("patio_set", "back", (x1 - x0) / 2 - 0.8, (y1 - y0) / 2 - 0.45, 1.6, 0.9, 0.8)


def store(rm):
    rm.against_wall("shelves", [(1.2, 0.45), (0.8, 0.4)], 1.9)


FURNISH = {"bedroom": bedroom, "bathroom": bathroom, "kitchen": kitchen, "living": living, "dining": dining,
           "lobby": lobby, "terrace": terrace, "verandah": lambda rm: None, "stairs": lambda rm: None, "store": store}


# ---------------------------------------------------------------- stairs: two flights side by side and a landing
def stair(p):
    """the U-shaped stair from floor 0 to floor 1, described in its own frame (u climbs away from the entry side)"""
    if p.levels < 2:
        return None
    if p.levels > 2:
        p.errors.append("at most two floors are supported")
        return None
    low = [r for r in p.level_rooms(0) if r["type"] == "stairs"]
    high = [r for r in p.level_rooms(1) if r["type"] == "stairs"]
    if len(low) != 1 or len(high) != 1 or any(abs(low[0][k] - high[0][k]) > 0.01 for k in ("x0", "y0", "x1", "y1")):
        p.errors.append("two floors need one room of type \"stairs\" on each floor, at exactly the same position and size")
        return None
    r = low[0]
    side = r.get("entry", "back")  # the side of the room you walk up from
    clear = [r["x0"] + 0.1, r["y0"] + 0.1, r["x1"] - 0.1, r["y1"] - 0.1]
    origin, U, V, width, length = frame(clear, side)
    go = min(TREAD_MAX, (length - 0.9 - 0.9) / (STAIR_STEPS - 1))
    if width < 1.6 or go < TREAD_MIN:
        need = 1.8 + TREAD_MIN * (STAIR_STEPS - 1) + 0.2
        p.errors.append(f"stairs: needs at least 1.8 m wide and {need:.1f} m long (entry side {side!r}), got {width + 0.2:.2f} x {length + 0.2:.2f} m")
        return None
    rise = (p.H + p.slab) / (2 * STAIR_STEPS)
    start = 0.9
    landing = start + (STAIR_STEPS - 1) * go
    # v runs along the entry wall; the first flight is the one with small v
    return {"origin": list(origin), "u": list(V), "v": list(U), "width": width, "length": length, "go": go, "rise": rise,
            "start": start, "landing": landing, "steps": STAIR_STEPS, "side": side, "clear": clear}


def stair_point(s, u, v):
    return [s["origin"][0] + s["u"][0] * u + s["v"][0] * v, s["origin"][1] + s["u"][1] * u + s["v"][1] * v]


def stair_rect(s, u0, v0, u1, v1):
    a, b = stair_point(s, u0, v0), stair_point(s, u1, v1)
    return [min(a[0], b[0]), min(a[1], b[1]), max(a[0], b[0]), max(a[1], b[1])]


# ---------------------------------------------------------------- walking
FOCUS = {"bedroom": "bed", "bathroom": "toilet", "kitchen": "counter", "living": "sofa", "dining": "dining_table",
         "terrace": "patio_set", "lobby": "seat"}
def house_box(p):
    ground = [r for r in p.level_rooms(0)]
    return [min(r["x0"] for r in ground), min(r["y0"] for r in ground), max(r["x1"] for r in ground), max(r["y1"] for r in ground)]


def blockers(p, lay):
    """rectangles nobody can walk into, per level"""
    out = [[] for _ in range(p.levels)]
    for w in lay["walls"]:
        spans = [(w["a"] - w["t"] / 2, w["b"] + w["t"] / 2)]
        for o in lay["openings"]:
            if o["kind"] == "door" and o["level"] == w["level"] and o["axis"] == w["axis"] and abs(o["pos"] - w["pos"]) < 0.02:
                spans = [s for a, b in spans for s in ((a, min(b, o["a"])), (max(a, o["b"]), b)) if s[1] - s[0] > 0.01]
        out[w["level"]] += [on_line(w["axis"], w["pos"], a, b, w["t"] / 2) for a, b in spans]
    for i in lay["items"]:
        if i["solid"]:
            out[i["level"]].append(i["rect"])
    pw, pd = p.data["plot"]["width"], p.data["plot"]["depth"]
    gx = lay["gate"]
    out[0] += [[-0.3, -0.3, pw + 0.3, -0.05], [-0.3, -0.3, -0.05, pd + 0.3], [pw + 0.05, -0.3, pw + 0.3, pd + 0.3],
               [-0.3, pd + 0.05, gx[0], pd + 0.3], [gx[1], pd + 0.05, pw + 0.3, pd + 0.3]]
    s = lay["stair"]
    if s:
        w, mid = s["width"], s["width"] / 2
        upper = [stair_rect(s, s["start"], 0, s["start"] + 0.05, mid),  # do not walk off the top
                 stair_rect(s, s["start"], -0.05, s["landing"] + 0.9, 0.0)]
        lower = [stair_rect(s, s["start"], mid, s["start"] + 0.05, w)]  # under the second flight
        rail = stair_rect(s, s["start"], mid - 0.04, s["landing"], mid + 0.04)
        out[0] += lower
        out[1] += upper
        lay["stair_blocks"] = [rail]
    return out


class Grid:
    def __init__(self, p, lay):
        pw, pd = p.data["plot"]["width"], p.data["plot"]["depth"]
        self.x0, self.y0 = -0.5, -0.5
        self.nx, self.ny = int((pw + 1) / CELL) + 1, int((pd + 2.5) / CELL) + 1
        self.cells = []
        for level, blocks in enumerate(lay["blocks"]):
            g = bytearray([1]) * (self.nx * self.ny)
            if level > 0:  # upstairs you can only stand where there is a floor
                g = bytearray(self.nx * self.ny)
                for r in p.level_rooms(level):
                    self.fill(g, [r["x0"], r["y0"], r["x1"], r["y1"]], 1, 0.0)
            for b in blocks:
                self.fill(g, b, 0, RADIUS)
            if lay["stair"]:  # the stair has its own fixed path
                s = lay["stair"]
                self.fill(g, stair_rect(s, s["start"], 0, s["length"], s["width"]), 0, 0.0)
            self.cells.append(g)

    def fill(self, g, r, value, grow):
        i0 = max(0, int(math.floor((r[0] - grow - self.x0) / CELL + 0.5)))
        i1 = min(self.nx, int(math.floor((r[2] + grow - self.x0) / CELL + 0.5)) + 1)
        for j in range(max(0, int(math.floor((r[1] - grow - self.y0) / CELL + 0.5))),
                       min(self.ny, int(math.floor((r[3] + grow - self.y0) / CELL + 0.5)) + 1)):
            g[j * self.nx + i0:j * self.nx + i1] = bytes([value]) * max(0, i1 - i0)

    def cell(self, pt):
        return int(round((pt[0] - self.x0) / CELL)), int(round((pt[1] - self.y0) / CELL))

    def point(self, c):
        return [round(self.x0 + c[0] * CELL, 3), round(self.y0 + c[1] * CELL, 3)]

    def ok(self, level, c):
        return 0 <= c[0] < self.nx and 0 <= c[1] < self.ny and self.cells[level][c[1] * self.nx + c[0]] == 1

    def reach(self, level, start):
        seen = {start: None}
        todo = deque([start])
        while todo:
            c = todo.popleft()
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (1, -1), (-1, 1), (-1, -1)):
                n = (c[0] + dx, c[1] + dy)
                if n not in seen and self.ok(level, n) and (not (dx and dy) or (self.ok(level, (c[0] + dx, c[1])) and self.ok(level, (c[0], c[1] + dy)))):
                    seen[n] = c
                    todo.append(n)
        return seen

    def clear_line(self, level, a, b):
        n = max(1, int(math.hypot(b[0] - a[0], b[1] - a[1]) * 2))
        for i in range(n + 1):
            x, y = a[0] + (b[0] - a[0]) * i / n, a[1] + (b[1] - a[1]) * i / n
            if not all(self.ok(level, (int(x + dx), int(y + dy))) for dx in (0, 1) for dy in (0, 1)):
                return False
        return True

    def path(self, level, a, b):
        """waypoints from a to b, straightened"""
        start, goal = self.cell(a), self.cell(b)
        tree = self.reach(level, start)
        if goal not in tree:
            return None
        cells = [goal]
        while tree[cells[-1]] is not None:
            cells.append(tree[cells[-1]])
        cells.reverse()
        out, i = [], 0
        while i < len(cells) - 1:
            j = len(cells) - 1
            while j > i + 1 and not self.clear_line(level, cells[i], cells[j]):
                j -= 1
            out.append(self.point(cells[j]))
            i = j
        return out or [self.point(goal)]

    def nearest(self, level, rect, target):
        """the walkable cell inside rect closest to target"""
        best = None
        i0, j0 = self.cell(rect[:2])
        i1, j1 = self.cell(rect[2:])
        for i in range(i0 + 1, i1):
            for j in range(j0 + 1, j1):
                if self.ok(level, (i, j)):
                    q = self.point((i, j))
                    d = math.dist(q, target)
                    if best is None or d < best[0]:
                        best = (d, q)
        return best[1] if best else None


def tour(p, lay):
    """check that every room can be walked into, and make the room buttons and the guided tour"""
    grid = Grid(p, lay)
    pd = p.data["plot"]["depth"]
    main = next((o for o in lay["openings"] if o["main"] and o["level"] == 0), None)
    if not main:
        p.errors.append("the ground floor needs one door to \"outside\" (the front door)")
        return [], []
    mid = (main["a"] + main["b"]) / 2
    door = [mid, main["pos"]] if main["axis"] == "x" else [main["pos"], mid]
    gx = lay["gate"]
    gate = [(gx[0] + gx[1]) / 2, pd + 0.9]
    s = lay["stair"]
    # where each level is entered from
    entry = {0: gate}
    if s:
        foot = stair_point(s, s["start"] - 0.35, s["width"] * 0.25)
        head = stair_point(s, s["start"] - 0.35, s["width"] * 0.75)
        entry[1] = head
    seen = {lv: grid.reach(lv, grid.cell(e)) for lv, e in entry.items()}
    if s and grid.cell(foot) not in seen[0]:
        p.errors.append("the foot of the stairs cannot be reached from the gate: open the stair room to the next room "
                        "(\"open\") or give it a door on the entry side")

    spots = [{"name": "Gate", "level": 0, "at": gate, "look": door}]
    stops = []
    for r in sorted(p.rooms, key=lambda r: (r["level"], -r["y1"], r["x0"])):
        clear = lay["clear"][f"{r['level']}:{r['id']}"]
        cx, cy = (clear[0] + clear[2]) / 2, (clear[1] + clear[3]) / 2
        if r["type"] == "stairs":
            continue
        doors = [o for o in lay["openings"] if o["level"] == r["level"] and r["id"] in o["rooms"] and o["kind"] == "door"]
        if doors:
            o = doors[0]
            m = (o["a"] + o["b"]) / 2
            at = [m, o["pos"]] if o["axis"] == "x" else [o["pos"], m]
            k = 1 if o["axis"] == "x" else 0
            at[k] += 0.45 if (cy if k else cx) > at[k] else -0.45
        else:
            at = [cx, cy]
        cells = seen.get(r["level"], {})
        stand = grid.nearest(r["level"], clear, at)
        if not stand or grid.cell(stand) not in cells:
            reachable = [grid.point(c) for c in cells
                         if clear[0] < grid.point(c)[0] < clear[2] and clear[1] < grid.point(c)[1] < clear[3]]
            if not reachable:
                p.errors.append(f"room {r['id']} (floor {r['level']}) cannot be walked into: add a door or an \"open\" pair")
                continue
            stand = min(reachable, key=lambda q: math.dist(q, at))
        far = max(((x, y) for x in (clear[0] + 0.2, clear[2] - 0.2) for y in (clear[1] + 0.2, clear[3] - 0.2)),
                  key=lambda q: math.dist(q, stand))
        look = [(far[0] + cx) / 2, (far[1] + cy) / 2]
        down = -0.3 if r["type"] == "bathroom" else -0.1
        # face the thing the room is for, from as far back as the walker can stand
        main_item = next((i for i in lay["items"] if i["room"] == r["id"] and i["level"] == r["level"]
                          and i["type"] == FOCUS.get(r["type"])), None)
        if main_item:
            focus = [(main_item["rect"][0] + main_item["rect"][2]) / 2, (main_item["rect"][1] + main_item["rect"][3]) / 2]
            back = [grid.point(c) for c in cells
                    if clear[0] + 0.2 < grid.point(c)[0] < clear[2] - 0.2 and clear[1] + 0.2 < grid.point(c)[1] < clear[3] - 0.2]
            if back:
                stand = max(back, key=lambda q: math.dist(q, focus))
                look = focus
                down = -max(0.1, min(0.5, math.atan2(1.6 - 0.6, max(0.8, math.dist(stand, focus)))))
                down = round(down * 0.8, 3)
        spots.append({"name": r["name"], "level": r["level"], "at": stand, "look": look, "pitch": down})
        size = f"{clear[2] - clear[0]:.1f} x {clear[3] - clear[1]:.1f} m"
        say = r["name"] + (f": {r.get('toilet', 'english')} toilet" if r["type"] == "bathroom" else f", {size}")
        stops.append({"level": r["level"], "at": stand, "say": say, "pitch": down,
                      "look": [look, [cx, cy], [(clear[0] + clear[2]) / 2 + 0.01, far[1]]]})
    if p.errors:
        return spots, []

    route = [{"start": gate}, {"say": "The gate", "look": [door]}]
    here, level = gate, 0

    def walk(to):
        nonlocal here
        points = grid.path(level, here, to)
        if points is None:
            p.errors.append(f"tour: no way from {here} to {to} on floor {level}")
            return
        route.append({"walk": points})
        here = points[-1]

    def climb(up):
        nonlocal here, level
        w, far = s["width"], s["landing"] + 0.45
        a, b = (w * 0.25, w * 0.75) if up else (w * 0.75, w * 0.25)
        walk(foot if up else head)
        points = [stair_point(s, far, a), stair_point(s, far, b), head if up else foot]
        route.append({"walk": points})
        here, level = points[-1], 1 if up else 0

    pending = list(stops)
    while pending:
        same = [t for t in pending if t["level"] == level]
        if not same:
            climb(level == 0)
            continue
        stop = min(same, key=lambda t: len(grid.path(level, here, t["at"]) or []) * 10 + math.dist(here, t["at"]))
        pending.remove(stop)
        walk(stop["at"])
        route.append({"say": stop["say"], "look": stop["look"], "pitch": stop["pitch"]})
    if level:
        climb(False)
    route.append({"say": "End of the tour. Walk around on your own now.", "look": [door]})
    return spots, route


# ---------------------------------------------------------------- drawing
FILL = {"living": "#f6ecd9", "dining": "#f6ecd9", "kitchen": "#f3e3d3", "bedroom": "#e3ecdc", "bathroom": "#dbe9f0",
        "lobby": "#efe9e2", "stairs": "#e6e0d8", "store": "#e9e6e1", "terrace": "#e8ddc8", "verandah": "#e8ddc8"}


def drawing(p, lay, path):
    k = 70
    pw, pd = p.data["plot"]["width"], p.data["plot"]["depth"]
    pad = 40
    fw = pw * k + pad * 2
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{fw * p.levels:.0f}" height="{pd * k + pad * 3:.0f}" '
           'font-family="sans-serif" text-anchor="middle"><rect width="100%" height="100%" fill="#fff"/>']

    def rect(r, ox, **attrs):
        a = " ".join(f'{n.replace("_", "-")}="{v}"' for n, v in attrs.items())
        out.append(f'<rect x="{ox + r[0] * k:.1f}" y="{pad * 2 + r[1] * k:.1f}" width="{max(0, r[2] - r[0]) * k:.1f}" '
                   f'height="{max(0, r[3] - r[1]) * k:.1f}" {a}/>')

    def text(x, y, ox, s, size=13, fill="#222"):
        out.append(f'<text x="{ox + x * k:.1f}" y="{pad * 2 + y * k:.1f}" font-size="{size}" fill="{fill}">{s}</text>')

    for level in range(p.levels):
        ox = level * fw + pad
        title = f"{p.data.get('title', 'House')} - {['Ground floor', 'First floor'][level]}"
        out.append(f'<text x="{ox + pw * k / 2:.0f}" y="28" font-size="17" font-weight="bold">{title}</text>')
        rect([0, 0, pw, pd], ox, fill="#f7f7f3", stroke="#999", stroke_dasharray="6 4")
        for r in p.level_rooms(level):
            rect([r["x0"], r["y0"], r["x1"], r["y1"]], ox, fill=FILL[r["type"]])
        for i in lay["items"]:
            if i["level"] == level:
                rect(i["rect"], ox, fill="#fff" if i["solid"] else "none", stroke="#8a7a66", stroke_width=1)
                if i["solid"] or i["type"] == "shower":
                    text((i["rect"][0] + i["rect"][2]) / 2, (i["rect"][1] + i["rect"][3]) / 2 + 0.05, ox,
                         i.get("style", i["type"]).replace("_", " "), 8, "#776")
        s = lay["stair"]
        if s:
            for n in range(s["steps"] - 1):
                u = s["start"] + n * s["go"]
                rect(stair_rect(s, u, 0, u + s["go"], s["width"]), ox, fill="none", stroke="#777")
            rect(stair_rect(s, s["landing"], 0, s["length"], s["width"]), ox, fill="none", stroke="#777")
        for w in lay["walls"]:
            if w["level"] == level:
                rect(on_line(w["axis"], w["pos"], w["a"], w["b"], w["t"] / 2), ox, fill="#3b3b3b" if w["kind"] == "full" else "#9a9a9a")
        for o in lay["openings"]:
            if o["level"] == level:
                rect(on_line(o["axis"], o["pos"], o["a"], o["b"], 0.11), ox, fill="#fff" if o["kind"] == "door" else "#7ec3ea",
                     stroke="#b5651d" if o["kind"] == "door" else "#2a7fb0")
        for r in p.level_rooms(level):
            c = lay["clear"][f"{level}:{r['id']}"]
            x, y = (c[0] + c[2]) / 2, (c[1] + c[3]) / 2
            text(x, y - 0.06, ox, r["name"], 13)
            text(x, y + 0.17, ox, f"{c[2] - c[0]:.2f} × {c[3] - c[1]:.2f} m", 11, "#555")
        text(pw / 2, pd + 0.3, ox, "STREET", 12, "#888")
    out.append("</svg>")
    open(path, "w", encoding="utf-8").write("".join(out))


def make(data):
    p = Plan(data)
    check_rooms(p)
    lay = {"walls": walls(p), "openings": openings(p), "items": [], "clear": {}}
    lay["stair"] = stair(p)
    for r in p.rooms:
        rm = Room(p, r, lay["walls"], lay["openings"])
        lay["clear"][f"{r['level']}:{r['id']}"] = rm.clear
        x0, y0, x1, y1 = rm.clear
        if x1 - x0 > 0.6 and y1 - y0 > 0.6:
            FURNISH.get(r["type"], lambda rm: None)(rm)
        lay["items"] += rm.items
    main = next((o for o in lay["openings"] if o["main"] and o["axis"] == "x"), None)
    pw = data["plot"]["width"]
    gm = data.get("gate_x", (main["a"] + main["b"]) / 2 if main else pw / 2)
    gm = min(max(gm, 0.7), pw - 0.7)
    lay["gate"] = [gm - 0.6, gm + 0.6]
    lay["stair_blocks"] = []
    lay["blocks"] = blockers(p, lay)
    lay["house"] = house_box(p)
    lay["spots"], lay["route"] = tour(p, lay) if not p.errors else ([], [])
    lay.update(title=data.get("title", "House"), H=p.H, slab=p.slab, levels=p.levels, plot=data["plot"],
               rooms=[{k: r[k] for k in ("id", "name", "type", "level", "x0", "y0", "x1", "y1")} for r in p.rooms],
               open=[[lv, sorted(pair)] for lv, pair in p.open])
    return p, lay


def main():
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    with open(sys.argv[1], encoding="utf-8") as f:
        data = json.load(f)
    p, lay = make(data)
    out = sys.argv[2]
    os.makedirs(out, exist_ok=True)
    drawing(p, lay, os.path.join(out, "drawing.svg"))
    for w in p.warnings:
        print("WARNING", w)
    for e in p.errors:
        print("ERROR", e)
    if p.errors:
        sys.exit(1)
    with open(os.path.join(out, "layout.json"), "w", encoding="utf-8") as f:
        json.dump(lay, f, indent=1)
    print(f"OK {len(p.rooms)} rooms, {len(lay['items'])} pieces of furniture, {len(p.warnings)} warnings -> {out}/drawing.svg")


if __name__ == "__main__":
    main()
