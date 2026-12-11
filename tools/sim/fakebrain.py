# SPDX-License-Identifier: MIT
# Copyright 2026 noknok (Christopher Houben)
"""fakebrain.py - run a noknok product.py on the PC against fake modules, with a fake clock.

Not a replacement for the bench: it checks the product's LOGIC (timing, state machine, what it
shows and plays), not I2C. Used for the exploration-account products (20 Nov 2026).

    sim = Sim(buttons=4, knob=True, display=True, buzzer=True, leds16=False)
    sim.at(2.0, lambda: sim.tap(0))          # press button 0 at t = 2 s
    sim.run("scripts/quiz_buzzers.py", seconds=30)
    sim.log                                  # list of (t, kind, detail)

The brain library is NOT copied here: with a brain-Pico clone next to poc (or NK_BRAIN=<path>),
c.clock is the REAL noknok.Clock code (time zones, summer time, `ok` before NTP) running on the
fake clock, and the module constants (BLACK, LANDSCAPE, ...) are read from the real noknok.py.
test_fakebrain_api.py checks that every fake method exists in noknok.py with matching parameters.
"""
import os, sys, types, ast, gc, calendar, time as _realtime, runpy

__version__ = "1.4.0"   # 1.4.0 (DEV-370): the clock is the REAL noknok_clock module (since DEV-337 it
                        # is not in noknok.py, so the Smart Alarm test was skipped); Sim(ntp=False)
                        # = no internet sync, manual time set via _set_rtc moves the fake wall clock
                        # 1.3.0 (DEV-360): every third-party type has its (maybe empty) list, like the real
                        # attach(); boards without an ID (Sim(unknown=...)) and tp.assign()
                        # 1.2.1 (DEV-339): follows noknok.py 1.41 - no Clock / c.clock when the brain has none
                        # 1.2.0 (DEV-297): noknok LEDs 8x (Sim(leds=True)), LEDs 16x status() with the
                        # real dict, time.localtime/mktime in UTC like CircuitPython
                        # 1.1.0 (DEV-297): real noknok.Clock as c.clock, constants from noknok.py,
                        # Settings.set returns changed/rejected like the real one, LEDs presets, rotation


class StopSim(BaseException):
    pass


# -- the real brain library (read-only: parsed, never imported: it needs CircuitPython) --------------
BRAIN = os.environ.get("NK_BRAIN") or os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                                   "..", "..", "..", "brain-Pico")
NOKNOK_PY = os.path.join(BRAIN, "software", "noknok.py")


def _load_real():
    """(constants, Clock class, version) from the real noknok.py, or (None, None, None) without it.
    Constants = module-level UPPER_CASE names bound to a plain number or string."""
    if not os.path.isfile(NOKNOK_PY):
        return None, None, None
    with open(NOKNOK_PY, encoding="utf-8") as f:
        src = f.read()
    tree = ast.parse(src)
    consts, keep, version = {}, [], None
    for node in tree.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            name = node.targets[0].id
            if isinstance(node.value, ast.Constant) and isinstance(node.value.value, (int, float, str)):
                if name == "__version__":
                    version = node.value.value
                elif name.isupper():
                    consts[name] = node.value.value
        if isinstance(node, (ast.FunctionDef, ast.ClassDef)) and node.name in ("_days", "_year", "Clock"):
            keep.append(node)
    names = {n.name for n in keep}
    if names != {"_days", "_year", "Clock"}:
        return consts, None, version             # noknok.py older than 1.40: no c.clock
    ns = {"time": _realtime, "_gmtime": _realtime.gmtime}
    exec(compile(ast.Module(body=keep, type_ignores=[]), NOKNOK_PY, "exec"), ns)
    return consts, ns["Clock"], version


REAL_CONSTANTS, RealClock, REAL_VERSION = _load_real()
NOKNOK_CLOCK_PY = os.path.join(BRAIN, "software", "noknok_clock.py")


def _load_clock_module():
    """A FRESH copy of the real noknok_clock module (brain-Pico 1.0.0+, DEV-296/337), or None."""
    if not os.path.isfile(NOKNOK_CLOCK_PY):
        return None
    import importlib.util
    spec = importlib.util.spec_from_file_location("noknok_clock", NOKNOK_CLOCK_PY)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# noknok.py 1.41+: the clock lives in noknok_clock (the product imports it; noknok.py has no Clock,
# so the fake noknok module gets none either - test_fakebrain_api checks that).
HAS_CLOCK_MODULE = os.path.isfile(NOKNOK_CLOCK_PY)


class _Status:
    def __init__(self, **kw):
        self.__dict__.update(kw)


