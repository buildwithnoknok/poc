# SPDX-License-Identifier: MIT
# desk_guard.py - noknok Desk Guard  v2.0.1
#
# A little alarm for your desk, your bag or your room. It needs a noknok Buzzer and a noknok
# LED Button. Everything else is optional: use what you have, it guards with what it finds.
#   Soldered PIR (easyC, 0x30)     movement in the room       \
#   MSA311 accelerometer (0x62)    a bump on the desk          > each one can start the alarm
#   VEML7700 light sensor (0x10)   the light changes suddenly /
#   TMP102 temperature (0x48)      shown only, never an alarm
#   noknok Display                 state, countdown, what happened, temperature
# Plug third-party boards in with the brain OFF, on either I2C bus.
#
#   LED Button  press: arm (when disarmed) or disarm (any other time). It refuses to arm
#               (error sound, red flashes) when no alarm sensor is connected and switched on.
#   Exit delay  `exit_s` seconds of quiet beeps to leave, then it is ARMED (faint red glow).
#   Entry       a trigger starts the entry delay: fast beeps, the button flashes. Press it
#               within `entry_s` seconds to disarm.
#   Alarm       siren for `alarm_s` seconds, then it arms again by itself.
#   Fault       a sensor stops answering while armed: two low beeps (again every minute) and
#               an amber glow; the app and the Display name it. The others keep guarding.
#
# Nothing is stored in files; a power cut disarms the guard. This is a toy for peace of mind,
# NOT a security system.

from noknok import Conductor
import noknok_thirdparty as tp
import time

DISARMED, EXIT, ARMED, ENTRY, ALARM = "Disarmed", "Arming", "Armed", "Entry", "ALARM"
GREEN, AMBER, RED, WHITE = 0x40FF60, 0xFFB020, 0xFF4040, 0xFFFFFF     # Display colours

PIR_ADDRESS = 0x30       # same value as `address` in the manifest. The other boards have an ID
FAULT_S = 5.0            # no answer for this long = the sensor is faulty
RETRY_S = 2.0            # how often a faulty sensor is asked again
REMIND_S = 60.0          # fault beeps again after this long
SETTLE_S = 1.5           # our own beep shakes the desk: ignore bumps this long after it
LIGHT_SETTLE_S = 3.0     # our own LED / Display changes the light: learn it again after this
LIGHT_FOLLOW_S = 30.0    # how slowly the learned light follows daylight
LUX_FLOOR = 3.0          # below a few lux small changes do not count
PIR_QUIET_S = 6.0        # after arming the PIR must go quiet once, or this much time must pass
PIR_WARM_S = 60.0        # the same after it got power (it reports movement while warming up)

c = Conductor()
c.enumerate()
tp.attach(c)
if not c.soldered_pir:
    for u in c.unknown_devices:               # the PIR has no ID: we name what answers at its
        if u.address == PIR_ADDRESS:          # address, on whichever bus it is
            tp.assign(c, "soldered_pir", u.i2c_bus, PIR_ADDRESS)
            break

if not c.buzzer or not c.ledbutton:
    raise SystemExit("Desk Guard needs a Buzzer and an LED Button - check wiring.")
buzzer, btn = c.buzzer[0], c.ledbutton[0]
disp = c.display[0] if c.display else None

s = c.settings
s.defaults({"pir_on": True, "bump_on": True, "bump_limit": 1.0, "light_on": True,
            "light_change": 2.0, "exit_s": 10, "entry_s": 10, "alarm_s": 20, "volume": 60})


def number(key, lo, hi, fallback):
    try:
        return max(lo, min(hi, float(s.get(key))))
    except Exception:
        return fallback


# -- sensors ---------------------------------------------------------------------------------

class Sensor:
    """One optional board: polls it, keeps the last value, notices when it stops answering."""

    def __init__(self, name, read, key, period):
        self.name, self.read, self.key, self.period = name, read, key, period
        self.value, self.fault, self.next = None, False, 0
        self.since = self.ok_at = time.monotonic()      # since = power-on or last recovery

    def on(self):
        return self.key is None or bool(s.get(self.key))

    def poll(self, now):
        """True when there is a new reading."""
        if now < self.next:
            return False
        self.next = now + (RETRY_S if self.fault else self.period)
        v = self.read()
        if v is None:                                   # a single miss is normal
            if now - self.ok_at > FAULT_S:
                self.fault, self.value = True, None
            return False
        if self.fault:
            self.fault, self.since = False, now
        self.value, self.ok_at = v, now
        return True


pir = bump = light = temp = None
if c.soldered_pir:
    pir = Sensor("PIR", lambda: c.soldered_pir[0].motion, "pir_on", 0.05)
