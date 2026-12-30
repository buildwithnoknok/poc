# SPDX-License-Identifier: MIT
# Copyright 2026 noknok (Christopher Houben)
"""Logic tests for the exploration products (20-25 Nov 2026), run on the PC with fakebrain.

    python tools/sim/test_products.py [path to poc repo]      (default: this repo)
    NK_BRAIN=<brain-Pico clone> ...     for the 3 data products (they need noknok_feeds.py)

Each test drives the product with scripted button / knob / sensor events on a fake clock and
checks what it showed, played and lit. Not a bench test: no I2C, no real timing.
"""
import os, sys, random, json
sys.path.insert(0, os.path.dirname(__file__))
import fakebrain
from fakebrain import Sim

POC = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..")
FAILS = []
COVERED = set()          # product scripts a test ran (filled by script())

# RULE (DEV-297): every product in manifests/catalog.json has a test_* function here.
# CI fails for a catalog product without one. NO_TEST_YET held the 6 products published before the
# rule; since 6 Dec 2026 all of them have a test and it is empty. Keep it empty: a new product gets
# its test in the same pull request, never an entry here.
NO_TEST_YET = set()


def script(name):
    """Path of the product code to run. DEV-364 (ADR-015): scripts/<product>.py is a one-line stub
    `import <core>`; the simulator runs scripts/<core>.py, the readable source of the shipped .mpy
    (build_product_mpy.py --check-all proves the two are the same program)."""
    COVERED.add(name)
    path = os.path.join(POC, "scripts", name)
    with open(path, encoding="utf-8") as f:
        code = [l for l in f.read().splitlines() if l.strip() and not l.lstrip().startswith("#")]
    if len(code) == 1 and code[0].startswith("import ") and "," not in code[0]:
        core = code[0].split()[1] + ".py"
        COVERED.add(core)
        return os.path.join(POC, "scripts", core)
    return path


def catalog_scripts():
    """{product id: product.py file name} of every product in the public catalog."""
    with open(os.path.join(POC, "manifests", "catalog.json"), encoding="utf-8") as f:
        cat = json.load(f)
    out = {}
    for p in cat["products"]:
        with open(os.path.join(POC, "manifests", p["manifest"].rsplit("/", 1)[1]), encoding="utf-8") as f:
            m = json.load(f)
        for fl in m.get("files", []):
            if fl.get("dest") == "product.py":
                out[p["id"]] = fl["url"].rsplit("/", 1)[1]
    return out


def check_coverage(skipped):
    print("coverage: every catalog product has a logic test")
    products = catalog_scripts()
    for pid, name in sorted(products.items()):
        tested = name in COVERED or name in skipped
        if tested and name in NO_TEST_YET:
            check(False, "%s has a test now: remove %s from NO_TEST_YET" % (pid, name))
        elif not tested and name not in NO_TEST_YET:
            check(False, "%s (%s) has NO logic test: add a test_* function to tools/sim/test_products.py "
                         "(Ecosystem software/authoring-products.md, 'Logic test')" % (pid, name))
    print("  ok   %d catalog products, %d without a test yet (listed in NO_TEST_YET)"
          % (len(products), len(NO_TEST_YET)))


def check(cond, msg):
    print(("  ok   " if cond else "  FAIL ") + msg)
    if not cond:
        FAILS.append(msg)


def shown(sim, region):
    return [d[1] for (t, d) in sim.where("disp.set") if d[0] == region]


def seen(sim, region, text):
    return text in shown(sim, region)


