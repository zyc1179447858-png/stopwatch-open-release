#!/usr/bin/env python3
"""1.2.37: the left key's gateway rules (tools/sw_lights_rules.py): the tap
unchanged, double and long added, guard and away never broken, every refusal
said. Pure Python."""
import itertools, pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "tools"))
import sw_lights_rules as R
fails = []
def ck(name, ok):
    print(("PASS " if ok else "FAIL ") + name)
    if not ok: fails.append(name)
ALL = set(R.TAP_DAY) | set(R.SIDE) | {R.MAIN_LIGHT} | set(R.GUARDED)
off = {e: False for e in ALL}
def st(*on):
    s = dict(off); s.update({k: True for k in on}); return s
def d(g, s, **kw):
    return R.decide(g, s, **{"hour": 14, "guard": False, "away": False, **kw})

# the tap: unchanged
ck("tap, day, all off: the day set on", sorted(d("tap", off).on) == sorted(R.TAP_DAY))
ck("tap, day, one on: those on go off", d("tap", st("side_light_2")).off == ["side_light_2"])
ck("tap, night: the night light only", d("tap", off, hour=23).on == ["night_light"] and d("tap", off, hour=5).on == ["night_light"])
ck("tap, night, the night light on: off", d("tap", st("night_light"), hour=2).off == ["night_light"])
ck("tap, 06:00 is day", d("tap", off, hour=6).on != ["night_light"])
# double
ck("double: the main light on", d("double", off).on == [R.MAIN_LIGHT] and d("double", off).say == "Main light on")
q = d("double", st(R.MAIN_LIGHT))
ck("double: already on is nothing, not a toggle", not q.on and not q.off and not q.refused)
ck("double never touches the side or guarded lights", set(d("double", off).on) == {R.MAIN_LIGHT})
# long
p = d("long", off)
ck("long: night + the socket, the socket once", sorted(p.on) == sorted(list(R.SIDE) + [R.MAIN_LIGHT]) and p.on.count(R.MAIN_LIGHT) == 1)
ck("long: only what is off is turned on", d("long", st("side_light_1")).on == ["side_light_2", "night_light", R.MAIN_LIGHT])
ck("long never turns anything off", not d("long", st(*[e for e in ALL if e != "side_light_2"])).off)
# away: off only, refused out loud
for g in ("tap", "double", "long"):
    q = d(g, off, away=True)
    ck(f"away: {g} on is refused, said, nothing switched", q.refused == "away" and q.say == "Away: off only" and not q.on and not q.off)
ck("away: a tap still turns lights off", d("tap", st("side_light_1"), away=True).off == ["side_light_1"])
# guard: the guarded light is never turned on
ck("guard: a day set that names the guarded light leaves it off", "guarded_light" not in d("tap", off, guard=True, tap_day=R.TAP_DAY + ("guarded_light",)).on)
ck("guard: a set that is only the guarded light is refused and said", d("tap", off, guard=True, tap_day=("guarded_light",)).refused == "guard")
ck("guard: the guarded light can still be turned off", d("tap", st("guarded_light"), guard=True, tap_day=("guarded_light",)).off == ["guarded_light"])
ck("guard: double and long go as asked (no guarded light in them)", d("double", off, guard=True).on == [R.MAIN_LIGHT] and R.MAIN_LIGHT in d("long", off, guard=True).on)
# night for double/long: the wearer's call, refused by default
ck("night: double/long refused by default, said", d("double", off, hour=1).refused == "night" and d("long", off, hour=23).say == "Night: night light only")
ck("night: allowed only when the wearer says", d("double", off, hour=1, night_on="allow").on == [R.MAIN_LIGHT])
ck("night allowed still never beats away", d("long", off, hour=1, night_on="allow", away=True).refused == "away")
# unknown entities are never switched
ck("an entity HA doesn't have is never switched", d("double", {k: v for k, v in off.items() if k != R.MAIN_LIGHT}).refused == "unknown")
# the invariant over every combination
bad = 0
names = sorted(ALL)
for g, h, w, a, na in itertools.product(("tap", "double", "long"), range(24), (False, True), (False, True), ("refuse", "allow")):
    for bits in range(0, 1 << len(names), 5):
        s = {e: bool(bits >> i & 1) for i, e in enumerate(names)}
        for day in (R.TAP_DAY, R.TAP_DAY + R.GUARDED):
            p = R.decide(g, s, hour=h, guard=w, away=a, night_on=na, tap_day=day)
            bad += (not R.invariant_ok(p, guard=w, away=a)) or any(s[e] for e in p.on) or any(not s[e] for e in p.off)
            bad += g != "tap" and bool(p.off)
ck("every gesture/hour/guard/away/state: away never on, a guarded light never on, on only what is off, off only what is on, double/long never off", not bad)
print(f"fails={len(fails)}"); sys.exit(bool(fails))