class FakeButton:
    def __init__(self, sim, i):
        self.sim, self.i = sim, i
        self.down = False
        self.press_ev = self.release_ev = False
        self.count = 0
        self.color = (0, 0, 0)

    def set_color(self, r, g, b):
        self.color = (r, g, b)
        self.sim.log.append((self.sim.now, "btn%d.color" % self.i, (r, g, b)))

    def led_off(self):
        self.set_color(0, 0, 0)

    def read(self):
        self.sim.poll()
        st = _Status(pressed=self.down, press_event=self.press_ev,
                     release_event=self.release_ev, count=self.count)
        self.press_ev = self.release_ev = False
        return st

    def reset_count(self):
        self.count = 0


class FakeKnob:
    def __init__(self, sim):
        self.sim = sim
        self.position = 0
        self.pending = 0
        self.down = False

    def read(self):
        self.sim.poll()
        d, self.pending = self.pending, 0
        return _Status(position=self.position, delta=d, pressed=self.down)

    def reset(self):
        self.position = 0

    def set_position(self, value):
        self.position = value


class FakeBuzzer:
    NOKIA, HAPPY_BIRTHDAY, BEEP_OK, BEEP_ERROR, STARTUP = 1, 2, 3, 4, 5

    def __init__(self, sim):
        self.sim = sim

    def play(self, freq_hz, duration_ms, volume=100):
        self.sim.log.append((self.sim.now, "buzz", (freq_hz, duration_ms, volume)))

    def note(self, freq_hz, duration_ms, volume=100, gap_ms=50):
        self.play(freq_hz, duration_ms, volume)
        self.sim.sleep((duration_ms + gap_ms) / 1000)

    def tune(self, tune_id):
        self.sim.log.append((self.sim.now, "tune", tune_id))

    def stop(self):
        self.sim.log.append((self.sim.now, "buzz.stop", None))

    def is_playing(self):
        return False


class FakeDisplay:
    def __init__(self, sim):
        self.sim = sim
        self.width, self.height = 160, 80   # the module boots in LANDSCAPE
        self.native_text = True
        self.regions_ = {}
        self.shown = {}          # region -> last text/icon
        self.texts = []          # free text calls
        self.colors = {}         # region -> last colour

    def _l(self, kind, d):
        self.sim.log.append((self.sim.now, kind, d))

    def _cell(self, size):
        """Character width: the module's square 8x8 font for multiples of 8 (if native_text),
        else the brain's 8x16 font, half as wide as high."""
        return size if (self.native_text and size % 8 == 0) else size // 2

    def clear(self, color=0):
        self.shown.clear()
        self._l("disp.clear", color)

    def fill_rect(self, x, y, w, h, color):
        self._l("disp.rect", (x, y, w, h, color))

    def text(self, s, size=16, color=0xFFFFFF, bg="auto", x=0, y=0, font=None, wrap=True, line_gap=None,
             max_w=None, max_h=None, native=None):
        self.texts.append(str(s))
        self.shown["@%d,%d" % (x, y)] = str(s)
        self._l("disp.text", (str(s), size, x, y))
        if x + len(str(s).split("\n")[0]) * self._cell(size) > self.width:
            raise AssertionError("text %r (size %d) does not fit at x=%d" % (s, size, x))

    def print(self, *args, sep=" ", end="\n", size=None, color=None):
        self._l("disp.print", sep.join(str(x) for x in args))

    def region(self, name, x, y, w, h, size=16, color=0xFFFFFF, bg="auto", align="left"):
        if x + w > self.width or y + h > self.height:
            raise ValueError("region %r is off the panel" % name)
        self.regions_[name] = dict(x=x, y=y, w=w, h=h, size=size)
        return name

    def set(self, name, text=None, icon=None, image=None, size=None, color=None, align=None, bg=None):
        self.colors[name] = color
        if name not in self.regions_:
            raise KeyError("region %r was never defined (d.region first)" % name)
        r = self.regions_[name]
        size = size or r["size"]
        if text is not None:
            cell = self._cell(size)
            first = str(text).split("\n")[0]
            if len(first) * cell > r["w"]:
                raise AssertionError("region %r: %r (size %d) wider than %d px" % (name, first, size, r["w"]))
            self.shown[name] = str(text)
        elif icon is not None:
            self.shown[name] = "icon:" + icon
        else:
            self.shown[name] = ""
        self._l("disp.set", (name, self.shown[name]))
        return True

    def icon(self, name, x=0, y=0, scale=1, size=None, color=0xFFFFFF, bg="auto"):
        self._l("disp.icon", (name, x, y))

    def backlight(self, level):
        self._l("disp.backlight", level)

    def on(self): self._l("disp.on", None)
    def off(self): self._l("disp.off", None)
    def sleep(self): self._l("disp.sleep", None)
    def rotation(self, rot):
        # like the real one: the screen is cleared, width/height swap, regions off the panel are dropped
        o = {"portrait": 0, "landscape": 1, "portrait_flipped": 2, "landscape_flipped": 3}.get(rot, rot)
        self.width, self.height = (160, 80) if o & 1 else (80, 160)
        self.shown.clear()
        dropped = [n for n, r in self.regions_.items()
                   if r["x"] + r["w"] > self.width or r["y"] + r["h"] > self.height]
        for n in dropped:
            del self.regions_[n]
        self._l("disp.rotation", o)
        return dropped


