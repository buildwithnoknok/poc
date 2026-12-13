# SPDX-License-Identifier: MIT
# bus_stop_board.py - noknok Bus Stop Board  v1.1.0
#
# The next departures of a Swiss bus / tram / train stop on a noknok Display.
# Data: transport.opendata.ch (built on opentransportdata.swiss) through the brain library
# noknok_feeds (the product itself does no network I/O). Needs the home WiFi and internet.
#
#   Stop        type the stop name in the app (any spelling the timetable knows, e.g. "Zuerich, Bellevue").
#   Line        optional filter, e.g. "9,11" = only lines 9 and 11 (empty = all).
#   Walk time   minutes you need to reach the stop. Green = you can make it with time to spare,
#               yellow = hurry, grey = too late. The button LED shows the same for the first
#               departure you can still reach (green / yellow / red = none soon).
#   LED Button  short press = switch to the second stop (if set) or refresh now.
#
# Times are minutes until the real departure (scheduled time + delay). If the data cannot be fetched
# the last board stays on screen, greyed, with its age. Nothing is written to files.
# Needs the brain library noknok_feeds (brain-Pico, DEV-281). Factory reset = the brain's own gesture.

from noknok import Conductor
import noknok_feeds as nf
import time

GREEN, YELLOW, GREY, RED, WHITE = 0x30FF60, 0xFFD000, 0x707070, 0xFF3030, 0xFFFFFF     # display colours

c = Conductor()
c.enumerate()
if not (c.display and c.ledbutton):
    raise SystemExit("Bus Stop Board needs a Display and an LED Button - check wiring.")
d, btn = c.display[0], c.ledbutton[0]

s = c.settings
s.defaults({"stop": "Bern, Bahnhof", "stop2": "", "line": "", "walk_min": 3, "rows": 3,
            "refresh_s": 30, "timezone": "cet", "brightness": 80})
STD = {"cet": 1, "gmt": 0, "eet": 2}


def clamp(v, lo, hi, fallback):
    try:
        return max(lo, min(hi, int(v)))
    except Exception:
        return fallback


def lamp(rgb, f=1.0):
    k = clamp(s.get("brightness"), 5, 255, 80) * f / 255
    btn.set_color(int(rgb[0] * k), int(rgb[1] * k), int(rgb[2] * k))


def stop_name(i):
    return (str(s.get("stop2") if i else s.get("stop")) or "").strip()


which = [0]
feeds = nf.attach(c)
feeds.add("deps", nf.departures, every=clamp(s.get("refresh_s"), 20, 300, 30), station=stop_name(0) or "Bern, Bahnhof", limit=15)


def settings_changed(changed=None):
    i = which[0] if stop_name(which[0]) else 0
    which[0] = i
    feeds.update("deps", station=stop_name(i) or "Bern, Bahnhof")
    feeds.feeds["deps"].every = clamp(s.get("refresh_s"), 20, 300, 30)
    shown.clear()


s.on_change(settings_changed)
status = ["starting"]
nxt = [None]
s.info("stop_found", lambda: (feeds.get("deps") or {}).get("stop", stop_name(which[0])))
s.info("next_min", lambda: nxt[0])
s.info("status", lambda: status[0])
s.info("source", lambda: nf.SRC_DEPARTURES)

# Layout (landscape 160 x 80). The panel has rounded corners: everything stays inside a 5 px
# margin, the same safe area as Smart Alarm Maxi (x 5..155, y 5..75).
# Text is the Pico's 8x16 font drawn 1:1 (native_text off): crisp, 8 px per character.
# Any other size gets scaled and looks uneven (size 12 did); the module's own 8x8 font at
# 16 px is only 9 characters wide.
d.native_text = False
M = 5                                     # safe margin
ROW_Y = (23, 41, 59)                      # 3 departure rows under the header
d.clear(0)
d.region("head", M, M, 104, 16, size=16, align="left")       # stop name, 13 characters
d.region("clock", 115, M, 40, 16, size=16, align="right")    # "12:34"
for i, y in enumerate(ROW_Y):
    d.region("l%d" % i, M, y, 24, 16, size=16, align="left")      # line, 3 characters
    d.region("t%d" % i, 31, y, 80, 16, size=16, align="left")     # destination, 10 characters
    d.region("m%d" % i, 115, y, 40, 16, size=16, align="right")   # "12'" / "now" / "12:34"
d.region("msg", M, ROW_Y[0], 150, 16, size=16, align="left")      # notice in place of row 0, 18 characters
shown = {}
mode = [None]                             # "msg" or "rows": which boxes own row 0 right now


def row0_mode(m):
    """Row 0 is either one notice box or three cells. On a switch, wipe it and forget what was drawn."""
    if mode[0] != m:
        mode[0] = m
        d.set("msg")                      # wipes the full row-0 strip
        for k in ("msg", "l0", "t0", "m0"):
            shown.pop(k, None)


DEST_W = 10                               # characters in the destination box


