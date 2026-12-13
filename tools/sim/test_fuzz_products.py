# SPDX-License-Identifier: MIT
# Copyright 2026 noknok (Christopher Houben)
"""Random-input sweep for the 13 exploration products (DEV-278) and the 3 data products (DEV-281), on the PC with fakebrain.

    python tools/sim/test_fuzz_products.py [path to poc repo] [--runs N] [--seconds S] [--only name]

test_products.py checks that each product does what it should in a scripted story. This file
checks that nothing a user or the app can do makes a product crash or stop: for every product it
runs the defaults, every setting at its minimum, every setting at its maximum and random setting
mixes, each with random button taps and holds, knob turns and presses, app setting changes and
sensor values (extremes and missing readings). A run FAILS when the product raises (a crash on
the brain = a strike, three = parked), stops by itself, or draws text that does not fit (fakebrain
raises for that). The seed of every run is printed, so a failure can be replayed with --seed.

The data products (Bus Stop Board, Weather Board, Power Price Board, DEV-281) run on the REAL brain library
noknok_feeds with a fake network that switches at random times between good answers, no WiFi, timeouts,
low memory, HTTP errors, HTML / truncated / empty bodies and recorded answers with random fields replaced by
null, text or empty values. A product must keep running and showing something through all of it.
"""
import os, sys, random, json, traceback
sys.path.insert(0, os.path.dirname(__file__))

ARGS = [a for a in sys.argv[1:]]


def _opt(name, default, cast):
    if name in ARGS:
        i = ARGS.index(name)
        v = cast(ARGS[i + 1])
        del ARGS[i:i + 2]
        return v
    return default


RUNS = _opt("--runs", 4, int)           # random-setting runs per product (plus defaults / all-min / all-max)
SECONDS = _opt("--seconds", 120, float)  # sim time per run
ONLY = _opt("--only", None, str)
SEED = _opt("--seed", None, int)
sys.argv[1:] = ARGS                       # test_products reads the poc path from argv[1]

import fakebrain
from fakebrain import Sim
import test_products as tp_
from test_products import Obj, script


def sensors(kind):
    """A fake third-party board plus the values a random event may give it."""
    o = Obj()
    if kind == "veml7700":
        o.lux = 300.0
        return o, "lux", [0.0, 0.01, 1.0, 50.0, 1000.0, 20000.0, 120000.0, None]
    if kind == "tmp102":
        o.temperature = 21.0
        return o, "temperature", [-40.0, -5.0, 0.0, 12.0, 21.0, 30.0, 45.0, 85.0, None]
    if kind == "msa311":
        o.acceleration = (0.0, 0.0, 9.8)
        return o, "acceleration", [(0.0, 0.0, 9.8), (9.8, 0.0, 0.0), (0.0, -9.8, 0.0), (0.0, 0.0, -9.8),
                                   (3.0, 2.0, 9.0), (39.0, -39.0, 39.0), (0.0, 0.0, 0.0), None]
    if kind == "pir":
        o.motion = False
        return o, "motion", [False, True]
    raise KeyError(kind)


# product id -> (script, Sim kwargs, third-party boards, PIR on bus A)
PRODUCTS = {
    "quiz-buzzers": ("quiz_buzzers.py", dict(buttons=4, display=True, buzzer=True), ()),
    "reaction-duel": ("reaction_duel.py", dict(buttons=2, display=True, buzzer=True), ()),
    "focus-timer": ("focus_timer.py", dict(buttons=1, knob=True, display=True, buzzer=True), ()),
    "puzzle-box": ("puzzle_box.py", dict(buttons=1, knob=True, display=True, buzzer=True), ()),
    "breathing-guide": ("breathing_guide.py", dict(knob=True, buzzer=True, leds16=True), ()),
    "plant-climate-monitor": ("plant_climate_monitor.py", dict(buttons=1, display=True), ("veml7700", "tmp102")),
    "desk-guard": ("desk_guard.py", dict(buttons=1, display=True, buzzer=True), ("msa311", "veml7700", "tmp102", "pir")),
    "metronome": ("metronome.py", dict(buttons=1, knob=True, display=True, buzzer=True), ()),
    "dice-roller": ("dice_roller.py", dict(buttons=1, display=True, buzzer=True), ()),
    "stopwatch": ("stopwatch.py", dict(buttons=1, knob=True, display=True, buzzer=True), ()),
    "morse-tapper": ("morse_tapper.py", dict(buttons=1, display=True, buzzer=True), ()),
    "spirit-level": ("spirit_level.py", dict(buttons=1, display=True), ("msa311",)),
    "light-meter": ("light_meter.py", dict(buttons=1, knob=True, display=True), ("veml7700",)),
    # data products (DEV-281): need brain-Pico's noknok_feeds and a fake network (FuzzNet)
    "bus-stop-board": ("bus_stop_board.py", dict(buttons=1, display=True), ("net",)),
    "weather-board": ("weather_board.py", dict(buttons=1, display=True), ("net",)),
    "power-price-board": ("power_price_board.py", dict(buttons=1, display=True), ("net",)),
}
EPOCH_DATA = 1795159500 - 300          # 20 Nov 2026 07:20 UTC: the recorded answers are "now"


