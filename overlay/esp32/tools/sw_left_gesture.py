#!/usr/bin/env python3
"""Reference model of the left-key gesture core in src/stopwatch_keys.h
(round-1 hardened version), line for line, plus two models of the call site
in muse_input.c dedicated_buttons(): the 1.2.37 one (as in
evidence/current-diff-vs-32258a9.patch, post-image lines 1348-1380) and the
round-1 optional one (patches/03-muse_input-callsite.OPTIONAL.patch).

The C header is the product; this file only exists so the scenario table
(tests/left_gesture_scenarios.json) can be run where no C compiler is
available. tests/test_stopwatch_left_gesture_c.py runs the SAME table
against the real header with cc, and (round-2)
tests/test_stopwatch_left_gesture_c2py.py runs it against the header's own
text translated by tools/c_subset_py.py; all must agree.
Round-2: a tap followed by a second press held to the long threshold is the
long press again (1.2.37), and callsite_round2() models patch 03r2.
Times are integer microseconds, as esp_timer_get_time().
"""
import re
from pathlib import Path

NONE, TAP, DOUBLE, LONG = "NONE", "TAP", "DOUBLE", "LONG"
TAP_MS, DOUBLE_MS, LONG_MS, DEBOUNCE_MS, STUCK_MS = 600, 350, 1000, 40, 10000


def constants_from_header(path):
    """The #defines the model copies, read from the header (sync check)."""
    t = Path(path).read_text(encoding="utf-8")
    out = {}
    for n in ("TAP", "DOUBLE", "LONG", "DEBOUNCE", "STUCK"):
        m = re.search(r"#define\s+STOPWATCH_LEFT_%s_MS\s+(\d+)" % n, t)
        out[n] = int(m.group(1)) if m else None
    return out


class Left:
    def __init__(self):
        self.cancel()

    def cancel(self):
        self.down_us = self.up_us = self.last_up_us = 0
        self.down = self.long_done = False
        self.taps = 0

    def finish(self, up):
        self.cancel()
        self.last_up_us = up

    def press(self, now):
        if self.down:
            return NONE
        since = now - (self.up_us if self.taps else self.last_up_us)
        if (self.taps or self.last_up_us) and since < DEBOUNCE_MS * 1000:
            if self.taps:
                self.taps = 0
                self.down = True
                return NONE
            self.down = True
            self.long_done = True
            self.down_us = now
            return NONE
        late = NONE
        if self.taps and since > DOUBLE_MS * 1000:
            self.taps = 0
            late = TAP
        self.down, self.long_done, self.down_us = True, False, now
        return late

    def release(self, now):
        if not self.down:
            return NONE
        was_long, held = self.long_done, now - self.down_us
        self.down = False
        if not was_long and held >= LONG_MS * 1000:
            self.finish(now)
            return LONG
        if was_long or held >= TAP_MS * 1000:
            self.finish(now)
            return NONE
        if self.taps:
            self.finish(now)
            return DOUBLE
        self.taps, self.up_us = 1, now
        return NONE

    def poll(self, now):
        if self.down and now - self.down_us >= STUCK_MS * 1000:
            self.cancel()
            return NONE
        if self.down and not self.long_done and now - self.down_us >= LONG_MS * 1000:
            self.long_done, self.taps = True, 0
            return LONG
        if not self.down and self.taps and now - self.up_us > DOUBLE_MS * 1000:
            self.finish(self.up_us)
            return TAP
        return NONE

    def busy(self):
        return self.down or bool(self.taps)

    def edges(self, now, pressed, released):
        out = []
        if pressed and released and self.down:
            for a in (self.release(now), self.press(now)):
                if a != NONE:
                    out.append(a)
        else:
            if pressed:
                a = self.press(now)
                if a != NONE:
                    out.append(a)
            if released:
                a = self.release(now)
                if a != NONE:
                    out.append(a)
        return out

    def level(self, now, held):
        return self.release(now) if (not held and self.down) else NONE