class FakeLeds:
    """noknok LEDs (8x, RGB, noknok_usb.NoknokLEDs). Log kinds: "leds" (frame of (r, g, b)),
    "leds.bri", "leds.preset"."""
    LED_COUNT = 8
    PRESET_RAINBOW, PRESET_BREATHE, PRESET_CHASE, PRESET_WIPE, PRESET_TWINKLE, PRESET_SUNDOWN = 1, 2, 3, 4, 5, 6

    def __init__(self, sim):
        self.sim = sim
        self.frame = [(0, 0, 0)] * 8

    def _l(self):
        self.sim.log.append((self.sim.now, "leds", tuple(self.frame)))

    def off(self):
        self.set_all(0, 0, 0)

    def set_all(self, r, g, b):
        self.frame = [(r, g, b)] * 8; self._l()

    def set_pixel(self, index, r, g, b):
        self.frame = list(self.frame); self.frame[index] = (r, g, b); self._l()

    def set_brightness(self, brightness):
        self.sim.log.append((self.sim.now, "leds.bri", brightness))

    def fill(self, hex_color):
        self.set_all((hex_color >> 16) & 255, (hex_color >> 8) & 255, hex_color & 255)

    def set_all_pixels(self, pixels):
        px = [tuple(p)[:3] for p in list(pixels)[:8]]
        self.frame = px + [(0, 0, 0)] * (8 - len(px)); self._l()

    def play_preset(self, preset, speed=0, r=0, g=0, b=0):
        self.sim.log.append((self.sim.now, "leds.preset", (preset, speed, r, g, b)))


class FakeLeds16(FakeLeds):
    """noknok LEDs 16x (RGBW, noknok_usb.NoknokLEDs16). Log kinds: "leds16" (frame of (r, g, b, w)),
    "leds16.bri", "leds16.preset". status() returns `status_` (the real dict layout; a test may change
    it, or set it to None = the module did not answer)."""
    LED_COUNT = 16

    def __init__(self, sim):
        self.sim = sim
        self.frame = [(0, 0, 0, 0)] * 16
        self.status_ = {"layout": 1, "temp_c": 30.0, "vbus_mv": 5100, "cc1_mv": 1650, "cc2_mv": 0,
                        "budget_ma": 1500, "led_ma": 0, "led_power": True, "thermal_cut": False,
                        "vbus_cut": False, "factory_cal": True, "thermal_pct": 100, "vbus_pct": 100,
                        "limited": False}

    def _l(self):
        self.sim.log.append((self.sim.now, "leds16", tuple(self.frame)))

    def set_all(self, r, g, b, w=0):
        self.frame = [(r, g, b, w)] * 16; self._l()

    def fill(self, hex_color, w=0):
        self.set_all((hex_color >> 16) & 255, (hex_color >> 8) & 255, hex_color & 255, w)

    def white(self, level=255):
        self.set_all(0, 0, 0, level)

    def off(self):
        self.set_all(0, 0, 0, 0)

    def set_pixel(self, index, r, g, b, w=0):
        self.frame = list(self.frame); self.frame[index] = (r, g, b, w); self._l()

    def set_all_pixels(self, pixels):
        px = [tuple(p) + (0,) * (4 - len(p)) for p in list(pixels)[:16]]
        px += [(0, 0, 0, 0)] * (16 - len(px))
        self.frame = px; self._l()

    def set_brightness(self, brightness):
        self.sim.log.append((self.sim.now, "leds16.bri", brightness))

    def play_preset(self, preset, speed=0, r=0, g=0, b=0, w=0):
        self.sim.log.append((self.sim.now, "leds16.preset", (preset, speed, r, g, b, w)))

    def status(self):
        return dict(self.status_) if self.status_ is not None else None

    def temperature(self):
        s = self.status()
        return s["temp_c"] if s else None