def short_dest(dest, city):
    """Destination in 10 characters, the part a rider recognises (stop in Bern):
    'Bern Wankdorf, Bahnhof' -> 'Wankdorf'   (own city: the quarter)
    'Koeniz, Weiermatt'      -> 'Koeniz'     (other town: the town)
    'Bern, Zentrum Paul Klee'-> 'Zentrum'    (too long: cut at a word)"""
    d = dest.strip()
    low, c = d.lower(), city.lower()
    if c and (low.startswith(c + ",") or low.startswith(c + " ")) and len(d) > len(c) + 1:
        d = d[len(c) + 1:].strip()                # own city dropped, the rest is the quarter
    d = d.split(",")[0].strip() or d              # 'Wankdorf, Bahnhof' -> 'Wankdorf'; 'Koeniz, ...' -> 'Koeniz'
    if len(d) > DEST_W:
        cut = d.rfind(" ", 0, DEST_W + 1)
        d = d[:cut] if cut >= 4 else d[:DEST_W]
    return d


def put_row(i, line="", dest="", t="", col=WHITE):
    put("l%d" % i, line, col)
    put("t%d" % i, dest, col)
    put("m%d" % i, t, col)


def put(name, text, color=WHITE):
    """Redraw a region only when its text or colour changed (every draw is an I2C command)."""
    if shown.get(name) != (text, color):
        shown[name] = (text, color)
        d.set(name, text=text, color=color)


def line_filter():
    raw = str(s.get("line") or "")
    return {x.strip().lower() for x in raw.split(",") if x.strip()}


def render():
    data = feeds.get("deps")
    err = feeds.error("deps")
    age = feeds.age("deps")
    have_clock = nf.clock_ok()
    now = time.time()
    std = STD.get(str(s.get("timezone")), 1)
    stale = data is not None and (err is not None or (age is not None and age > 150))
    if data is None:
        put("head", (stop_name(which[0]) or "?")[:13], GREY)
        put("clock", "", GREY)
        row0_mode("msg")
        put("msg", "loading..." if err is None else ("no data: " + str(err))[:18], GREY if err is None else RED)
        for i in range(1, len(ROW_Y)):
            put_row(i)
        status[0] = "no data yet" if err is None else "error: %s" % err
        lamp((255, 0, 0), 0.3)
        nxt[0] = None
        return
    if have_clock:
        h, m = nf.local_hm(now, std)
        put("clock", "%02d:%02d" % (h, m), GREY if stale else WHITE)
    else:
        put("clock", "--:--", GREY)
    put("head", data["stop"][:13], GREY if stale else WHITE)
    city = data["stop"].split(",")[0].strip()
    walk = clamp(s.get("walk_min"), 0, 30, 3)
    flt = line_filter()
    nrows = clamp(s.get("rows"), 2, len(ROW_Y), len(ROW_Y))
    lines = []
    first_ok = None
    for r in data["rows"]:
        if flt and r["line"].lower() not in flt:
            continue
        mins = int((r["ts"] + r["delay"] * 60 - now + 30) // 60) if have_clock else None
        if mins is not None and mins < 0:
            continue
        lines.append((r, mins))
        if first_ok is None and mins is not None and mins >= walk:
            first_ok = mins
        if len(lines) >= nrows:
            break
    if not lines:
        row0_mode("msg")
        put("msg", "no departures", GREY)
    else:
        row0_mode("rows")
    for i in range(len(ROW_Y)):
        if i >= nrows or i >= len(lines):
            if i or lines:
                put_row(i)
            continue
        r, mins = lines[i]
        if mins is None:
            t, col = "--", GREY
        else:
            t = "now" if mins <= 0 else "%d'" % mins if mins < 60 else "%02d:%02d" % nf.local_hm(r["ts"] + r["delay"] * 60, std)
            col = GREY if (stale or mins < walk) else YELLOW if mins < walk + 2 else GREEN
        put_row(i, r["line"][:3], short_dest(r["to"], city), t, col)
    nxt[0] = first_ok
    if stale:
        status[0] = "stale: %s (%ds old)" % (err or "slow", age or 0)
        lamp((255, 0, 0), 0.3)
    else:
        status[0] = "ok, %ds old" % (age or 0)
        if first_ok is None:
            lamp((255, 0, 0), 0.6)
        elif first_ok < walk + 2:
            lamp((255, 180, 0))
        else:
            lamp((0, 255, 60))


print("[bus] up, settings=%s" % s.all())
lamp((60, 60, 60))
render()                                  # "loading..." at once: the FIRST fetch blocks 9-13 s on a real Pico (TLS handshake, bench 20 Nov 2026)
last_render = 0.0
while True:
    b = btn.read()
    if b is not None and b.press_event:
        if stop_name(1):
            which[0] = 1 - which[0]
            settings_changed()
        else:
            feeds.refresh("deps")
    if feeds.poll() is not None:
        last_render = 0.0
    t = time.monotonic()
    if t - last_render >= 1.0:
        last_render = t
        render()
    c.sleep(0.05)