class FuzzNet:
    """The fake internet for the data products: mode 'good' serves the recorded answers (test_products.Net),
    every other mode is one way the network or the server fails. `mutate` = chance that a good answer has
    random fields replaced (null, text, empty list / object, -1, 0)."""
    MODES = ("good", "good", "good", "mutate", "mutate", "wifi", "timeout", "lowmem", "http", "html", "cut",
             "empty", "toobig", "dns")

    def __init__(self, rnd):
        self.rnd, self.mode, self.base, self.calls = rnd, "good", tp_.Net(), 0

    def _mutate(self, o, depth=0):
        r = self.rnd
        if isinstance(o, dict):
            return {k: (r.choice((None, "x", [], {}, -1, 0)) if r.random() < 0.08 else self._mutate(v, depth + 1))
                    for k, v in o.items()}
        if isinstance(o, list):
            out = [(r.choice((None, "x", -1, 0)) if r.random() < 0.08 else self._mutate(v, depth + 1)) for v in o]
            if r.random() < 0.05:
                out = out[:r.randrange(len(out) + 1)]
            return out
        return o

    def __call__(self, url, timeout, max_bytes):
        import noknok_feeds as nf
        self.calls += 1
        m = self.mode
        if m == "wifi":
            raise nf.FeedError("wifi down")
        if m == "lowmem":
            raise nf.FeedError("low memory 30000")
        if m == "timeout":
            raise OSError(110)                     # ETIMEDOUT: get_json turns it into FeedError("fetch ...")
        if m == "dns":
            raise OSError(-2, "Name or service not known")
        if m == "http":
            raise nf.FeedError("http %d" % self.rnd.choice((404, 429, 500, 502, 503)))
        if m == "toobig":
            raise nf.FeedError("too big")
        body = self.base(url, timeout, max_bytes)
        if m == "html":
            return b"<html><body>502 Bad Gateway</body></html>"
        if m == "empty":
            return self.rnd.choice((b"", b"{}", b"[]", b"null", b'{"results": []}'))
        if m == "cut":
            return body[:self.rnd.randrange(1, len(body))]
        if m == "mutate":
            return json.dumps(self._mutate(json.loads(body))).encode()
        return body


def schema(pid):
    with open(os.path.join(tp_.POC, "manifests", pid + ".json"), encoding="utf-8") as f:
        return [s for s in json.load(f).get("config_schema", []) if s.get("type") != "info"]


def value(field, rnd, how):
    """A value the app can send for one config_schema field: 'min', 'max' or 'rand'."""
    t = field.get("type")
    if t in ("slider", "number"):
        lo, hi, step = field.get("min", 0), field.get("max", 100), field.get("step", 1) or 1
        if how == "hostile":
            # the brain checks only the TYPE of a setting (noknok.py _check_value), not the range:
            # any LAN client can send these, and a product that crashes on them gets parked
            return rnd.choice((0, -1, -1000, 1e9, 0.5, lo - step, hi + step))
        if how == "min":
            return lo
        if how == "max":
            return hi
        n = int((hi - lo) / step)
        v = lo + step * rnd.randint(0, max(n, 0))
        return int(v) if isinstance(step, int) and isinstance(lo, int) else v
    if t == "toggle":
        return {"min": False, "max": True}.get(how, rnd.random() < 0.5)
    if t == "select":
        opts = [o["value"] if isinstance(o, dict) else o for o in field.get("options", [])]
        return opts[0] if how == "min" else opts[-1] if how == "max" else rnd.choice(opts)
    if t == "color":
        return {"min": "#000000", "max": "#FFFFFF"}.get(how, "#%06X" % rnd.randint(0, 0xFFFFFF))
    if t == "text":
        return {"min": "", "max": "W" * int(field.get("max_length", 32))}.get(how, "ab" * rnd.randint(0, 8))
    if t == "time":
        return {"min": "00:00", "max": "23:59"}.get(how, "%02d:%02d" % (rnd.randint(0, 23), rnd.randint(0, 59)))
    return field.get("default")