class FakeSettings:
    def __init__(self):
        self.v, self.infos, self.cb = {}, {}, None

    def defaults(self, defs):
        for k, x in defs.items():
            self.v.setdefault(k, x)

    def get(self, key, default=None):
        return self.v.get(key, default)

    def set(self, key, value):
        """Like noknok.Settings.set: True if the value changed, False if equal or read-only."""
        if key in self.infos or (key in self.v and self.v[key] == value):
            return False
        self.v[key] = value
        return True

    def all(self):
        return dict(self.v)

    def info(self, key, provider):
        self.infos[key] = provider

    def on_change(self, callback):
        self.cb = callback

    def app_sets(self, **kw):               # simulate the app changing values
        self.v.update(kw)
        if self.cb:
            self.cb(dict(kw))


# The types of noknok_thirdparty.REGISTRY: attach() gives the Conductor a list for each.
THIRDPARTY_TYPES = ("veml7700", "tmp102", "ads1115", "lsm6dsox", "msa311", "ssd1306", "soldered_pir")


def fake_attach(c, *a, **k):
    """tp.attach(): lists per type, plus the boards nobody can identify (Sim(unknown=...))."""
    s = FakeConductor.sim
    for t in THIRDPARTY_TYPES:
        setattr(c, t, list(s.thirdparty.get(t, [])))
    c.thirdparty = [m for t in THIRDPARTY_TYPES for m in getattr(c, t)]
    c.unknown_devices = [_Status(i2c_bus=b, address=addr) for (b, addr) in s.unknown]
    return c.thirdparty


def fake_assign(c, type_name, bus_name, address, *a, **k):
    """tp.assign(): the board at (bus, address), or None when nothing answers there."""
    m = FakeConductor.sim.unknown.get((bus_name, address))
    if m is None:
        return None
    c.unknown_devices = [u for u in c.unknown_devices if (u.i2c_bus, u.address) != (bus_name, address)]
    getattr(c, type_name).append(m)
    c.thirdparty.append(m)
    return m


class FakeConductor:
    sim = None

    def __init__(self, *a, **kw):
        s = FakeConductor.sim
        self.buzzer = [s.buzzer] if s.buzzer else []
        self.knob = [s.knob] if s.knob else []
        self.ledbutton = list(s.buttons)
        self.display = [s.display] if s.display else []
        self.leds = [s.leds] if s.leds else []
        self.leds16 = [s.leds16] if s.leds16 else []
        self.settings = s.settings
        self.picohub = None
        self.role = {}
        if RealClock and s.clock:            # c.clock only where noknok.py has it (1.40; gone in 1.41)
            setattr(self, "clock", s.clock)  # the REAL noknok.Clock on the fake clock
        for name, lst in s.thirdparty.items():
            setattr(self, name, lst)

    def enumerate(self, total_timeout_sec=10): return 0
    def enumerate_all(self, dp=None, dm=None): return 0
    def load_roles(self, filename=None): return None
    def sleep(self, seconds): FakeConductor.sim.sleep(seconds)

    def check_factory_reset(self, knob_status, hold_seconds=5.0):
        """Like the real one: knob held 3 s = warning, held hold_seconds = wipe + reboot. The fake
        logs "reset.warn" / "reset.wipe" and ends the run (the brain would reboot)."""
        s = FakeConductor.sim
        if not (knob_status is not None and knob_status.pressed):
            self._hold = None
            return
        if getattr(self, "_hold", None) is None:
            self._hold, self._warned = s.now, False
        held = s.now - self._hold
        if held >= 3.0 and not self._warned:
            self._warned = True
            s.log.append((s.now, "reset.warn", held))
        if held >= hold_seconds:
            s.log.append((s.now, "reset.wipe", held))
            raise StopSim()


def shared_clock():
    """noknok.clock(): the running sim's Clock (noknok_feeds binds this function at import)."""
    return FakeConductor.sim.clock if FakeConductor.sim else None