if c.msa311:
    bump = Sensor("Bump", lambda: c.msa311[0].acceleration, "bump_on", 0.05)
if c.veml7700:
    light = Sensor("Light", lambda: c.veml7700[0].lux, "light_on", 0.25)
if c.tmp102:
    temp = Sensor("Temp", lambda: c.tmp102[0].temperature, None, 2.0)
guards = [x for x in (pir, bump, light) if x]           # these can start the alarm
sensors = guards + ([temp] if temp else [])


def poll_all():
    """Ask every sensor that is due. Returns the ones with a new reading."""
    now = time.monotonic()
    return [x for x in sensors if x.poll(now)]


def faults():
    return [x.name for x in sensors if x.fault and x.on()]


def usable():
    return [x for x in guards if x.on() and not x.fault]


def problem():
    """Plain text for the app, "" when all is well."""
    bad = faults()
    if bad:
        return ", ".join(bad) + " not answering"
    if not guards:
        return "No alarm sensor connected"
    if not usable():
        return "All alarm sensors are switched off"
    return ""


# -- what the app shows ----------------------------------------------------------------------

state = [DISARMED]
alarms = [0]
last_reason = ["-"]
s.info("state", lambda: state[0])
s.info("problem", lambda: problem() or "None")
s.info("sensors", lambda: ", ".join(x.name for x in sensors) or "None")
s.info("temperature", lambda: temp.value if temp else None)
s.info("triggers", lambda: alarms[0])
s.info("last_trigger", lambda: last_reason[0])


# -- sound, button, light, Display -----------------------------------------------------------

lamp_now = [None]


def lamp(*rgb):
    if rgb != lamp_now[0]:
        lamp_now[0] = rgb
        btn.set_color(*rgb)


def beep(freq, ms):
    buzzer.play(freq, ms, int(number("volume", 0, 100, 60)))


def pressed():
    b = btn.read()
    return b is not None and b.press_event


shown = {}


def put(region, text, color=WHITE):
    if shown.get(region) != (text, color):
        shown[region] = (text, color)
        disp.set(region, text, color=color)


if disp:
    disp.native_text = False                            # the brain's 8x16 font: 18 letters a line
    disp.clear(0)
    disp.region("title", 5, 5, 150, 16, size=16, align="center")
    disp.region("big", 5, 25, 150, 32, size=32, align="center")
    disp.region("low", 5, 59, 150, 16, size=16, align="center")


def show(title, color, big=None, low=""):
    """Title, one big value (default: the temperature) and a line; a fault takes the line."""
    if not disp:
        return
    put("title", title, color)
    if big is None:
        big = "%.1f C" % temp.value if temp and temp.value is not None else ""
    put("big", big)
    bad = faults()
    if bad:
        low = "Check: " + (", ".join(bad) if len(bad) < 3 else "%d sensors" % len(bad))
    elif not usable():
        low = "No alarm sensor"
    put("low", low, AMBER if bad or not usable() else WHITE)


def enter(name):
    state[0] = name
    if disp:
        disp.backlight(0.1 if name == ARMED else 0.8)


# -- the steps: each one runs until something happens and returns the next one ---------------

def refuse():
    buzzer.tune(buzzer.BEEP_ERROR)
    show("Cannot arm", RED)
    for _ in range(3):
        lamp(255, 0, 0)
        c.sleep(0.15)
        lamp(0, 0, 0)
        c.sleep(0.15)
    pressed()                                           # forget presses made meanwhile


def disarmed():
    enter(DISARMED)
    while True:
        lamp(0, 60, 0)
        poll_all()
        if pressed():
            if usable():
                return EXIT
            refuse()
        show("Disarmed", GREEN, low="Press to arm" if last_reason[0] == "-"
             else "Last: " + last_reason[0])
        c.sleep(0.05)


def arming():
    enter(EXIT)
    n = int(number("exit_s", 0, 60, 10))
    t0 = time.monotonic()
    last = -1
    while True:
        t = time.monotonic() - t0
        if t >= n:
            break
        if int(t) != last:
            last = int(t)
            beep(600, 60)
        if t - last < 0.2:
            lamp(255, 120, 0)
        else:
            lamp(60, 30, 0)
        show("Leave now", AMBER, str(n - last), "Arming")
        poll_all()
        if pressed():
            return DISARMED
        c.sleep(0.05)
    if usable():
        return ARMED
    refuse()                                            # switched off or lost meanwhile
    return DISARMED