def one_run(pid, how, seed):
    name, kw, boards = PRODUCTS[pid]
    rnd = random.Random(seed)
    fields = schema(pid)
    objs, thirdparty, unknown = [], {}, None
    for b in boards:
        if b == "net":
            continue
        o, attr, vals = sensors(b)
        objs.append((o, attr, vals))
        if b == "net":
            continue
        if b == "pir":
            unknown = {("A", 0x30): o}
        else:
            thirdparty.setdefault(b, []).append(o)
    net = None
    if "net" in boards:
        nf, _ = tp_.feeds_lib()                   # the REAL noknok_feeds from brain-Pico
        net = FuzzNet(rnd)
        nf._http[0] = net
        kw = dict(kw, epoch0=rnd.choice((EPOCH_DATA, EPOCH_DATA, EPOCH_DATA, 100)))   # 100 = NTP never synced
    sim = Sim(thirdparty=thirdparty, unknown=unknown, **kw)
    if how != "default":
        sim.settings.v.update({f["id"]: value(f, rnd, how) for f in fields})
    nb = kw.get("buttons", 0)
    t = 0.5
    while t < SECONDS - 1:
        r = rnd.random()
        if nb and r < 0.35:
            sim.tap(rnd.randrange(nb), t=t)
        elif nb and r < 0.45:
            sim.press(rnd.randrange(nb), t=t, hold=rnd.choice((0.6, 1.0, 1.3, 2.0, 3.0)))
        elif sim.knob and r < 0.6:
            sim.turn(t, rnd.choice((-20, -5, -1, 1, 2, 5, 30)))
        elif sim.knob and r < 0.68:
            sim.knob_tap(t, hold=rnd.choice((0.12, 0.12, 1.3)))
        elif fields and r < 0.78:
            f = rnd.choice(fields)
            v = value(f, rnd, rnd.choice(("min", "max", "rand", "rand", "hostile")))
            sim.at(t, lambda f=f, v=v: sim.settings.app_sets(**{f["id"]: v}))
        elif net is not None and r < 0.9:
            sim.at(t, lambda m=rnd.choice(FuzzNet.MODES): setattr(net, "mode", m))
        elif objs:
            o, attr, vals = rnd.choice(objs)
            v = rnd.choice(vals)
            sim.at(t, lambda o=o, attr=attr, v=v: setattr(o, attr, v))
        t += rnd.choice((0.05, 0.1, 0.3, 0.7, 1.5, 3.0, 8.0))
    try:
        sim.run(script(name), seconds=SECONDS)
    except Exception as e:
        tb = traceback.format_exc().strip().splitlines()
        where = [l.strip() for l in tb if name.replace(".py", "") in l][-1:] or tb[-3:-2]
        return "%s %s seed %d: raised %r at sim %.1f s (%s)" % (pid, how, seed, e, sim.now, " ".join(where))
    if sim.now < SECONDS - 0.5:
        return "%s %s seed %d: stopped by itself at sim %.1f s" % (pid, how, seed, sim.now)
    return None


def main():
    fails = []
    if not tp_.data_products_available():
        for pid in [p for p in PRODUCTS if "net" in PRODUCTS[p][2]]:
            del PRODUCTS[pid]
        print("SKIPPED the 3 data products (brain-Pico software/noknok_feeds.py not found; set NK_BRAIN)")
        if os.environ.get("NK_REQUIRE_BRAIN"):
            fails.append("NK_REQUIRE_BRAIN is set but brain-Pico was not found")
    base = SEED if SEED is not None else 278
    for pid in PRODUCTS:
        if ONLY and ONLY not in pid:
            continue
        hows = ["default", "min", "max"] + ["rand"] * RUNS + ["hostile"] * RUNS
        bad = 0
        for k, how in enumerate(hows):
            seed = base * 1000 + k
            msg = one_run(pid, how, seed)
            if msg:
                bad += 1
                fails.append(msg)
                print("  FAIL", msg)
        print("  %-4s %s: %d runs x %d s" % ("ok" if not bad else "FAIL", pid, len(hows), SECONDS))
    print("\nFAILED: %d" % len(fails) if fails else "\nALL OK")
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
