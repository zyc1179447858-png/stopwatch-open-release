#!/usr/bin/env python3
"""Reference rules for the StopWatch's left key, for the home gateway
(1.2.37). Pure: give it what HA says now, get back what to switch, or why
not. The watch only says which gesture; these decide.

    tap     unchanged: 06:00-23:00 the day set, 23:00-06:00 the night light only;
            any of the set on -> all of it off, else all of it on.
    double  the main light on (a light or a switched socket, not a light).
    long    the side lights + the main light on (the socket once).

Guards, before anything is switched, for every gesture:
    guard     while the guard is on, nothing in GUARDED is ever turned on
            (turning it off is still allowed).
    away    off only: any "on" is refused whole, with its reason; never
            silently done, never half done.
    night   (23:00-06:00) double/long are refused by default, because the tap's
            night rule allows the night light only. NIGHT_ON is the wearer's call.

Entity names below are placeholders: map them to the real HA entity ids in
the gateway's own config, never here.
"""
from dataclasses import dataclass, field

TAP_DAY = ("side_light_1", "side_light_2", "night_light", "main_light")   # stand-in for the gateway's existing "all": keep its own list
TAP_NIGHT = ("night_light",)
SIDE = ("side_light_1", "side_light_2", "night_light")
MAIN_LIGHT = "main_light"
GUARDED = ("guarded_light", "guarded_socket")
NIGHT_ON = "refuse"   # "refuse" (default) | "allow": double/long between 23:00 and 06:00


@dataclass
class Plan:
    on: list = field(default_factory=list)
    off: list = field(default_factory=list)
    refused: str = ""    # why nothing was switched; "" when the plan stands
    say: str = ""        # the face's words (stopwatch_idle_core.c has the Chinese)


def night(hour):
    return hour >= 23 or hour < 6


def _guard_on(want, *, guard, away, gesture, hour, night_on):
    """The entities to turn on, or a refusal."""
    if not want:
        return Plan()
    if away:
        return Plan(refused="away", say="Away: off only")
    if gesture != "tap" and night(hour) and night_on != "allow":
        return Plan(refused="night", say="Night: night light only")
    keep = [e for e in want if not (guard and e in GUARDED)]
    if not keep:
        return Plan(refused="guard", say="Guarded light stays off")
    return Plan(on=keep)


def decide(gesture, states, *, hour, guard, away, night_on=NIGHT_ON,
           tap_day=TAP_DAY, tap_night=TAP_NIGHT):
    """gesture: "tap" | "double" | "long". states: {entity: True(on)/False}.
    An entity HA doesn't know (missing) is never switched."""
    def known(es):
        return [e for e in dict.fromkeys(es) if e in states]
    if gesture == "tap":
        group = known(tap_night if night(hour) else tap_day)
        if not group:
            return Plan(refused="unknown", say="Lights ?")
        if any(states[e] for e in group):
            return Plan(off=[e for e in group if states[e]], say="Lights off")   # off is always allowed
        p = _guard_on(group, guard=guard, away=away, gesture=gesture, hour=hour, night_on=night_on)
        if not p.refused:
            p.say = "Lights on"
        return p
    if gesture == "double":
        want = known([MAIN_LIGHT])
        if not want:
            return Plan(refused="unknown", say="Lights ?")
        if states[MAIN_LIGHT]:
            return Plan(say="Main light already on")
        p = _guard_on(want, guard=guard, away=away, gesture=gesture, hour=hour, night_on=night_on)
        if not p.refused:
            p.say = "Main light on"
        return p
    if gesture == "long":
        want = known(list(SIDE) + [MAIN_LIGHT])
        if not want:
            return Plan(refused="unknown", say="Lights ?")
        off_now = [e for e in want if not states[e]]
        if not off_now:
            return Plan(say="Both groups on")
        p = _guard_on(off_now, guard=guard, away=away, gesture=gesture, hour=hour, night_on=night_on)
        if not p.refused:
            p.say = "Both groups on"
        return p
    return Plan(refused="gesture", say="Lights ?")


def invariant_ok(plan, *, guard, away):
    """What must hold for every plan: checked by the tests and worth an
    assert in the gateway right before it calls HA."""
    if away and plan.on:
        return False
    if guard and any(e in GUARDED for e in plan.on):
        return False
    if plan.refused and (plan.on or plan.off):
        return False
    return not set(plan.on) & set(plan.off)