class Watch:
    """What "normal" looks like, learned each time the guard arms."""

    def __init__(self, now):
        self.t0 = now
        self.pir_ready = False
        self.bump_from, self.desk, self.samples = now + SETTLE_S, None, []
        self.relearn_light(now)

    def relearn_light(self, now):
        self.light_from, self.lux, self.hits = now + LIGHT_SETTLE_S, None, 0

    def moved(self, now):
        """PIR. It keeps reporting for a few seconds after you left, so it must go quiet first."""
        if not self.pir_ready:
            self.pir_ready = not pir.value or now > max(self.t0 + PIR_QUIET_S,
                                                        pir.since + PIR_WARM_S)
        return self.pir_ready and pir.value

    def bumped(self, now):
        """The desk moved more than the limit away from its learned position (gravity + tilt).
        The position follows very slow tilts, so a sagging shelf does not alarm."""
        if now < self.bump_from:
            return False
        a = bump.value
        if self.desk is None:
            self.samples.append(a)
            if len(self.samples) == 5:
                self.desk = [sum(v[i] for v in self.samples) / 5 for i in range(3)]
            return False
        if sum((a[i] - self.desk[i]) ** 2 for i in range(3)) ** 0.5 > number("bump_limit", 0.1, 10, 1.0):
            return True
        for i in range(3):
            self.desk[i] += 0.01 * (a[i] - self.desk[i])
        return False

    def light_jumped(self, now):
        """Brighter or darker than the learned light by the chosen factor, twice in a row.
        The learned light follows slowly, so dawn and dusk do not alarm."""
        if now < self.light_from:
            return False
        x = light.value
        if self.lux is None:
            self.lux = x
            return False
        hi, lo = max(x, self.lux) + LUX_FLOOR, min(x, self.lux) + LUX_FLOOR
        if hi / lo >= number("light_change", 1.2, 10, 2.0):
            self.hits += 1
            return self.hits >= 2
        self.hits = 0
        self.lux += (x - self.lux) * light.period / LIGHT_FOLLOW_S
        return False

    def forget(self, now):
        """A sensor that is off or faulty starts from scratch when it comes back."""
        if pir and (pir.fault or not pir.on()):
            self.pir_ready = False
        if bump and (bump.fault or not bump.on()):
            self.desk, self.samples = None, []
        if light and (light.fault or not light.on()):
            self.relearn_light(now)


def armed():
    enter(ARMED)
    lamp(40, 0, 0)
    buzzer.tune(buzzer.BEEP_OK)
    w = Watch(time.monotonic())
    warned, remind = "", 0
    while True:
        if pressed():
            return DISARMED
        new = poll_all()
        now = time.monotonic()
        w.forget(now)
        for sensor, test, why in ((pir, w.moved, "Movement"), (bump, w.bumped, "Bump"),
                                  (light, w.light_jumped, "Light")):
            if sensor in new and sensor.on() and test(now):
                last_reason[0] = why
                return ENTRY
        bad = problem()
        if bad != warned:                               # new fault, or repaired
            warned, remind = bad, now
            lamp(*((40, 20, 0) if bad else (40, 0, 0)))
            w.relearn_light(now)
        if bad and now >= remind:
            remind = now + REMIND_S
            w.bump_from = now + SETTLE_S
            beep(300, 150)
            c.sleep(0.25)
            beep(300, 150)
        show("Armed", RED)
        c.sleep(0.05)


def entry():
    enter(ENTRY)
    n = number("entry_s", 0, 30, 10)
    t0 = time.monotonic()
    on = False
    while True:
        t = time.monotonic() - t0
        if t >= n:
            return ALARM
        if pressed():
            return DISARMED
        if (int(t * 4) % 2 == 0) != on:
            on = not on
            lamp(255 if on else 0, 0, 0)
            if on:
                beep(1000, 80)
        show("Press to disarm", AMBER, str(int(n - t) + 1), last_reason[0])
        poll_all()
        c.sleep(0.05)


def alarm():
    enter(ALARM)
    alarms[0] += 1
    show("Press to stop", RED, "ALARM", last_reason[0])
    t0 = time.monotonic()
    limit = number("alarm_s", 5, 120, 20)
    k = 0
    while time.monotonic() - t0 < limit:
        if time.monotonic() - t0 >= k * 0.35:
            # Longer than the step: the next tone replaces this one, so a slow loop
            # (sensors, app) leaves no gap in the siren.
            beep(900 if k % 2 == 0 else 1400, 800)
            lamp(*((255, 0, 0) if k % 2 == 0 else (0, 0, 255)))
            k += 1
        if pressed():
            buzzer.stop()
            return DISARMED
        poll_all()
        c.sleep(0.05)
    buzzer.stop()
    return ARMED


STEPS = {DISARMED: disarmed, EXIT: arming, ARMED: armed, ENTRY: entry, ALARM: alarm}

buzzer.tune(buzzer.STARTUP)
print("[guard] up, sensors: %s, display: %s" % ([x.name for x in sensors], bool(disp)))
nxt = DISARMED
while True:
    nxt = STEPS[nxt]()