class Sim:
    def __init__(self, buttons=0, knob=False, display=False, buzzer=False, leds16=False, leds=False,
                 thirdparty=None, epoch0=None, unknown=None, ntp=True):
        self.epoch0 = epoch0      # wall clock (UTC epoch) at sim time 0; None = leave time.time alone
        self.now = 0.0
        self.log = []
        self.events = []
        self.buttons = [FakeButton(self, i) for i in range(buttons)]
        self.knob = FakeKnob(self) if knob else None
        self.display = FakeDisplay(self) if display else None
        self.buzzer = FakeBuzzer(self) if buzzer else None
        self.leds16 = FakeLeds16(self) if leds16 else None
        self.leds = FakeLeds(self) if leds else None          # noknok LEDs 8x
        self.settings = FakeSettings()
        self.ntp = ntp            # DEV-370: False = the brain never synced over the internet
        self.clock = RealClock() if RealClock else None   # c.clock: real zone + summer-time code
                                                          # (rebuilt in run() once the fake time runs)
        self.thirdparty = thirdparty or {}
        self.unknown = unknown or {}      # {(bus, address): object}: boards without an ID (the PIR)
        self.end = 0

    # -- scenario helpers
    def at(self, t, fn):
        self.events.append((t, fn))
        self.events.sort(key=lambda e: e[0])

    def tap(self, i, hold=0.12, t=None):
        t0 = self.now if t is None else t
        b = self.buttons[i]

        def down():
            b.down = True; b.press_ev = True; b.count = (b.count + 1) & 255

        def up():
            b.down = False; b.release_ev = True
        self.at(t0, down); self.at(t0 + hold, up)

    def press(self, i, t, hold):
        self.tap(i, hold=hold, t=t)

    def turn(self, t, n):
        def f():
            self.knob.position += n; self.knob.pending += n
        self.at(t, f)

    def knob_tap(self, t, hold=0.12):
        def down(): self.knob.down = True
        def up(): self.knob.down = False
        self.at(t, down); self.at(t + hold, up)

    # -- clock
    def poll(self):
        while self.events and self.events[0][0] <= self.now:
            self.events.pop(0)[1]()
        if self.now >= self.end:
            raise StopSim()

    def sleep(self, s):
        self.now += max(0.0, s)
        self.poll()

    def monotonic(self):
        return self.now

    # -- find log entries
    def where(self, kind, since=0, until=1e9):
        return [(t, d) for (t, k, d) in self.log if k == kind and since <= t <= until]

    def run(self, path, seconds=60):
        self.end = seconds
        FakeConductor.sim = self
        fake = types.ModuleType("noknok")
        fake.Conductor = FakeConductor
        fake.__dict__.update(REAL_CONSTANTS or {})          # BLACK, LANDSCAPE, ... from the real noknok.py
        if RealClock:
            fake.Clock = RealClock
            fake.clock = shared_clock
        ck_mod = _load_clock_module()
        tp = types.ModuleType("noknok_thirdparty")
        tp.attach = fake_attach
        tp.assign = fake_assign
        saved = {k: sys.modules.get(k) for k in ("noknok", "noknok_thirdparty", "noknok_clock")}
        sys.modules["noknok"], sys.modules["noknok_thirdparty"] = fake, tp
        if ck_mod is not None:
            sys.modules["noknok_clock"] = ck_mod
        else:
            sys.modules.pop("noknok_clock", None)        # brain without it: the product's ImportError path
        real = (_realtime.monotonic, _realtime.sleep, _realtime.time, _realtime.localtime, _realtime.mktime)
        had_mem_free = hasattr(gc, "mem_free")
        if not had_mem_free:
            gc.mem_free = lambda: 120000                  # CircuitPython only; products read it for info pages
        _realtime.monotonic, _realtime.sleep = self.monotonic, self.sleep
        if self.epoch0 is not None:
            _realtime.time = lambda: self.epoch0 + self.now
        # CircuitPython has no time zones: localtime() is UTC and mktime() its inverse. Without
        # this a product doing its own zone maths would get the PC's zone on top (CET on a desk PC,
        # UTC in CI) and pass or fail depending on where it runs.
        _realtime.localtime = lambda t=None: _realtime.gmtime(_realtime.time() if t is None else t)
        _realtime.mktime = lambda tt: float(calendar.timegm(tuple(tt)[:6] + (0, 0, 0)))
        if ck_mod is not None:                          # the real noknok_clock on the fake time
            sim = self
            def _set_rtc(utc):                          # a manual set moves the fake wall clock
                sim.epoch0 = utc - sim.now
            ck_mod._set_rtc = _set_rtc
            synced = self.ntp and (self.epoch0 or 0) > ck_mod.Clock.VALID_AFTER
            self.clock = ck_mod.Clock(synced_at=0.0 if synced else None, now=0.0)
            ck_mod._clock = self.clock
            ck_mod.clock = lambda: sim.clock
        try:
            try:
                runpy.run_path(path, run_name="__main__")
            except StopSim:
                pass
        finally:
            (_realtime.monotonic, _realtime.sleep, _realtime.time,
             _realtime.localtime, _realtime.mktime) = real
            if not had_mem_free:
                del gc.mem_free
            for k, v in saved.items():
                if v is None:
                    sys.modules.pop(k, None)
                else:
                    sys.modules[k] = v
        return self