# ----------------------------------------------------------------------------------------------
def test_quiz():
    print("quiz_buzzers")
    sim = Sim(buttons=4, display=True, buzzer=True)
    sim.settings.v.update(points_to_win=2)
    # question 1: team 3 (index 2) jumps the gun at 1 s, team 2 buzzes first at 5 s,
    # quizmaster holds the button 1.3 s = right
    sim.tap(2, t=1.0)
    sim.tap(1, t=5.0)
    sim.tap(0, t=5.5)                       # a later press must not steal the buzz
    sim.press(1, t=7.0, hold=1.3)
    # question 2 (countdown 3 s after 1.5 s of "Correct!"): team 1 buzzes, tap = wrong,
    # team 4 buzzes and is right -> still 1:0 ... then team 2 wins question 3 -> game over
    sim.run(script("quiz_buzzers.py"), seconds=12.5)
    check(seen(sim, "status", "T3 early!"), "false start is shown")
    check(any(d == (255 * 120 // 255 * 0 + int(255 * 0.25 * 120 / 255), 0, 0) or d[0] > 0 and d[1] == 0 and d[2] == 0
              for (t, d) in sim.where("btn2.color", 1.0, 1.5)), "false-start team lit red")
    check(seen(sim, "title", "Team 2"), "first buzz wins: Team 2")
    check(not seen(sim, "title", "Team 1"), "a later press does not steal the buzz")
    check(seen(sim, "status", "Correct!"), "hold = correct")
    check(seen(sim, "scores", "0 1 0 0"), "score 0 1 0 0")
    # round 2 on a fresh sim: wrong answer locks the team out, another team can answer
    sim = Sim(buttons=4, display=True, buzzer=True)
    sim.settings.v.update(points_to_win=1, countdown=False)
    sim.tap(0, t=1.0)                       # team 1 buzzes
    sim.tap(0, t=2.0)                       # quizmaster taps = wrong
    sim.tap(0, t=4.0)                       # team 1 is locked out: must be ignored
    sim.tap(3, t=5.0)                       # team 4 buzzes
    sim.press(3, t=6.5, hold=1.3)           # right -> points_to_win 1 -> victory
    sim.run(script("quiz_buzzers.py"), seconds=9.5)
    check(seen(sim, "status", "Wrong"), "tap = wrong")
    check(shown(sim, "status").count("Answer?") == 2, "locked-out team cannot buzz again (2 answers: team 1, then team 4)")
    check(seen(sim, "title", "Team 4"), "second team gets its chance")
    check(seen(sim, "title", "T4 WINS!"), "first to points_to_win wins")
    # timeout counts as wrong
    sim = Sim(buttons=2, display=True, buzzer=True)
    sim.settings.v.update(countdown=False, answer_s=3)
    sim.tap(1, t=1.0)
    sim.run(script("quiz_buzzers.py"), seconds=6)
    check(seen(sim, "status", "Wrong"), "no answer in time = wrong")


def test_duel():
    print("reaction_duel")
    random.seed(1)
    sim = Sim(buttons=2, display=True, buzzer=True)
    sim.settings.v.update(rounds_to_win=2, min_wait_s=2, max_wait_s=3)
    # round 1: player 1 presses early at 1 s -> player 2 gets the point
    sim.tap(0, t=3.0)
    # then wait; we do not know the GO time (random) so press from a log-driven hook
    state = {"go": None}

    def watcher():
        pass
    sim.run(script("reaction_duel.py"), seconds=20)
    check(seen(sim, "title", "P2 scores"), "false start gives the round to the other player")
    check(seen(sim, "info", "P1 early"), "false start named")
    # reaction round: press button 1 shortly after green
    random.seed(2)
    sim = Sim(buttons=2, display=True, buzzer=True)
    sim.settings.v.update(rounds_to_win=1, min_wait_s=2, max_wait_s=3)
    seq = {"go": None}
    orig_log = sim.log

    class L(list):
        def append(self, x):
            list.append(self, x)
            if x[1] == "disp.set" and x[2] == ("title", "GO!") and seq["go"] is None:
                seq["go"] = x[0]
                sim.tap(1, t=x[0] + 0.250)
    sim.log = L()
    sim.run(script("reaction_duel.py"), seconds=15)
    check(seq["go"] is not None, "GO shown")
    check(any(i.startswith("P2 2") and i.endswith(" ms") for i in shown(sim, "info")), "P2 reaction time ~250 ms shown: %s" % shown(sim, "info"))
    check(seen(sim, "title", "P2 WINS!"), "P2 wins the duel")
    check(sim.settings.infos["best_ms"]() is not None, "best time is exposed as info")


def test_focus():
    print("focus_timer")
    sim = Sim(buttons=1, knob=True, display=True, buzzer=True)
    sim.settings.v.update(focus_min=5, break_min=1, long_break_min=2, sessions_before_long=2)
    sim.turn(1.0, 2)                        # 5 -> 15 min
    sim.turn(1.5, -1)                       # -> 10
    sim.tap(0, t=3.0)                       # start
    sim.knob_tap(60.0)                      # pause at 57 s into focus
    sim.knob_tap(120.0)                     # resume
    sim.run(script("focus_timer.py"), seconds=60 * 25)
    check(sim.settings.v["focus_min"] == 10, "knob sets focus minutes (10)")
    check(seen(sim, "title", "FOCUS") and seen(sim, "title", "Paused"), "focus + pause shown")
    check(seen(sim, "title", "BREAK"), "short break after focus")
    check("09:59" in shown(sim, "time") or "10:00" in shown(sim, "time"), "countdown starts at 10:00")
    t_break = [t for (t, d) in sim.where("disp.set") if d == ("title", "BREAK")][0]
    # focus started at 3 s, paused 60 -> 120 (60 s lost): break at 3 + 600 + 60 = 663 s
    check(abs(t_break - 663) < 2, "pause stops the clock (break at %.0f s, expected ~663)" % t_break)
    check(seen(sim, "title", "LONG BREAK"), "long break after sessions_before_long blocks")


def test_focus_stop():
    print("focus_timer (stop by hold)")
    sim = Sim(buttons=1, knob=True, display=True, buzzer=True)
    sim.settings.v.update(focus_min=5)
    sim.tap(0, t=1.0)
    sim.press(0, t=10.0, hold=1.3)
    sim.run(script("focus_timer.py"), seconds=20)
    check(shown(sim, "title")[-1] == "Ready", "hold 1 s stops: back to Ready")


def test_box():
    print("puzzle_box")
    sim = Sim(buttons=1, knob=True, display=True, buzzer=True)
    sim.settings.v.update(code="7-21-33", open_s=5, lockout_after=2, lockout_s=10)

    def dial(t, n):
        sim.turn(t, n)

    # wrong: 7, 21, 30 -> 2/3
    dial(1, 7); sim.tap(0, t=2)
    dial(3, 14); sim.tap(0, t=4)
    dial(5, 9); sim.tap(0, t=6)            # 30
    # wrong again: 1,2,3 -> locked out
    dial(10, -29)                          # position 1
    sim.tap(0, t=11)
    dial(12, 1); sim.tap(0, t=13)
    dial(14, 1); sim.tap(0, t=15)
    # (locked 10 s) then right: 7, 21, 33 -> dial from 3
    dial(30, 7); sim.tap(0, t=31)          # 7 (the dial restarts at 0 for every attempt)
    dial(32, 14); sim.tap(0, t=33)         # 21
    dial(34, 12); sim.tap(0, t=35)         # 33
    sim.run(script("puzzle_box.py"), seconds=45)
    check(seen(sim, "dial", "2/3"), "hint shows 2/3 right")
    check(seen(sim, "title", "WRONG"), "wrong code is shown")
    check(seen(sim, "title", "LOCKED"), "lockout after 2 wrong codes")
    check(seen(sim, "title", "OPEN!"), "right code opens")
    t_open = [t for (t, d) in sim.where("disp.set") if d == ("title", "OPEN!")][0]
    check(30 < t_open < 40, "opened at %.1f s" % t_open)
    check(sim.settings.infos["state"]() in ("Locked", "Open"), "state info works")
    # hint off hides the count
    sim = Sim(buttons=1, knob=True, display=True, buzzer=True)
    sim.settings.v.update(code="5", show_hint=False)
    sim.turn(1, 6); sim.tap(0, t=2)
    sim.run(script("puzzle_box.py"), seconds=6)
    check(not seen(sim, "dial", "0/1"), "show_hint off hides the count")
    # broken code falls back to a usable default
    sim = Sim(buttons=1, knob=True, display=True, buzzer=True)
    sim.settings.v.update(code="abc")
    sim.run(script("puzzle_box.py"), seconds=3)
    check(seen(sim, "title", "Number 1/3"), "broken code falls back to 3 numbers")


def test_breath():
    print("breathing_guide")
    sim = Sim(knob=True, buzzer=True, leds16=True)
    sim.settings.v.update(pattern="box", session_min=1, sound=True, brightness=255, color="#FFFFFF")
    sim.turn(1.0, 1)                        # pattern -> relax
    sim.knob_tap(5.0)                       # start
    sim.run(script("breathing_guide.py"), seconds=100)
    check(sim.settings.v["pattern"] == "relax", "knob turn changes the pattern")
    frames = sim.where("leds16")
    lit = [sum(1 for px in f if px[0] >= 250) for (t, f) in frames]
    check(max(lit) == 16, "ring fills completely at the top of the breath")
    # sample at box? pattern is relax: inhale 4 s from t~6.2 -> full at ~10.2
    check(any(16 == n for n in lit), "full ring reached")
    full_t = [t for (t, f), n in zip(frames, lit) if n == 16][0]
    check(9.0 < full_t < 10.5, "full at the end of the 4 s inhale (%.1f s)" % full_t)
    # session ends: frames dark-ish at the end, chime played
    check(sim.where("buzz")[-1][1][2] == 20, "chime is quiet (volume 20)")
    check(sum(1 for px in frames[-1][1] if px[0] > 20) <= 1, "ring faded at the end")
    # stop by press mid-session
    sim = Sim(knob=True, buzzer=True, leds16=True)
    sim.settings.v.update(session_min=5)
    sim.knob_tap(1.0); sim.knob_tap(10.0)
    sim.run(script("breathing_guide.py"), seconds=20)
    last_full = max(t for (t, f) in sim.where("leds16"))
    check(sum(1 for px in sim.where("leds16")[-1][1] if px[0] > 20) == 0, "stopped session returns to dim glow")


class Obj:
    pass


def test_plant():
    print("plant_climate_monitor")
    light, therm = Obj(), Obj()
    light.lux, therm.temperature = 3000.0, 22.0
    sim = Sim(buttons=1, display=True, thirdparty={"veml7700": [light], "tmp102": [therm]})
    sim.settings.v.update(plant="leafy")
    sim.at(5, lambda: setattr(light, "lux", 300.0))       # too dark
    sim.at(10, lambda: setattr(therm, "temperature", 31.0))   # too hot
    sim.at(15, lambda: setattr(therm, "temperature", 12.0))   # too cold
    sim.at(20, lambda: (setattr(therm, "temperature", 21.0), setattr(light, "lux", 0.5)))  # night
    sim.at(25, lambda: setattr(light, "lux", 50000.0))    # too bright
    sim.at(30, lambda: setattr(light, "lux", None))       # hiccup
    sim.tap(0, t=34)                                      # page 2
    sim.tap(0, t=36)                                      # page 3
    sim.run(script("plant_climate_monitor.py"), seconds=40)
    r3 = shown(sim, "r3")
    for want in ("Happy!", "Too dark", "Too hot", "Too cold", "Sleeping", "Too bright"):
        check(want in r3, "verdict %r shown" % want)
    check(("lo 12.0 C" in shown(sim, "r1")) and ("hi 31.0 C" in shown(sim, "r2")), "min / max kept")
    check(any(x.endswith("hours") for x in shown(sim, "r1")), "good-light page shown")
    bl = [d for (t, d) in sim.where("disp.backlight")]
    check(0.1 in bl and bl[-1] == 1.0 or 0.1 in bl, "backlight dims at night: %s" % bl)
    check(sim.settings.infos["lux"]() is None, "info lux survives None")
    check(any(x == (0, 255, 0) or (x[1] > 0 and x[0] == 0 and x[2] == 0) for (t, x) in sim.where("btn0.color")), "green LED when happy")


class GuardSim(Sim):
    """Room Guard with the given boards; pir_at = the bus of the PIR (it has no ID)."""
    def __init__(self, boards="pir bump light temp", display=True, pir_at="A", **settings):
        self.pir, self.acc, self.lux, self.tmp = Obj(), Obj(), Obj(), Obj()
        self.pir.motion, self.acc.acceleration = False, (0.0, 0.0, 9.8)
        self.lux.lux, self.tmp.temperature = 100.0, 21.5
        have = {"msa311": ("bump", self.acc), "veml7700": ("light", self.lux), "tmp102": ("temp", self.tmp)}
        Sim.__init__(self, buttons=1, buzzer=True, display=display,
                     thirdparty={t: [o] for t, (n, o) in have.items() if n in boards.split()},
                     unknown={(pir_at, 0x30): self.pir} if "pir" in boards.split() else None)
        self.settings.v.update(dict(dict(exit_s=3, entry_s=4, alarm_s=6), **settings))
        self.states = []

    def put(self, t, obj, name, value):
        self.at(t, lambda: setattr(obj, name, value))

    def peek(self, t, *names):
        """Remember what the app would show at time t."""
        self.at(t, lambda: self.states.append(tuple(self.settings.infos[n]() for n in names)))

    def go(self, seconds):
        self.run(script("desk_guard.py"), seconds=seconds)
        if self.now < seconds:
            check(False, "desk_guard stopped by itself at %.1f s" % self.now)
        return self

    def sirens(self, **kw):
        return [t for t, d in self.where("buzz", **kw) if d[1] == 800 and d[0] in (900, 1400)]


def test_guard():
    print("desk_guard")
    import itertools
    # 1. any combination of boards starts; it arms only with an alarm sensor (criteria 1, 2)
    bad = []
    for n in range(5):
        for combo in itertools.combinations(("pir", "bump", "light", "temp"), n):
            for disp in (False, True):
                g = GuardSim(" ".join(combo), display=disp)
                g.tap(0, t=1)
                g.peek(8, "state", "problem")
                g.go(10)
                want = "Armed" if set(combo) - {"temp"} else "Disarmed"
                if g.states[0][0] != want or (want == "Armed") != (g.states[0][1] == "None"):
                    bad.append((combo, disp, g.states[0]))
    check(not bad, "32 board combinations start, arm only with an alarm sensor %s" % bad)
    g = GuardSim("temp")
    g.tap(0, t=1); g.peek(5, "state", "problem"); g.go(6)
    check(g.states == [("Disarmed", "No alarm sensor connected")], "no sensor: reason in the app %s" % g.states)
    check(len(g.where("tune", since=0.9)) == 1 and g.where("tune", since=0.9)[0][1] == 4, "no sensor: error sound")
    g = GuardSim(pir_on=False, bump_on=False, light_on=False)
    g.tap(0, t=1); g.peek(5, "state", "problem"); g.go(6)
    check(g.states == [("Disarmed", "All alarm sensors are switched off")], "all off: refuses %s" % g.states)

    # 2. every trigger, and its switch (criterion 3)
    for what, obj, name, val, key in (("Movement", "pir", "motion", True, "pir_on"),
                                      ("Bump", "acc", "acceleration", (1.5, 0.0, 9.8), "bump_on"),
                                      ("Light", "lux", "lux", 400.0, "light_on"),
                                      ("Light", "lux", "lux", 5.0, "light_on")):
        g = GuardSim()
        g.tap(0, t=1); g.put(15, getattr(g, obj), name, val); g.peek(16.5, "state", "last_trigger"); g.go(18)
        check(g.states == [("Entry", what)], "%s %s starts the entry delay %s" % (what, val, g.states))
        g = GuardSim(**{key: False})
        g.tap(0, t=1); g.put(15, getattr(g, obj), name, val); g.peek(29, "state"); g.go(30)
        check(g.states == [("Armed",)], "%s switched off: no trigger %s" % (what, g.states))

    # 3. no false alarms: daylight, tiny drift, one odd light reading, temperature (criteria 3, 4)
    g = GuardSim()
    g.tap(0, t=1)
    for i in range(600):                                        # 10 min: the light goes 100 -> 1600 lx
        g.put(10 + i, g.lux, "lux", 100.0 * 2 ** (i / 150))
    g.put(20, g.acc, "acceleration", (0.0, 0.1, 9.85))
    g.put(30, g.tmp, "temperature", 45.0)
    g.peek(609, "state", "temperature"); g.go(610)
    check(g.states == [("Armed", 45.0)], "dawn, drift and heat: still armed %s" % g.states)
    g = GuardSim("light")
    g.tap(0, t=1); g.put(15.0, g.lux, "lux", 900.0); g.put(15.2, g.lux, "lux", 100.0)
    g.peek(19, "state"); g.go(20)
    check(g.states == [("Armed",)], "one odd light reading is ignored %s" % g.states)

    # 4. the PIR still reports after you left; somebody who stays is noticed (criterion 6)
    g = GuardSim()
    g.put(1, g.pir, "motion", True); g.tap(0, t=1); g.put(8, g.pir, "motion", False)
    g.peek(19, "state"); g.go(20)
    check(g.states == [("Armed",)], "PIR busy 4 s after arming: no false alarm %s" % g.states)
    g = GuardSim(alarm_s=5)
    g.put(1, g.pir, "motion", True); g.tap(0, t=1)
    g.peek(30, "state"); g.peek(62, "state"); g.go(63)
    check(g.states == [("Armed",), ("Entry",)], "PIR never quiet: warm-up ignored, then noticed %s" % g.states)

    # 5. only sirens count (criterion 7)
    g = GuardSim()
    g.tap(0, t=1); g.put(15, g.acc, "acceleration", (1.5, 0.0, 9.8)); g.put(15.3, g.acc, "acceleration", (0.0, 0.0, 9.8))
    g.tap(0, t=17); g.peek(18, "state", "triggers")             # disarmed in time
    g.tap(0, t=20); g.put(35, g.pir, "motion", True); g.put(36, g.pir, "motion", False)
    g.peek(41, "state", "triggers"); g.peek(48, "state", "triggers"); g.go(50)
    check(g.states == [("Disarmed", 0), ("ALARM", 1), ("Armed", 1)], "count goes up with the siren only %s" % g.states)
    check(not g.sirens(until=38) and len(g.sirens()) > 5, "siren after the entry delay, not before")
    s = g.sirens()
    check(max(b - a for a, b in zip(s, s[1:])) < 0.6, "siren: each tone starts before the last one ends")

    # 6. a sensor stops answering while armed: warned, named, the others guard, it recovers (criterion 5)
    for name, obj, attr, ok in (("PIR", "pir", "motion", False), ("Bump", "acc", "acceleration", (0, 0, 9.8)),
                                ("Light", "lux", "lux", 100.0), ("Temp", "tmp", "temperature", 21.0)):
        g = GuardSim()
        g.tap(0, t=1); g.put(15, getattr(g, obj), attr, None)
        g.peek(25, "state", "problem"); g.at(25, lambda g=g: g.states.append(g.display.shown["low"]))
        g.put(40, getattr(g, obj), attr, ok); g.peek(50, "state", "problem")
        other = (g.acc, "acceleration", (3.0, 0, 9.8)) if name != "Bump" else (g.pir, "motion", True)
        g.put(60, *other); g.peek(61, "state"); g.go(62)
        check(g.states == [("Armed", name + " not answering"), "Check: " + name, ("Armed", "None"), ("Entry",)],
              "%s fault: named, recovers, the others guard %s" % (name, g.states))
        check(len([1 for t, d in g.where("buzz", since=15, until=40) if d[0] == 300]) == 2, "%s fault: two low beeps" % name)
    g = GuardSim()
    g.tap(0, t=1); g.put(15, g.pir, "motion", None); g.put(30, g.lux, "lux", 900.0); g.peek(32, "last_trigger"); g.go(33)
    check(g.states == [("Light",)], "light still guards during a PIR fault %s" % g.states)
    g = GuardSim()
    for t in range(10, 60, 4):                                  # single misses are normal
        g.put(t, g.pir, "motion", None); g.put(t + 1, g.pir, "motion", False)
    g.tap(0, t=1); g.peek(59, "state", "problem"); g.go(60)
    check(g.states == [("Armed", "None")], "short I2C misses are no fault %s" % g.states)

    # 7. the PIR on either bus (criterion 8)
    for bus in "AB":
        g = GuardSim("pir", pir_at=bus)
        g.peek(1, "sensors"); g.go(2)
        check(g.states == [("PIR",)], "PIR found on bus %s" % bus)

    # 8. the Display (criterion 9)
    g = GuardSim()
    snap = []
    for t in (0.5, 2.5, 10, 16, 21):
        g.at(t, lambda: snap.append(tuple(g.display.shown.get(r) for r in ("title", "big", "low"))))
    g.tap(0, t=1); g.put(15, g.pir, "motion", True); g.go(22)
    check(snap == [("Disarmed", "21.5 C", "Press to arm"), ("Leave now", "2", "Arming"), ("Armed", "21.5 C", ""),
                   ("Press to disarm", "4", "Movement"), ("Press to stop", "ALARM", "Movement")], "Display: %s" % snap)


def test_metronome():
    print("metronome")
    sim = Sim(buttons=1, knob=True, display=True, buzzer=True)
    sim.settings.v.update(bpm=120, beats=4)
    sim.tap(0, t=1.0)                                    # start
    sim.turn(7.0, 20)                                    # 140 BPM
    for tt in (10.0, 10.6, 11.2):                        # tap tempo: 0.6 s = 100 BPM
        sim.knob_tap(tt)
    sim.tap(0, t=14.0)                                   # stop
    sim.run(script("metronome.py"), seconds=16)
    clicks = [(t, d[0]) for (t, d) in sim.where("buzz") if d[0] in (1500, 1000)]
    first = [t for t, f in clicks if t < 6.5]
    gaps = [round(b - a, 2) for a, b in zip(first, first[1:])]
    check(len(first) >= 9 and all(abs(g - 0.5) < 0.02 for g in gaps), "120 BPM: steady 0.5 s clicks %s" % gaps[:6])
    check([f for t, f in clicks[:5]] == [1500, 1000, 1000, 1000, 1500], "accent on every 4th beat")
    check(sim.settings.v["bpm"] == 100, "tap tempo sets 100 BPM (got %s)" % sim.settings.v["bpm"])
    check(seen(sim, "bpm", "140"), "knob turn gives 140")
    check(sim.settings.infos["running"]() == "no", "stop works")
    late = [t for t, f in clicks if t > 14.1]
    check(not late, "no clicks after stop")


def test_dice():
    print("dice_roller")
    random.seed(3)
    sim = Sim(buttons=1, display=True, buzzer=True)
    sim.tap(0, t=1.0)
    sim.press(0, t=6.0, hold=1.3)                         # next kind: 2d6
    sim.tap(0, t=9.0)
    sim.press(0, t=14.0, hold=1.3)                        # d20
    sim.press(0, t=18.0, hold=1.3)                        # d100
    sim.press(0, t=22.0, hold=1.3)                        # coin
    sim.tap(0, t=25.0)
    sim.run(script("dice_roller.py"), seconds=30)
    check(sim.settings.v["dice"] == "coin", "hold cycles d6 > 2d6 > d20 > d100 > coin")
    check(sim.settings.infos["rolls"]() == 3, "3 rolls counted (holds do not roll): %s" % sim.settings.infos["rolls"]())
    last = sim.settings.infos["last"]()
    check(last in ("HEADS", "TAILS"), "coin result: %s" % last)
    bigs = shown(sim, "big")
    check(any(b.isdigit() and 1 <= int(b) <= 6 for b in bigs), "d6 shows 1-6")
    sm = [x for x in shown(sim, "small") if "+" in x]
    ok = True
    for x in sm:
        a, b = [int(v) for v in x.split("+")]
        ok = ok and 1 <= a <= 6 and 1 <= b <= 6
    check(sm and ok, "2d6 shows both dice: %s" % sm[-1:])
    # many d20 rolls: every natural 20 plays the fanfare, every 1 the sad tone
    random.seed(11)
    sim = Sim(buttons=1, display=True, buzzer=True)
    sim.settings.v.update(dice="d20")
    for i in range(70):
        sim.tap(0, t=1.0 + i * 4)
    sim.run(script("dice_roller.py"), seconds=1.0 + 70 * 4 + 3)
    results = [int(x) for x in shown(sim, "big") if x.isdigit()]
    check(sim.settings.infos["rolls"]() == 70, "70 rolls")
    check(20 in results and 1 in results, "both extremes occurred")
    check(any(d == 1568 for (t, d) in [(t, d[0]) for (t, d) in sim.where("buzz")]), "nat 20 fanfare played")
    check(len(sim.where("tune")) >= 2, "sad tone for a 1 (and startup)")


def test_stopwatch():
    print("stopwatch")
    sim = Sim(buttons=1, knob=True, display=True, buzzer=True)
    sim.tap(0, t=1.0)                                     # start
    sim.knob_tap(3.5)                                     # lap 1 (2.5 s)
    sim.knob_tap(6.0)                                     # lap 2 (2.5 s)
    sim.tap(0, t=8.0)                                     # stop at 7.0 s
    sim.turn(9.0, -1)                                     # look at lap 1
    sim.knob_tap(11.0)                                    # reset
    sim.run(script("stopwatch.py"), seconds=13)
    times = shown(sim, "time")
    check("07.00" in times or "07.05" in times or "06.95" in times, "stop shows ~7.00 s: %s" % times[-12:-8])
    check(sim.settings.infos["laps"]() == 0, "reset clears the laps")
    laps = [x for x in shown(sim, "lap") if x]
    check(any(x.startswith("L1 2.5") for x in laps) and any(x.startswith("L2 2.5") for x in laps), "two laps of 2.5 s shown: %s" % laps)
    check(sum(1 for x in laps if x.startswith("L1 ")) >= 2, "knob turn looks back at lap 1")
    check(times[-1] == "00.00", "reset shows 00.00")
    # formats over time
    sim = Sim(buttons=1, knob=True, display=True, buzzer=True)
    sim.tap(0, t=0.5)
    sim.run(script("stopwatch.py"), seconds=3700)
    tt = shown(sim, "time")
    check(any(x[:2] in ("58", "59") and x[2] == "." and len(x) == 5 for x in tt), "seconds format below a minute")
    check(any(x.startswith("1:0") and "." in x for x in tt), "m:ss.t format (a minute and more)")
    check(any(x == "11:40" for x in tt), "mm:ss format from 10 min")
    check(any(x.startswith("1:01:") for x in tt), "h:mm:ss format from 1 h")


def test_morse():
    print("morse_tapper")
    sim = Sim(buttons=1, display=True, buzzer=True)
    sim.settings.v.update(wpm=10)                         # unit 0.12 s
    t = 1.0
    for hold, gap in ((0.08, 0.1), (0.08, 0.1), (0.08, 0.7),       # S
                      (0.4, 0.1), (0.4, 0.1), (0.4, 0.7),          # O
                      (0.08, 0.1), (0.08, 0.1), (0.08, 0.9)):      # S
        sim.press(0, t=t, hold=hold)
        t += hold + gap
    t += 1.0
    for i in range(6):                                    # ...... = unknown
        sim.press(0, t=t + i * 0.2, hold=0.08)
    sim.press(0, t=t + 4.0, hold=1.7)                     # clear
    sim.run(script("morse_tapper.py"), seconds=t + 7)
    msgs = shown(sim, "text")
    check("SOS" in msgs, "SOS decoded: %s" % msgs[:6])
    check(any(x == "SOS " for x in msgs), "long pause adds a space")
    check(seen(sim, "code", "...") and seen(sim, "code", "......"), "dots shown while tapping")
    check(len(sim.where("tune")) >= 3, "unknown pattern = error tune, clear = ok tune")
    check(msgs[-1] == "", "hold 1.5 s clears the text")
    check(any(d[0] == 700 for (t2, d) in sim.where("buzz")), "sidetone plays")


def test_level():
    print("spirit_level")
    import math
    acc = Obj()
    acc.acceleration = (0.0, 0.0, 9.8)
    sim = Sim(buttons=1, display=True, thirdparty={"msa311": [acc]})
    tilt = math.radians(5)
    sim.at(3, lambda: setattr(acc, "acceleration", (9.8 * math.sin(tilt), 0.0, 9.8 * math.cos(tilt))))
    sim.tap(0, t=8)                                       # zero here
    sim.press(0, t=12, hold=1.3)                          # back to the board's own zero
    sim.run(script("spirit_level.py"), seconds=16)
    reads = shown(sim, "read")
    check(reads[0] == "+0.0 +0.0", "flat = +0.0 +0.0 (%s)" % reads[0])
    check("+5.0 +0.0" in reads, "5 degrees tilt shown (%s)" % sorted(set(reads))[:6])
    check(reads[reads.index("+5.0 +0.0"):].count("+0.0 +0.0") > 0, "zero button levels the reading")
    check(reads[-1] == "+5.0 +0.0", "hold goes back to the board's own zero (%s)" % reads[-1])
    cols = [d[4] for (t, d) in sim.where("disp.rect")]
    check(0x00FF00 in cols and 0xFF8000 in cols, "bubble green when level, orange when tilted")
    check(sim.settings.infos["tilt_x"]() == 5.0, "tilt info row")
    leds = [x for (t, x) in sim.where("btn0.color")]
    check(any(x[1] > 0 and x[0] == 0 for x in leds) and any(x[0] > 0 and x[1] > 0 and x[2] == 0 for x in leds), "LED green / orange")


def test_meter():
    print("light_meter")
    light = Obj()
    light.lux = 1000.0
    sim = Sim(buttons=1, knob=True, display=True, thirdparty={"veml7700": [light]})
    sim.turn(2.0, 1)                                      # aperture 5.6 -> 8
    sim.knob_tap(3.0)                                     # now ISO
    sim.turn(4.0, 1); sim.turn(4.5, 1)                    # ISO 100 -> 200 -> 400
    sim.tap(0, t=6.0)                                     # freeze
    sim.at(7.0, lambda: setattr(light, "lux", 10.0))
    sim.tap(0, t=9.0)                                     # release
    sim.at(11.0, lambda: setattr(light, "lux", None))
    sim.run(script("light_meter.py"), seconds=13)
    sh = shown(sim, "shutter")
    check(sh[0] == "1/15", "1000 lx, f/5.6, ISO 100 -> 1/15 (got %s)" % sh[0])
    check("1/8" in sh, "f/8 -> 1/8")
    check("1/30" in sh, "f/8 ISO 400 -> 1/30")
    lx = shown(sim, "lux")
    check(lx.count("1000 lx") > 5 and "10 lx" in lx, "freeze holds 1000 lx, release shows 10 lx")
    check(lx[-1] == "--", "None reading shows --")
    check(shown(sim, "ap")[-1] == "f/8" and shown(sim, "iso")[-1] == "ISO 400", "aperture and ISO shown")
    check(sim.settings.v["aperture"] == "8" and sim.settings.v["iso"] == "400", "values kept as settings")
    check(sim.settings.infos["lux"]() is None, "info survives None")



# ---------------------------------------------------------------------------------------------
# data products (brain library noknok_feeds with RECORDED real API answers, 20 Nov 2026)
# ---------------------------------------------------------------------------------------------
BRAIN = os.environ.get("NK_BRAIN") or os.path.join(POC, "..", "brain-Pico")


class Net:
    """Serves the fixtures of brain-Pico/tools/fixtures/feeds instead of the internet."""

    def __init__(self):
        self.urls, self.fail = [], None

    def __call__(self, url, timeout, max_bytes):
        self.urls.append(url)
        if self.fail:
            raise self.fail
        name = ("departures_bern" if "stationboard" in url else "geocode_bern" if "geocoding" in url
                else "weather_bern" if "open-meteo.com/v1/forecast" in url else "power_ch" if "energy-charts" in url else None)
        if name is None:
            raise OSError("no route " + url)
        with open(os.path.join(BRAIN, "tools", "fixtures", "feeds", name + ".json"), "rb") as f:
            return f.read()


def feeds_lib():
    sys.path.insert(0, os.path.join(BRAIN, "software"))
    import noknok_feeds as nf
    # On the brain noknok_feeds asks noknok.clock() for zones / summer time / "clock set?".
    # Imported here (outside a sim) it found no noknok and fell back to its own copy: point it
    # at the sim's REAL noknok.Clock instead, so the tests run the code the brain runs (DEV-297).
    nf._clock = fakebrain.shared_clock if fakebrain.RealClock else None
    net = Net()
    nf._http[0] = net
    nf._geo_cache.clear()
    return nf, net


def test_bus():
    print("bus_stop_board")

    def cells(sim, i):
        """Every (line, destination, minutes) row-i state drawn, in order (empty rows left out)."""
        ls, ts, ms = (shown(sim, "%s%d" % (k, i)) for k in "ltm")
        return [x for x in zip(ls, ts, ms) if any(x)]

    nf, net = feeds_lib()
    sim = Sim(buttons=1, display=True, epoch0=1795159500 - 300)           # first departure in 5 minutes
    sim.settings.v.update(walk_min=3, refresh_s=20)
    sim.at(10, lambda: sim.settings.app_sets(walk_min=4))
    sim.run(script("bus_stop_board.py"), seconds=14)
    check([x for x in shown(sim, "msg") if x][:1] == ["loading..."], "first screen before the (slow) first fetch: loading...")
    r0 = cells(sim, 0)
    check(r0 and r0[0][0] == "9" and r0[-1][2] == "5'", "first row: line 9 in 5 minutes: %r" % (r0[-1:],))
    check(sim.display.colors["m0"] == 0xFFD000, "walk 4 min: 5 minutes is 'hurry' (yellow)")
    check(shown(sim, "head")[-1] == "Bern, Bahnhof" and shown(sim, "clock")[-1] == "08:20", "stop name and local clock %s" % shown(sim, "clock")[-1:])
    check(all(not x.lower().startswith("bern,") for i in range(3) for x in shown(sim, "t%d" % i)), "destinations drop the stop's own city")
    check(sim.display.native_text is False, "crisp 8x16 font drawn 1:1 (native_text off)")
    reg = sim.display.regions_
    check(all(r["x"] >= 5 and r["y"] >= 5 and r["x"] + r["w"] <= 155 and r["y"] + r["h"] <= 75 for r in reg.values()),
          "every region inside the 5 px safe area (rounded corners)")
    check(all(r["size"] == 16 for r in reg.values()), "one text size, 16 (no scaled 12 px text)")
    check(not any("r%d" % i in reg for i in range(4)) and "l3" not in reg, "3 rows, no 4th")
    check(sim.settings.infos["stop_found"]() == "Bern, Bahnhof" and sim.settings.infos["next_min"]() is not None, "info rows")
    check(sim.settings.infos["source"]().startswith("transport.opendata.ch"), "attribution info row")
    check(any("limit=15" in u for u in net.urls) and len(net.urls) <= 2, "one request per refresh (%d in 14 s)" % len(net.urls))
    if sim.clock:
        check(sim.clock._net_at is not None, "noknok_feeds used c.clock (fetch held the NTP re-sync off)")
    # green with time to spare
    nf, net = feeds_lib()
    sim = Sim(buttons=1, display=True, epoch0=1795159500 - 300)
    sim.settings.v.update(walk_min=2)
    sim.run(script("bus_stop_board.py"), seconds=4)
    check(sim.display.colors["m0"] == 0x30FF60, "walk 2 min: 5 minutes is green")
    # old saved setting rows=4 is clamped to the 3 rows that fit
    nf, net = feeds_lib()
    sim = Sim(buttons=1, display=True, epoch0=1795159500 - 300)
    sim.settings.v.update(rows=4)
    sim.run(script("bus_stop_board.py"), seconds=4)
    check(cells(sim, 2), "rows=4 (saved before 1.1.0) shows 3 rows, no crash")
    # line filter
    nf, net = feeds_lib()
    sim = Sim(buttons=1, display=True, epoch0=1795159500 - 300)
    sim.settings.v.update(line="9")
    sim.run(script("bus_stop_board.py"), seconds=4)
    lines = [x for i in range(3) for x in shown(sim, "l%d" % i) if x]
    check(lines and all(x == "9" for x in lines), "line filter 9: %s" % lines[:3])
    # two stops: the button switches
    nf, net = feeds_lib()
    sim = Sim(buttons=1, display=True, epoch0=1795159500 - 300)
    sim.settings.v.update(stop2="Zürich, Bellevue")
    sim.tap(0, t=5)
    sim.run(script("bus_stop_board.py"), seconds=9)
    check(any("Z%C3%BCrich%2C%20Bellevue" in u for u in net.urls), "button switches to the second stop (request for it)")
    # offline: the last board stays, greyed, with a stale status
    nf, net = feeds_lib()
    sim = Sim(buttons=1, display=True, epoch0=1795159500 - 300)
    sim.settings.v.update(refresh_s=20)
    sim.at(10, lambda: setattr(net, "fail", OSError(110)))
    sim.run(script("bus_stop_board.py"), seconds=50)
    check(sim.display.colors["head"] == 0x707070 and sim.display.colors["t0"] == 0x707070, "offline: board kept, greyed")
    check(sim.settings.infos["status"]().startswith("stale"), "status says stale: %s" % sim.settings.infos["status"]())
    # clock not set
    nf, net = feeds_lib()
    sim = Sim(buttons=1, display=True, epoch0=100)
    sim.run(script("bus_stop_board.py"), seconds=4)
    check(shown(sim, "clock")[-1] == "--:--" and shown(sim, "m0")[-1] == "--", "no clock (NTP missing): minutes shown as --")
    # nothing yet + error
    nf, net = feeds_lib()
    net.fail = OSError(101)
    sim = Sim(buttons=1, display=True, epoch0=1795159500)
    sim.run(script("bus_stop_board.py"), seconds=5)
    check(shown(sim, "msg")[-1].startswith("no data"), "first fetch fails: 'no data' line, no crash")


def test_weather():
    print("weather_board")
    nf, net = feeds_lib()
    sim = Sim(buttons=1, display=True, epoch0=1795159500)
    sim.tap(0, t=5)
    sim.at(12, lambda: sim.settings.app_sets(place="Lugano"))
    sim.run(script("weather_board.py"), seconds=16)
    check("7" in shown(sim, "temp") and "C" in shown(sim, "unit"), "temperature 7 C (real answer 7.4)")
    check(any(x.startswith("Light rain") for x in shown(sim, "sky")), "weather in words: %s" % [x for x in shown(sim, "sky")][:2])
    check(any(x.startswith("next 12 h") for x in shown(sim, "head")), "page 2 header %s" % shown(sim, "head")[-1:])
    bars = [d for (t, d) in sim.where("disp.rect", 5, 11.9) if d[2] == 11]
    check(len(bars) == 12, "12 hourly bars drawn (%d)" % len(bars))
    check(any("name=Lugano" in u for u in net.urls) and any("latitude=" in u for u in net.urls), "new place is looked up and fetched")
    cols = [x for (t, x) in sim.where("btn0.color")]
    check(any(x[0] == 0 and x[2] > x[1] > 0 for x in cols), "LED blue for rain")
    check(sim.settings.infos["source"]() == "Weather data by Open-Meteo.com", "attribution info row")
    check(all(len(x) <= 26 for r in ("head", "sky") for x in shown(sim, r)), "text fits")
    nf, net = feeds_lib()
    net.fail = OSError(101)
    sim = Sim(buttons=1, display=True, epoch0=1795159500)
    sim.run(script("weather_board.py"), seconds=5)
    check(shown(sim, "sky")[-1].startswith("no data"), "offline at start: 'no data', no crash")


def test_power():
    print("power_price_board")
    import datetime
    t0 = int(datetime.datetime(2026, 11, 20, 7, 25, tzinfo=datetime.timezone.utc).timestamp())
    nf, net = feeds_lib()
    sim = Sim(buttons=1, display=True, epoch0=t0)
    sim.tap(0, t=5)
    sim.at(12, lambda: sim.settings.app_sets(zone="DE-LU"))
    sim.run(script("power_price_board.py"), seconds=16)
    big = [x for x in shown(sim, "big") if x not in ("--", "")]
    check(big and big[0] == "25.9", "price now 25.9 ct/kWh (real answer): %s" % big[:1])
    lv = [x for x in shown(sim, "level") if x.split()[0] in ("CHEAP", "OK", "PRICEY")]
    check(lv and "best 2h:" in lv[0], "level word and cheapest 2 h window: %s" % lv[:1])
    check(sim.settings.infos["level"]() in ("CHEAP", "OK", "PRICEY") and sim.settings.infos["price_now"]() == 25.93, "info rows")
    bars = [d for (t, d) in sim.where("disp.rect", 5, 11.9) if d[2] <= 12 and d[3] >= 3]
    check(len(bars) == 16, "16 hourly bars from now to the end of the known prices (%d)" % len(bars))
    check(any(d[4] == 0xFFFFFF for (t, d) in sim.where("disp.rect", 5)), "current hour bar is white")
    check(any("bzn=DE-LU" in u for u in net.urls) and any("start=2026-11-20&end=2026-11-21" in u for u in net.urls), "zone change refetches; request uses local dates")
    check(all(len(x) <= 26 for r in ("head", "level") for x in shown(sim, r)), "text fits")
    check(sim.settings.infos["source"]() == "energy-charts.info (CC BY 4.0)", "attribution info row")
    # no clock: the product says so instead of guessing
    nf, net = feeds_lib()
    sim = Sim(buttons=1, display=True, epoch0=100)
    sim.run(script("power_price_board.py"), seconds=5)
    check(shown(sim, "level")[-1].startswith("no data: no clock"), "no clock: 'no data: no clock'")


# ---------------------------------------------------------------------------------------------
# Smart Alarm Maxi: the first product on c.clock (noknok.py 1.40, DEV-296). The sim's c.clock
# is the REAL noknok.Clock code, so these checks pin the zone / summer-time rules too.
# ---------------------------------------------------------------------------------------------
def alarm_sim(epoch0, **settings):
    sim = Sim(buttons=1, knob=True, display=True, buzzer=True, leds16=True, epoch0=epoch0)
    sim.settings.v.update(settings)
    return sim


def test_alarm():
    print("smart_alarm_maxi")
    COVERED.add("smart_alarm_maxi.py")      # the catalog's product.py is a 1-line stub importing this core
    # 1 Jul 2026 04:59 UTC = 06:59 summer time in "cet": the wake-up light runs, 07:00 rings
    sim = alarm_sim(1782881940, alarm_armed="1", alarm1_time="07:00", sunrise_minutes=15)
    sim.tap(0, t=62)                                      # press while ringing = snooze
    sim.run(script("smart_alarm_core.py"), seconds=66)
    clock = shown(sim, "clock")
    check(clock[:1] == ["06:59"] and "07:00" in clock, "summer time cet: 04:59 UTC shows 06:59, then 07:00: %s" % clock)
    check(seen(sim, "info", "Good morning"), "wake-up light before the alarm")
    check(seen(sim, "info", "ALARM! snooze"), "alarm 1 rings at 07:00")
    check(any(t >= 60 for (t, d) in sim.where("buzz")), "the alarm tone plays")
    check(any(x in ("Snooze 5:00", "Snooze 4:59") for x in shown(sim, "info")), "press = snooze 5 min: %s" % shown(sim, "info")[-1:])
    check(seen(sim, "bell", "icon:bell") and seen(sim, "armed", "1"), "bell + '1' while alarm 1 is armed")
    # summer time starts 29 Mar 2026 01:00 UTC: 01:59 -> 03:00 local
    sim = alarm_sim(1774745940)
    sim.run(script("smart_alarm_core.py"), seconds=65)
    check(shown(sim, "clock")[:1] == ["01:59"] and "03:00" in shown(sim, "clock"), "summer time switch: 01:59 -> 03:00 (%s)" % shown(sim, "clock"))
    # winter, other zones: 6 Dec 2026 12:00 UTC
    for zone, want in (("cet", "13:00"), ("us_e", "07:00"), ("uk", "12:00"), ("jp", "21:00")):
        sim = alarm_sim(1796558400, timezone=zone)
        sim.run(script("smart_alarm_core.py"), seconds=2)
        check(shown(sim, "clock")[-1:] == [want], "zone %s: 12:00 UTC is %s (%s)" % (zone, want, shown(sim, "clock")[-1:]))
    check(sim.clock.offset(1796558400, "jp") == 9 * 3600, "c.clock is the real noknok.Clock (jp +9 h)")
    # button: one press arms alarm 1 (after the double-press window)
    sim = alarm_sim(1796558400)
    sim.tap(0, t=1.0)
    sim.run(script("smart_alarm_core.py"), seconds=2.5)
    check(sim.settings.v["alarm_armed"] == "1" and seen(sim, "info", "Alarm 1 on"), "one press arms alarm 1")
    # double press = sundown
    sim = alarm_sim(1796558400)
    sim.tap(0, t=1.0); sim.tap(0, t=1.2)
    sim.run(script("smart_alarm_core.py"), seconds=3)
    check(any(x.startswith("Sundown") for x in shown(sim, "info")), "double press starts the sundown")
    # no NTP yet: no time, alarms wait
    sim = alarm_sim(100, alarm_armed="both")
    row = []
    sim.at(1.5, lambda: row.append(sim.settings.infos["clock"]()))    # read it while the fake clock runs
    sim.run(script("smart_alarm_core.py"), seconds=2)
    check(shown(sim, "clock")[-1:] == ["--:--"] and seen(sim, "info", "No WiFi"), "no clock: --:-- and 'No WiFi'")
    check(row == ["not set - no WiFi"], "info row says the clock is not set: %s" % row)
    # portrait: hours and minutes on two lines
    sim = alarm_sim(1796558400, rotation="90")
    sim.run(script("smart_alarm_core.py"), seconds=2)
    check(shown(sim, "clock_h")[-1:] == ["13"] and shown(sim, "clock_m")[-1:] == ["00"], "portrait layout: 13 / 00")
    # DEV-370: no internet, time set by hand in the menu "Clock" -> amber digits, alarm rings
    sim = alarm_sim(100, ntp=False, alarm_armed="1", alarm1_time="07:00", sunrise_minutes=15)
    sim.knob_tap(1.0, hold=2.3)                           # hold 2 s = menu
    sim.turn(4.0, 6)                                      # Timer -> ... -> Clock
    sim.knob_tap(5.0)                                     # open "Set time" (12:00, no time yet)
    sim.turn(6.0, -50)                                    # fast turn: 10-min steps -> 03:40
    sim.turn(7.0, 2)                                      # slow turn: 1-min steps -> 03:42
    sim.knob_tap(8.0)                                     # OK
    sim.run(script("smart_alarm_core.py"), seconds=10)
    check(seen(sim, "m_value", "Clock") and seen(sim, "m_title", "Set time") and seen(sim, "m_value", "12:00"),
          "menu Clock opens 'Set time' at 12:00 without a time")
    check(seen(sim, "m_value", "03:42"), "turn sets 03:42: %s" % shown(sim, "m_value")[-3:])
    check(shown(sim, "clock")[-1:] == ["03:42"] and sim.clock.source == "manual", "home shows 03:42, source manual")
    check(sim.display.colors.get("clock") == 0xFFA000, "hand-set time in amber")
    check(seen(sim, "info", "Time set"), "info line confirms 'Time set'")
    # DEV-485: every tone in the menu shows its name (the brain has no str.capitalize; the validator refuses it)
    sim = alarm_sim(1796558400)
    sim.knob_tap(1.0, hold=2.3)
    sim.turn(4.0, 3)                                      # Timer -> Alarm 1 -> Alarm 2 -> Tone
    sim.knob_tap(5.0)
    for i in range(6):
        sim.turn(6.0 + 2 * i, 1)
    sim.run(script("smart_alarm_core.py"), seconds=19)
    check(all(seen(sim, "m_value", n) for n in ("Classic", "Gentle", "Mozart", "Chiptune", "Birds", "Sunrise")),
          "menu Tone names all six tones: %s" % shown(sim, "m_value"))
    # app path: clock.set equivalent, then the alarm still rings on a manual time
    sim = alarm_sim(100, ntp=False, alarm_armed="1", alarm1_time="07:00", sunrise_minutes=1)
    row = []
    sim.at(0.5, lambda: sim.clock.set_manual(1796536740))  # 6 Dec 2026 05:59 UTC = 06:59 cet
    sim.at(1.5, lambda: row.append(sim.settings.infos["clock"]()))
    sim.run(script("smart_alarm_core.py"), seconds=70)
    check(seen(sim, "info", "ALARM! snooze"), "alarm rings on a hand-set time")
    check(row == ["06:59 (set by hand)"], "app info row marks the hand-set time: %s" % row)
    # with internet time a set by hand is ACCEPTED as an offset (Christopher 11 Dec 2026: some
    # set their clock ahead on purpose): 1 min ahead -> 13:01 amber; back to internet time -> white
    sim = alarm_sim(1796558400)                           # 13:00 cet, synced
    row = []
    sim.knob_tap(1.0, hold=2.3)
    sim.turn(4.0, 6)
    sim.knob_tap(5.0)
    sim.turn(6.0, 1)
    sim.knob_tap(7.0)
    sim.at(9.0, lambda: row.append(sim.settings.infos["clock"]()))
    sim.at(9.5, lambda: row.append(sim.display.colors.get("clock")))
    sim.at(10.0, lambda: sim.clock.set_internet())
    sim.run(script("smart_alarm_core.py"), seconds=12)
    check(seen(sim, "info", "Time set") and seen(sim, "clock", "13:01"), "internet time: menu +1 min accepted, shows 13:01")
    check(sim.clock.user_offset == 0 and row == ["13:01 (set by hand, +1 min)", 0xFFA000],
          "kept as +1 min offset, amber, info row says so: %r" % row)
    check(shown(sim, "clock")[-1:] == ["13:00"] and sim.display.colors.get("clock") == 0xFFFFFF
          and sim.clock.source == "ntp", "'Use internet time': back to 13:00, white")


# ---------------------------------------------------------------------------------------------
# The products published before the test rule (DEV-297 follow-up, 6 Dec 2026)
# ---------------------------------------------------------------------------------------------
def on_log(sim, fn):
    """Call fn(t, kind, detail) for every log entry as it happens (to react to what the product does)."""
    class L(list):
        def append(self, x):
            list.append(self, x)
            fn(*x)
    sim.log = L()


def btn_colors(sim, i):
    return [d for (t, d) in sim.where("btn%d.color" % i)]


def test_button_light():
    print("button_light")
    sim = Sim(buttons=1, buzzer=True)
    sim.tap(0, t=1.0)                                     # off
    sim.tap(0, t=2.0)                                     # on again
    sim.at(3.0, lambda: sim.settings.app_sets(color="#FF0000", brightness=255))
    sim.at(4.0, lambda: sim.settings.app_sets(color="nonsense", brightness=255))
    sim.run(script("button_light.py"), seconds=5)
    cols = btn_colors(sim, 0)
    check(sim.where("buzz")[:1] == [(0.0, (660, 80, 40))], "beeps once at start")
    check(cols[0] == (0, 40, 10), "default #00FF40 at brightness 40: %s" % (cols[:1],))
    check([d for (t, d) in sim.where("btn0.color", 0.9, 1.5)] == [(0, 0, 0)], "press switches the LED off")
    check(sim.where("btn0.color", 1.9, 2.5)[-1][1] == (0, 40, 10), "next press switches it on again")
    check(sim.where("btn0.color", 2.9, 3.5)[-1][1] == (255, 0, 0), "app colour and brightness repaint the LED")
    check(cols[-1] == (0, 255, 64), "a broken colour from the app falls back to green: %s" % (cols[-1],))
    check(sim.settings.v["on"] is True, "on is a setting the app sees")
    sim = Sim(buzzer=True)                                # no LED Button: runs, no crash
    sim.run(script("button_light.py"), seconds=1)
    check(sim.where("buzz") != [], "runs without an LED Button")


MOLE, HIT, MISS = (255, 90, 0), (0, 255, 0), (120, 0, 0)


def mole_sim(buttons=4, whack=True, react=0.2, knob=True):
    """Whack-a-Mole with a player who presses every mole `react` s after it lights up."""
    sim = Sim(buttons=buttons, knob=knob, buzzer=True)
    lit = {"max": 0}

    def watch(t, kind, d):
        if kind.startswith("btn") and kind.endswith(".color"):
            if d == MOLE and whack:
                sim.tap(int(kind[3:-6]), t=t + react)
            lit["max"] = max(lit["max"], sum(1 for b in sim.buttons if b.color != (0, 0, 0)))
    on_log(sim, watch)
    return sim, lit


def test_whack():
    print("whack_a_mole")
    random.seed(5)
    sim, lit = mole_sim()
    sim.turn(1.0, 2)                                      # level 2 -> 4
    sim.knob_tap(2.0)                                     # start
    sim.run(script("whack_a_mole.py"), seconds=40)
    check([c for c in btn_colors(sim, 0) if c != (0, 0, 0)][:1] == [(0, 70, 70)], "menu: one LED shows level 2 (cyan)")
    check((110, 60, 0) in btn_colors(sim, 0), "knob turn +2 = level 4 (amber)")
    moles = [(t, d) for k in range(4) for (t, d) in sim.where("btn%d.color" % k) if d == MOLE]
    hits = [(t, d) for k in range(4) for (t, d) in sim.where("btn%d.color" % k) if d == HIT and t < 33]
    misses = [(t, d) for k in range(4) for (t, d) in sim.where("btn%d.color" % k) if d == MISS]
    check(len(moles) > 20, "moles keep coming for 30 s (%d)" % len(moles))
    end = max(t for t, d in moles)
    check(len(hits) + len(misses) == len(moles) and all(t > end for t, d in misses),
          "every whack within 0.2 s is a hit; only a mole cut off by the end of the round escapes "
          "(%d hits, %d misses)" % (len(hits), len(misses)))
    check(min(t for t, d in moles) > 2.4 and max(t for t, d in moles) < 2.6 + 30, "the round lasts 30 s")
    check(len(set(k for k in range(4) if any(d == MOLE for (t, d) in sim.where("btn%d.color" % k)))) == 4,
          "moles rise on every button")
    blips = [d[0] for (t, d) in sim.where("buzz")]
    check(len(blips) == len(hits) and blips[:3] == [400, 440, 480], "score reveal: one rising blip per point")
    check(lit["max"] == 1, "never more than ONE LED lit (power rule)")
    # nobody whacks: every mole gets away; level 2 moles stay up 1.15 s
    sim, lit = mole_sim(whack=False)
    sim.knob_tap(1.0)
    sim.run(script("whack_a_mole.py"), seconds=34)
    ups = [t for k in range(4) for (t, d) in sim.where("btn%d.color" % k) if d == MOLE]
    gone = [t for k in range(4) for (t, d) in sim.where("btn%d.color" % k) if d == MISS]
    check(ups and len(gone) >= len(ups) - 1 and not sim.where("buzz"), "no whack = misses, score 0, no blips")
    check(abs((min(gone) - min(ups)) - 1.15) < 0.05, "level 2 mole stays up 1.15 s (%.2f)" % (min(gone) - min(ups)))
    # a press before the mole rose does not count
    sim, lit = mole_sim(whack=False)
    sim.knob_tap(1.0)
    for k in range(4):
        sim.tap(k, t=1.3)                                 # during the start chime, before the first mole
    sim.run(script("whack_a_mole.py"), seconds=4)
    check(not any(d == HIT for k in range(4) for (t, d) in sim.where("btn%d.color" % k)), "early presses are drained")
    # no knob: any button starts at level 2
    sim, lit = mole_sim(buttons=2, knob=False)
    sim.tap(1, t=1.0)
    sim.run(script("whack_a_mole.py"), seconds=5)
    check(any(d == MOLE for k in range(2) for (t, d) in sim.where("btn%d.color" % k)), "no knob: a button press starts")
    # knob held 5 s in the menu = the standard factory reset
    sim, lit = mole_sim()
    sim.knob_tap(1.0, hold=6.0)
    sim.run(script("whack_a_mole.py"), seconds=10)
    check(sim.where("reset.warn") and sim.where("reset.wipe")[0][0] >= 6.0, "knob held 5 s: warning at 3 s, reset at 5 s")
    check(not any(d == MOLE for (t, d) in sim.where("btn0.color")), "a reset hold does not start a round")
    # fewer than 2 LED Buttons: a clear message instead of a game
    try:
        Sim(buttons=1).run(script("whack_a_mole.py"), seconds=1)
        check(False, "one LED Button must stop the game")
    except SystemExit as e:
        check("at least 2 LED Buttons" in str(e), "one LED Button: '%s'" % e)


WARM = (255, 175, 95)


def test_lamp_mini():
    print("smart_lamp_mini (noknok LEDs 8x)")
    sim = Sim(buttons=1, leds=True)
    for t in (1, 2, 3, 4):                                # 120 -> 180 -> 255 -> off -> 20
        sim.tap(0, t=t)
    sim.press(0, t=5.0, hold=1.3)                         # hold = next colour, at the 1 s mark
    sim.at(7.0, lambda: sim.settings.app_sets(color="#123456", brightness=100))
    sim.press(0, t=8.0, hold=1.3)                         # free colour -> warm white first
    sim.tap(0, t=10.0)                                    # off-grid 100 -> next level 120
    sim.run(script("smart_lamp_mini.py"), seconds=11)
    bri = [d for (t, d) in sim.where("leds.bri")]
    check(bri[:4] == [120, 180, 255, 20], "short press: 120 > 180 > 255 > off > 20 (%s)" % bri[:4])
    check(sim.where("leds", 3.4, 3.9)[-1][1][0] == (0, 0, 0) and sim.where("btn0.color", 3.4, 3.9)[-1][1] == (0, 0, 0),
          "off: LEDs dark, status LED dark")
    check(sim.where("leds")[0][1] == (WARM,) * 8, "starts warm white on all 8 LEDs")
    step = sim.where("leds", 5.5, 6.5)
    check(step and abs(step[0][0] - 6.0) < 0.1 and step[0][1][0] == (255, 0, 0),
          "hold: next colour (red, first hue after warm white) at the 1 s mark, while still held")
    check(btn_colors(sim, 0)[-1] == WARM, "status LED glows the lamp colour")
    check(sim.where("leds", 8.9, 9.5)[0][1][0] == WARM, "a free app colour steps to warm white first")
    check(sim.settings.v["brightness"] == 120 and sim.settings.v["on"], "off-grid 100 steps to 120")
    # v1.3.0: the button LED is lit only while pressed + 3 s after
    sim = Sim(buttons=1, leds=True)
    sim.tap(0, t=2.0)                                     # 120 -> 180
    sim.at(8.0, lambda: sim.settings.app_sets(color="#00FF00", brightness=200))   # app change
    sim.run(script("smart_lamp_mini.py"), seconds=11)
    bc = sim.where("btn0.color")
    check(bc and bc[0][1] == (0, 0, 0) and bc[0][0] < 0.5, "button LED starts dark")
    check(sim.where("btn0.color", 1.9, 2.4) and sim.where("btn0.color", 1.9, 2.4)[0][1] == WARM,
          "press lights the button LED in the lamp colour")
    check(sim.where("btn0.color", 5.4, 6.5)[-1][1] == (0, 0, 0), "dark 3 s after the change (single press acts 0.4 s after the release)")
    check(not sim.where("btn0.color", 7.5, 11.0), "an app change does not light the button LED")
    # inside the window a step repaints the lit LED with the new colour
    sim = Sim(buttons=1, leds=True)
    sim.press(0, t=1.0, hold=1.3)                         # colour step: red
    sim.run(script("smart_lamp_mini.py"), seconds=6)
    check(sim.where("btn0.color", 1.9, 2.6)[-1][1] == (255, 0, 0), "colour step: button LED shows the new colour")
    check(sim.where("btn0.color", 5.0, 6.0)[-1][1] == (0, 0, 0), "dark again 3 s after the release")
    # a hold while off does nothing
    sim = Sim(buttons=1, leds=True)
    sim.settings.v.update(on=False)
    sim.press(0, t=1.0, hold=1.3)
    sim.run(script("smart_lamp_mini.py"), seconds=3)
    check(sim.settings.v["color"] == "#FFAF5F" and sim.settings.v["on"] is False, "hold while off: no colour step")
    try:
        Sim(buttons=1).run(script("smart_lamp_mini.py"), seconds=1)
        check(False, "no LEDs module must stop the product")
    except SystemExit:
        check(True, "no LEDs module: stops with a message")
    # v1.1.0: a noknok LEDs 16x alone runs the lamp (before, it parked the product)
    sim = Sim(buttons=1, leds16=True)
    sim.tap(0, t=1.0)                                     # 120 -> 180
    sim.run(script("smart_lamp_mini.py"), seconds=3)
    frames = sim.where("leds16")
    check(frames and frames[0][1] == ((255, 175, 95, 0),) * 16,
          "LEDs 16x alone: warm white on all 16 LEDs, white die off")
    check([d for (t, d) in sim.where("leds16.bri")][:2] == [120, 180],
          "LEDs 16x: starts at 120, short press steps brightness to 180")


def test_lamp_mini_sundown():
    print("smart_lamp_mini sundown (double click, noknok LEDs 16x)")
    script_mini = script("smart_lamp_mini.py")

    # double click on: 5 flashes, then the module fades from the stored colour/brightness
    sim = Sim(buttons=1, leds16=True)
    sim.tap(0, t=1.0)
    sim.tap(0, t=1.25)                                    # 2nd click inside 0.4 s
    sim.run(script_mini, seconds=4)
    fr = sim.where("leds16", 1.3, 3.9)
    lit = [x for x in fr if x[1][0] != (0, 0, 0, 0)]
    check(len(lit) == 5, "double click: 5 flashes on the LEDs 16x (%d)" % len(lit))
    pre = sim.where("leds16.preset")
    check(pre and pre[-1][1] == (6, 30, 255, 175, 95, 0), "sundown: SUNDOWN preset, 30 min default, lamp colour: %s" % (pre[-1:],))
    check(sim.settings.v["mode"] == "sundown" and sim.settings.v["on"] is True, "mode = sundown, lamp on")
    check(sim.settings.v["brightness"] == 120 and sim.settings.v["color"] == "#FFAF5F",
          "brightness and colour untouched (a double click is not two brightness steps)")
    check(sim.where("leds16.bri")[-1][1] == 120, "fade starts at the last set brightness")

    # double click again: back to the steady light, 5 flashes
    sim = Sim(buttons=1, leds16=True)
    sim.tap(0, t=1.0); sim.tap(0, t=1.25)
    sim.tap(0, t=6.0); sim.tap(0, t=6.25)
    sim.run(script_mini, seconds=9)
    lit = [x for x in sim.where("leds16", 6.3, 8.9) if x[1][0] != (0, 0, 0, 0)]
    check(sim.settings.v["mode"] == "light", "2nd double click: mode back to light")
    check(len(lit) == 5 + 1, "2nd double click: 5 flashes, then the steady light (%d lit frames)" % len(lit))
    check(sim.where("leds16")[-1][1][0] == (255, 175, 95, 0), "steady warm light again at the stored colour")

    # from OFF: the lamp comes on at the last set brightness and colour
    sim = Sim(buttons=1, leds16=True)
    sim.settings.v.update(on=False, brightness=180, color="#00FF00")
    sim.tap(0, t=1.0); sim.tap(0, t=1.25)
    sim.run(script_mini, seconds=4)
    pre = sim.where("leds16.preset")
    check(sim.settings.v["on"] is True and pre and pre[-1][1] == (6, 30, 0, 255, 0, 0) and
          sim.where("leds16.bri")[-1][1] == 180, "from off: fade starts at the last colour and brightness")

    # length from the app
    sim = Sim(buttons=1, leds16=True)
    sim.settings.v.update(sundown_minutes=45)
    sim.tap(0, t=1.0); sim.tap(0, t=1.25)
    sim.run(script_mini, seconds=4)
    check(sim.where("leds16.preset")[-1][1][1] == 45, "sundown_minutes from the app (45)")

    # a short press / hold ends sundown and acts normally
    sim = Sim(buttons=1, leds16=True)
    sim.tap(0, t=1.0); sim.tap(0, t=1.25)
    sim.tap(0, t=6.0)
    sim.run(script_mini, seconds=8)
    check(sim.settings.v["mode"] == "light" and sim.settings.v["brightness"] == 180,
          "short press during sundown: ends it and steps the brightness")

    # the fade reached off: settings follow, colour and brightness stay as set
    sim = Sim(buttons=1, leds16=True)
    sim.settings.v.update(sundown_minutes=1)
    sim.tap(0, t=1.0); sim.tap(0, t=1.25)
    sim.run(script_mini, seconds=75)
    v = sim.settings.v
    check(v["mode"] == "light" and v["on"] is False and v["brightness"] == 120 and v["color"] == "#FFAF5F",
          "after the fade: off, mode light, brightness and colour as last set")

    # a power cycle during sundown does not restart the fade
    sim = Sim(buttons=1, leds16=True)
    sim.settings.v.update(mode="sundown")
    sim.run(script_mini, seconds=2)
    check(sim.settings.v["mode"] == "light" and not sim.where("leds16.preset"),
          "boot with mode=sundown: starts in light mode, no fade")

    # the app starts / stops sundown by the mode setting
    sim = Sim(buttons=1, leds16=True)
    sim.at(2.0, lambda: sim.settings.app_sets(mode="sundown"))
    sim.run(script_mini, seconds=4)
    check(sim.where("leds16.preset") and sim.where("leds16.preset")[-1][1][:2] == (6, 30), "app sets mode sundown: the fade starts")

    # click + hold: the click still steps the brightness, the hold the colour
    sim = Sim(buttons=1, leds16=True)
    sim.tap(0, t=1.0)
    sim.press(0, t=1.3, hold=1.3)
    sim.run(script_mini, seconds=4)
    check(sim.settings.v["brightness"] == 180 and sim.settings.v["color"] == "#FF0000",
          "click then hold: brightness step + colour step, no sundown")
    check(sim.settings.v["mode"] == "light", "click then hold does not start sundown")

def test_lamp_midi():
    print("smart_lamp (Midi, noknok LEDs 8x)")
    sim = Sim(buttons=1, knob=True, buzzer=True, leds=True)
    sim.settings.v.update(sundown_minutes=1)
    sim.tap(0, t=1.0)                                     # 120 -> 180, click
    sim.turn(2.0, 1)                                      # warm -> soft white
    sim.turn(3.0, -1)                                     # back to warm
    sim.turn(4.0, 5)
    sim.knob_tap(5.0)                                     # tap = warm white
    sim.press(0, t=6.0, hold=1.3)                         # hold = sundown mode
    sim.run(script("smart_lamp.py"), seconds=70)
    check(sim.where("buzz", 0.9, 1.2) == [(1.02, (1000, 40, 60))] or
          [d for (t, d) in sim.where("buzz", 0.9, 1.3)] == [(1000, 40, 60)], "brightness step clicks")
    cols = [d[0] for (t, d) in sim.where("leds", 1.9, 5.5)]
    check(cols[:2] == [(255, 205, 150), WARM], "knob turns step the colour palette both ways")
    check(cols[-1] == WARM and sim.where("leds", 4.9, 5.5)[-1][1][0] == WARM, "knob tap = warm white")
    tones = [d[0] for (t, d) in sim.where("buzz", 6.9, 8)]
    check(tones == [660, 523, 392], "hold: good-night motif %s" % tones)
    pre = sim.where("leds.preset")
    check(pre and pre[0][1] == (6, 1, 255, 175, 95), "sundown mode: SUNDOWN preset, 1 min, lamp colour: %s" % (pre[:1],))
    lv = [d for (t, d) in sim.where("btn0.color", 7.6, 12.5)]
    check(len(lv) > 20 and lv[0][0] > lv[10][0], "status LED breathes for 5 s after the toggle")
    check(sim.settings.v["mode"] == "sundown", "mode setting = sundown")
    check(sim.settings.v["on"] is False and sim.where("leds")[-1][1][0] == (0, 0, 0),
          "after sundown_minutes the lamp is off and the app agrees")
    # after the fade a press starts a fresh one at level 1; hold back to light mode
    sim = Sim(buttons=1, knob=True, buzzer=True, leds=True)
    sim.settings.v.update(mode="sundown", on=False)
    sim.turn(1.0, 3)                                      # ignored while off
    sim.tap(0, t=2.0)
    sim.press(0, t=4.0, hold=1.3)
    sim.run(script("smart_lamp.py"), seconds=6)
    check(sim.settings.v["color"] == "#FFAF5F", "knob turns are ignored while off")
    check(sim.where("leds.bri", 1.9, 2.5)[0][1] == 20 and sim.where("leds.preset", 1.9, 2.5),
          "press while off: level 1 and the fade starts")
    check(sim.settings.v["mode"] == "light" and sim.where("buzz", 4.9, 5.5)[0][1] == (880, 120, 70),
          "hold: back to light mode, single note")
    check(sim.where("leds", 4.9, 5.5)[-1][1][0] == WARM, "light mode: constant light again")
    # last brightness step = off, with the lower tone
    sim = Sim(buttons=1, knob=True, buzzer=True, leds=True)
    sim.settings.v.update(brightness=255)
    sim.tap(0, t=1.0)
    sim.run(script("smart_lamp.py"), seconds=2)
    check(sim.settings.v["on"] is False and sim.where("buzz")[-1][1] == (440, 120, 70), "255 -> off, lower tone")


def test_lamp16():
    print("multicolor_lamp_16x")
    sim = Sim(leds16=True)
    ring = sim.leds16
    rows = {}

    def info(t, *changes, **status):
        def f():
            if changes:
                sim.settings.app_sets(**changes[0])
            if status:
                ring.status_ = None if status.get("gone") else dict(ring.status_, **status)
            rows[t] = (sim.settings.infos["temperature"](), sim.settings.infos["light"]())
        sim.at(t, f)
    info(1)
    sim.at(2, lambda: sim.settings.app_sets(mode="color", color="#FF0000"))
    sim.at(3, lambda: sim.settings.app_sets(mode="mix", white=160))
    sim.at(4, lambda: sim.settings.app_sets(mode="disco", brightness="x"))
    info(5, thermal_pct=70, temp_c=61.5)
    info(6, thermal_pct=100, vbus_pct=80)
    info(7, vbus_cut=True)
    info(8, vbus_cut=False, thermal_cut=True)
    info(9, gone=True)
    info(10, {"on": False})
    sim.run(script("multicolor_lamp_16x.py"), seconds=11)
    fr = lambda t0, t1: sim.where("leds16", t0, t1)[-1][1][0]
    check(sim.where("leds16.bri")[0][1] == 120 and fr(0, 0.5) == (0, 0, 0, 255), "default: white LEDs only, brightness 120")
    check(fr(1.9, 2.5) == (255, 0, 0, 0), "colour mode: RGB only")
    check(fr(2.9, 3.5) == (255, 0, 0, 160), "colour + white mode: white amount added")
    check(fr(3.9, 4.5) == (0, 0, 0, 255) and sim.where("leds16.bri", 3.9, 4.5)[-1][1] == 120,
          "broken mode / brightness from the app fall back to white / 120")
    check(rows[1] == (30.0, "Normal"), "info rows: temperature and 'Normal' (%s)" % (rows[1],))
    check(rows[5] == (61.5, "Dimmed - warm (70 %)"), "hot: dimmed, says why (%s)" % (rows[5],))
    check(rows[6][1] == "Dimmed - weak USB power (80 %)", "weak USB: dimmed (%s)" % (rows[6][1],))
    check(rows[7][1] == "Off - USB power too weak" and rows[8][1] == "Off - too hot, cooling down", "power cuts named")
    check(rows[9] == (None, None), "module does not answer: info rows empty, no crash")
    check(fr(9.9, 10.5) == (0, 0, 0, 0), "on = false: ring off")
    sim = Sim(leds16=True)
    sim.settings.v.update(on=False)
    sim.at(1, lambda: rows.update(off=sim.settings.infos["light"]()))
    sim.run(script("multicolor_lamp_16x.py"), seconds=2)
    check(rows["off"] == "Off", "lamp off: light row says Off")
    try:
        Sim(leds=True).run(script("multicolor_lamp_16x.py"), seconds=1)
        check(False, "an 8x board must not run the 16x lamp")
    except SystemExit:
        check(True, "only an 8x board found (old firmware): stops with a message")


def maxi_sim(epoch0=1796558400, leds="16", **settings):        # 6 Dec 2026 12:00 UTC
    sim = Sim(buttons=1, knob=True, display=True, buzzer=True, leds16=(leds == "16"), leds=(leds == "8"),
              epoch0=epoch0)
    sim.settings.v.update(settings)
    return sim


def test_lamp_maxi():
    print("smart_lamp_maxi")
    sim = maxi_sim()
    sim.turn(1.0, 1)                                      # brightness 120 -> 130
    sim.knob_tap(2.0)                                     # knob now changes the colour
    sim.turn(3.0, 1)                                      # warm -> soft white
    sim.tap(0, t=9.0)                                     # lamp off
    sim.press(0, t=11.0, hold=1.3)                        # hold = Sundown (switches on)
    sim.run(script("smart_lamp_maxi.py"), seconds=14)
    check(shown(sim, "clock")[:1] == ["13:00"], "clock: 12:00 UTC is 13:00 in cet (%s)" % shown(sim, "clock")[:1])
    check(sim.where("leds16")[0][1][0] == (160, 80, 0, 95), "LEDs 16x: warm white uses the white die (160,80,0 + W95)")
    check(sim.settings.v["brightness"] == 130, "knob turn: brightness +1 detent (%s)" % sim.settings.v["brightness"])
    check(sim.settings.v["color"] == "#FFCD96", "tap, then turn: next colour (soft white)")
    bc = sim.where("btn0.color", 2.9, 7)
    check(bc and bc[0][1] == (255, 205, 150) and bc[-1][1] == (0, 0, 0) and 5.9 < bc[-1][0] < 6.3,
          "button LED shows the new colour for 3 s, then dark")
    check(sim.where("leds16", 8.9, 9.5)[-1][1][0] == (0, 0, 0, 0) and 0.15 in [d for (t, d) in sim.where("disp.backlight")],
          "press: lamp off, backlight down to 15 %")
    check([d[0] for (t, d) in sim.where("buzz", 11.9, 13)] == [660, 523, 392] and seen(sim, "info", "Sundown 30 min"),
          "hold: Sundown, good-night motif, info line")
    # summer time, wake-up light, alarm, snooze
    sim = maxi_sim(1782881940, alarm_on=True, alarm_time="07:00", sunrise_minutes=15)   # 1 Jul 04:59 UTC
    sim.tap(0, t=62)                                      # press while ringing = snooze
    sim.run(script("smart_lamp_maxi.py"), seconds=66)
    check(shown(sim, "clock")[:1] == ["06:59"] and "07:00" in shown(sim, "clock"), "summer time: 06:59, then 07:00")
    check(seen(sim, "info", "Good morning") and seen(sim, "bell", "icon:bell"), "wake-up light runs, bell shown")
    check(seen(sim, "info", "ALARM! snooze") and any(d[0] in (784, 988, 1175) for (t, d) in sim.where("buzz")),
          "alarm rings at 07:00")
    check(any(x in ("Snooze 5:00", "Snooze 4:59") for x in shown(sim, "info")), "press = snooze 5 min")
    # other zones, no clock
    for zone, want in (("us_e", "07:00"), ("uk", "12:00"), ("jp", "21:00")):
        sim = maxi_sim(timezone=zone)
        sim.run(script("smart_lamp_maxi.py"), seconds=1)
        check(shown(sim, "clock")[-1:] == [want], "zone %s: %s (%s)" % (zone, want, shown(sim, "clock")[-1:]))
    sim = maxi_sim(100, alarm_on=True)
    row = []
    sim.at(0.5, lambda: row.append(sim.settings.infos["clock"]()))
    sim.run(script("smart_lamp_maxi.py"), seconds=1)
    check(shown(sim, "clock")[-1:] == ["--:--"] and seen(sim, "info", "Alarm: no WiFi") and row == ["not set - no WiFi"],
          "no NTP: --:--, alarm waits, info row says so")
    # menu: kitchen timer 1 min, rings, button stops it
    sim = maxi_sim()
    sim.knob_tap(1.0, hold=2.3)                           # hold 2 s = menu
    sim.knob_tap(4.0)                                     # open "Timer" (10 min preselected)
    sim.turn(5.0, -9)                                     # 1 min
    sim.knob_tap(6.0)                                     # start
    sim.tap(0, t=70.0)                                    # stop the ringing
    sim.run(script("smart_lamp_maxi.py"), seconds=72)
    check(seen(sim, "m_title", "MENU 1/5") and seen(sim, "m_value", "Timer"), "knob hold 2 s opens the menu")
    check(seen(sim, "m_value", "10 min") and seen(sim, "m_value", "1 min"), "timer preset 10 min, turned to 1 min")
    check(seen(sim, "info", "Timer 1:00") and seen(sim, "info", "TIMER! press"), "timer counts down and rings")
    ring = sim.where("leds16.preset")
    check(ring and ring[0][1][0] == 2 and 66 < ring[0][0] < 66.5, "at zero the lamp pulses (BREATHE)")
    check(sim.where("buzz.stop") and not shown(sim, "info")[-1], "button press stops the ringing")
    # LEDs 8x works too (RGB only)
    sim = maxi_sim(leds="8")
    sim.run(script("smart_lamp_maxi.py"), seconds=1)
    check(sim.where("leds")[0][1][0] == WARM, "noknok LEDs 8x: plain RGB warm white")


def data_products_available():
    """The three data products need their scripts in POC and noknok_feeds.py in brain-Pico."""
    return (all(os.path.isfile(os.path.join(POC, "scripts", n)) for n in
                ("bus_stop_board.py", "weather_board.py", "power_price_board.py"))
            and os.path.isfile(os.path.join(BRAIN, "software", "noknok_feeds.py")))


if __name__ == "__main__":
    tests = [test_quiz, test_duel, test_focus, test_focus_stop, test_box, test_breath, test_plant, test_guard,
             test_metronome, test_dice, test_stopwatch, test_morse, test_level, test_meter,
             test_button_light, test_whack, test_lamp_mini, test_lamp_mini_sundown, test_lamp_midi, test_lamp16, test_lamp_maxi]
    skipped = set()
    if data_products_available():
        tests += [test_bus, test_weather, test_power]
    else:
        skipped |= {"bus_stop_board.py", "weather_board.py", "power_price_board.py"}
        print("SKIPPED the 3 data products (need scripts/bus_stop_board.py, weather_board.py, power_price_board.py "
              "and brain-Pico software/noknok_feeds.py; set NK_BRAIN to a brain-Pico clone)")
    if fakebrain.RealClock or fakebrain.HAS_CLOCK_MODULE:
        tests.append(test_alarm)
    else:
        skipped.add("smart_alarm_maxi.py")
        print("SKIPPED smart_alarm_maxi (needs noknok.Clock from brain-Pico noknok.py 1.40; the brain has none since 1.41, DEV-337)")
    # a brain WAS found but has no Clock (1.41): that skip is expected, not a missing brain
    missing_brain = skipped - ({"smart_alarm_maxi.py"} if fakebrain.REAL_VERSION else set())
    if missing_brain and os.environ.get("NK_REQUIRE_BRAIN"):
        FAILS.append("NK_REQUIRE_BRAIN is set but brain-Pico was not found at %s" % fakebrain.BRAIN)
    for t in tests:
        try:
            t()
        except Exception as e:
            import traceback
            traceback.print_exc()
            FAILS.append("%s raised %r" % (t.__name__, e))
    check_coverage(skipped)
    print("\nFAILED: %d" % len(FAILS) if FAILS else "\nALL OK")
    for f in FAILS:
        print(" -", f)
    sys.exit(1 if FAILS else 0)