class Left1237(Left):
    """The 1.2.37 core exactly (stopwatch_keys.h as in the zip), for the
    baseline comparison."""
    def press(self, now):
        if self.taps and now - self.up_us > DOUBLE_MS * 1000:
            self.taps = 0
        self.down, self.long_done, self.down_us = True, False, now
        return NONE

    def release(self, now):
        if not self.down:
            return NONE
        was_long, held = self.long_done, now - self.down_us
        self.down = False
        if was_long or held >= TAP_MS * 1000:
            self.cancel()
            return NONE
        if self.taps:
            self.cancel()
            return DOUBLE
        self.taps, self.up_us = 1, now
        return NONE

    def poll(self, now):
        if self.down and not self.long_done and now - self.down_us >= LONG_MS * 1000:
            self.long_done, self.taps = True, 0
            return LONG
        if not self.down and self.taps and now - self.up_us > DOUBLE_MS * 1000:
            self.cancel()
            return TAP
        return NONE


def callsite_1237(g, now, pressed, released, ok=True):
    """muse_input.c dedicated_buttons() left-key block as of 1.2.37
    (lock/sleep paths left out: ok=False stands for any of them)."""
    acts = []
    left = NONE if released else g.poll(now)
    if released:
        left = g.release(now)
    if not ok:
        g.cancel()
        left = NONE
    if left != NONE:
        acts.append(left)
    if pressed and ok:
        g.press(now)
    return acts


def callsite_round1(g, now, pressed, released, ok=True):
    """The optional round-1 call site (patch 03)."""
    acts = []
    release_first = released and (not pressed or g.down)
    left = g.poll(now)
    if release_first:
        r = g.release(now)
        if r != NONE:
            left = r
    if not ok:
        g.cancel()
        left = NONE
    if left != NONE:
        acts.append(left)
    if pressed and ok:
        a = g.press(now)
        if a != NONE:
            acts.append(a)
        if released and not release_first:
            a = g.release(now)
            if a != NONE:
                acts.append(a)
    return acts


def callsite_round2(g, now, pressed, released, ok=True):
    """patches/03r2: poll first (also on release ticks), then both edges in
    the order sw_left_edges() decides; lock/sleep (ok=False) cancel."""
    acts = []
    left = g.poll(now)
    if not ok:
        g.cancel()
        left = NONE
    if left != NONE:
        acts.append(left)
    if (pressed or released) and ok:
        acts += g.edges(now, pressed, released)
    return acts


def run_core(events, cls=Left):
    """events: [[op, t_ms, ...]] with op in press/release/poll/cancel/
    edges(pressed, released)/level(held)/busy. Returns [[act, t_ms], ...];
    busy records ["BUSY", t] when sw_left_busy() is true."""
    g, out = cls(), []
    for ev in events:
        op, t = ev[0], ev[1]
        now = int(round(t * 1000))
        if op == "press":
            acts = [g.press(now)]
        elif op == "release":
            acts = [g.release(now)]
        elif op == "poll":
            acts = [g.poll(now)]
        elif op == "cancel":
            g.cancel(); acts = []
        elif op == "edges":
            acts = g.edges(now, bool(ev[2]), bool(ev[3]))
        elif op == "level":
            acts = [g.level(now, bool(ev[2]))]
        elif op == "busy":
            acts = ["BUSY"] if g.busy() else []
        else:
            raise ValueError(op)
        out += [[a, t] for a in acts if a != NONE]
    return out


def run_callsite(ticks, site, cls):
    """ticks: [[t_ms, pressed, released, ok]] -- one input-task call each."""
    g, out = cls(), []
    for t, p, r, ok in ticks:
        busy = p or r or g.busy()
        if not busy:
            continue
        out += [[a, t] for a in site(g, int(round(t * 1000)), bool(p), bool(r), bool(ok))]
    return out


def expand(events):
    """['polls', a, b, step] -> one ['poll', t] every step ms, a..b inclusive."""
    out = []
    for e in events:
        if e[0] == "polls":
            out += [["poll", t] for t in range(e[1], e[2] + 1, e[3])]
        else:
            out.append(e)
    return out


def ticks_from(d):
    """A callsite scenario's points -> one [t, pressed, released, ok] per tick."""
    pts = {p[0]: p for p in d["points"]}
    ok, out = True, []
    for t in range(0, d["end"] + 1, d["step"]):
        if t in pts:
            _, p, r, ok = pts[t]
            out.append([t, p, r, ok])
        else:
            out.append([t, 0, 0, ok])
    return out
