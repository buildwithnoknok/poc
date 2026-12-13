# smart_lamp_mini.py — noknok Smart Lamp Mini (Setup 3: USB LEDs + one LED Button)  v1.4.0
#
# The smallest lamp in the Smart Lamp family: a USB LEDs module for light and a
# single LED Button for everything else.
#
#   Button
#     - short press      -> next brightness level: off -> 1 -> 2 -> 3 -> 4 -> 5 -> off
#     - double click     -> SUNDOWN on / off: the lamp fades from the colour and
#                           brightness last set down to off over `sundown_minutes`
#                           (app setting, default 30). Both ways are acknowledged by
#                           5 flashes on the LEDs. A brightness / colour step ends it.
#     - hold (1 s)       -> next colour, ONE step per hold (release and hold again
#                           for the next one; the step happens at the 1-s mark so
#                           you see it while still holding)
#     - its RGB LED is dark by default; it lights in the lamp's colour while you press
#       and for 3 s after the last press / brightness / colour step, then goes dark
#
# Factory reset is not this script's job: hold the button while plugging in the
# power (code.py 0.18 boot-hold). Both of the button's gestures are ours.
#
# Settings (c.settings, shared with the noknok app's settings page): on,
# brightness (0-255), color (#RRGGBB), mode (light / sundown), sundown_minutes. The app may set any value; the button
# snaps to the next grid step above it — an off-grid brightness steps up to the
# next of the 5 levels, an off-palette colour steps to warm white first.
# Persistence is the Conductor's (runtime Store, never a file: DEV-18).
#
# The lamp drives EVERY connected USB LEDs module (c.leds = 8x, c.leds16 = 16x),
# so a second module for a brighter lamp works with no code change.
#
# v1.1.0: also runs on the noknok LEDs 16x (before, a 16x alone parked the product).
# v1.2.0: colour hold steps warm white + 11 hues (12 colours); neutral/cool white are gone.
# v1.3.0: the button LED is no longer lit all the time: only while pressed + 3 s after.
# v1.4.0: double click = sundown on/off (settings: mode, sundown_minutes). A single short
#         press now acts ~0.4 s after the release (it has to wait for a possible 2nd click).

from noknok import Conductor
import time

# ── Brightness levels: 5 steps, roughly perceptual (each ~1.5-2x the previous) ─
LEVELS = [20, 64, 120, 180, 255]

# ── Colour palette: 1 warm white + 11 hues = 12 (one step per hold, so keep it short) ─
WHITES = [
    (255, 175,  95),   # 0  warm white   (~2700 K), the only white (v1.2.0)
]
WARM_WHITE_INDEX = 0

def _hsv_hue(h):
    """Hue 0-360 at full saturation/brightness -> (r, g, b) 0-255. Integer maths,
    no libraries (keeps it light for CircuitPython)."""
    c = 255
    x = int(255 * (1 - abs((h / 60.0) % 2 - 1)))
    if   h < 60:  return (c, x, 0)
    elif h < 120: return (x, c, 0)
    elif h < 180: return (0, c, x)
    elif h < 240: return (0, x, c)
    elif h < 300: return (x, 0, c)
    else:         return (c, 0, x)

PALETTE = WHITES + [_hsv_hue(i * 360 // 11) for i in range(11)]   # 11 hues, ~33 deg apart -> 12 total

def rgb_to_hex(rgb):
    return "#%02X%02X%02X" % rgb

def hex_to_rgb(s, fallback=WHITES[0]):
    """'#RRGGBB' -> (r, g, b); anything malformed -> fallback (the app validates,
    the brain stores verbatim, we are the last line of defence)."""
    try:
        s = str(s).lstrip("#")
        return (int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16))
    except Exception:
        return fallback

def palette_index(rgb):
    """Index of rgb in the palette, or None if the app picked a free colour."""
    try:
        return PALETTE.index(tuple(rgb))
    except ValueError:
        return None

def next_level(current):
    """The next of the 5 levels above `current`, or None when the next step is
    'off' (current is at or above the top level)."""
    for lv in LEVELS:
        if lv > current:
            return lv
    return None


# ── Behaviour tuning ───────────────────────────────────────────────────────────
LONG_PRESS_S = 1.0     # button hold -> colour step
LOOP_SLEEP_S = 0.03
BUTTON_LIT_S = 3.0     # button LED stays lit this long after the last press / change
DOUBLE_CLICK_S = 0.4   # 2nd press this soon after a short press = double click (sundown)
FLASH_COUNT  = 5       # sundown acknowledgement: the LEDs flash this many times
FLASH_ON_S   = 0.12
FLASH_OFF_S  = 0.12

MODE_LIGHT   = "light"
MODE_SUNDOWN = "sundown"

# Defaults — same ids and values as the manifest's config_schema.
DEFAULTS = {
    "on": True,
    "brightness": LEVELS[2],
    "color": rgb_to_hex(WHITES[WARM_WHITE_INDEX]),
    "mode": MODE_LIGHT,
    "sundown_minutes": 30,
}


# ── Setup ──────────────────────────────────────────────────────────────────────
c = Conductor()
c.enumerate_all()      # both buses: the I2C button + the USB LEDs
c.load_roles()         # no roles in this product; harmless if the file is missing

button = c.ledbutton[0] if c.ledbutton else None
# ALL connected USB LEDs modules: the 8x (c.leds) and the 16x (c.leds16, v1.1.0).
# The 16x driver has the same API (set_brightness / set_all / off); its white
# die stays off here (set_all w=0), so the colours match the 8x.
lamps  = list(c.leds) + list(getattr(c, "leds16", []))

if not lamps:
    print("[smart_lamp_mini] FAILED: no USB LEDs module found")
    raise SystemExit("No USB LEDs module found - check wiring.")
if button is None:
    print("[smart_lamp_mini] WARNING: no LED Button found - app control only")

s = c.settings
s.defaults(DEFAULTS)

# Accessors that clamp — the app validates, the brain stores verbatim.
def lamp_on():    return bool(s.get("on"))
def brightness(): return max(0, min(255, int(s.get("brightness", LEVELS[2]))))
def color_rgb():  return hex_to_rgb(s.get("color"), WHITES[WARM_WHITE_INDEX])
def sundown_mode():    return str(s.get("mode", MODE_LIGHT)) == MODE_SUNDOWN
def sundown_minutes(): return max(1, min(120, int(s.get("sundown_minutes", 30))))

# A sundown fade is never resumed after a power cycle (a fade restarting at 3 am
# is worse than a lamp that is simply on): start in light mode.
if sundown_mode():
    s.set("mode", MODE_LIGHT)

print("[smart_lamp_mini] up: %d lamp module(s), button=%s, settings=%s"
      % (len(lamps), button is not None, s.all()))


# ── Button LED: lit only while pressed + BUTTON_LIT_S after (dict: exec-safe) ──
btn = {"until": None}      # monotonic time the button LED goes dark; None = dark
sd  = {"end": None}        # monotonic time the running sundown fade reaches off

def paint_button():
    """Button LED = the lamp colour while the lamp is on, dark while it is off."""
    if lamp_on():
        r, g, b = color_rgb()
        button.set_color(r, g, b)
    else:
        button.led_off()

def show_button(now):
    """Open (or extend) the lit window: lit now, dark BUTTON_LIT_S from now."""
    btn["until"] = now + BUTTON_LIT_S
    paint_button()

# ── Output (drive EVERY connected USB LEDs module + the button LED if lit) ─────
def apply_output(changed=None):
    """Push the current settings to the lamp(s) (and to the button LED while its
    lit window is open). Also the on_change target: the app changed something."""
    r, g, b = color_rgb()
    sd["end"] = None
    for lamp in lamps:
        if not lamp_on():
            lamp.off()
        elif sundown_mode():
            # The LEDs module runs the fade itself: from the stored brightness and
            # colour down to off over sundown_minutes (the settings stay untouched,
            # so "the last set colour and brightness" is still there afterwards).
            lamp.set_brightness(brightness())
            lamp.play_preset(lamp.PRESET_SUNDOWN, sundown_minutes(), r, g, b)
        else:
            lamp.set_brightness(brightness())
            lamp.set_all(r, g, b)
    if lamp_on() and sundown_mode():
        sd["end"] = time.monotonic() + sundown_minutes() * 60 + 5   # +5 s margin
    # The button LED is NOT a permanent status light (v1.3.0): it only lights while
    # a press-lit window is open (see show_button), and follows the lamp colour
    # inside that window. App-side changes never light it.
    if button is not None and btn["until"] is not None:
        paint_button()

def leave_sundown():
    """Any manual brightness / colour step ends a running sundown (steady light)."""
    if sundown_mode():
        s.set("mode", MODE_LIGHT)

def flash_ack():
    """Acknowledge a sundown command: the LEDs flash FLASH_COUNT times in the lamp
    colour (at least level 2 so it is seen even from a dim lamp). ~1.2 s, blocking:
    fine for a deliberate double click; c.sleep keeps the app channel served."""
    r, g, b = color_rgb()
    for _ in range(FLASH_COUNT):
        for lamp in lamps:
            lamp.set_brightness(max(brightness(), LEVELS[1]))
            lamp.set_all(r, g, b)
        c.sleep(FLASH_ON_S)
        for lamp in lamps:
            lamp.off()
        c.sleep(FLASH_OFF_S)

def toggle_sundown():
    """Double click: sundown on <-> off. ON starts the fade from the colour and
    brightness last set (the lamp comes on if it was off); OFF returns to the
    steady light at those values. Both are acknowledged with 5 flashes."""
    if sundown_mode():
        s.set("mode", MODE_LIGHT)
    else:
        s.set("mode", MODE_SUNDOWN)
        s.set("on", True)
        if brightness() < LEVELS[0]:
            s.set("brightness", LEVELS[0])
    flash_ack()
    apply_output()                      # starts the fade / restores the steady light
    print("[smart_lamp_mini] sundown -> %s" % ("on, %d min" % sundown_minutes()
          if sundown_mode() else "off"))

def end_of_fade():
    """The fade reached off on the module: mirror that in the settings so the app
    agrees and the next press starts from off. Colour and brightness stay as set."""
    s.set("mode", MODE_LIGHT)
    s.set("on", False)
    apply_output()
    print("[smart_lamp_mini] sundown finished -> off")

def step_brightness():
    """Short press: off -> level 1 ... level 5 -> off."""
    leave_sundown()
    if not lamp_on():
        s.set("on", True)
        s.set("brightness", LEVELS[0])
    else:
        nxt = next_level(brightness())
        if nxt is None:
            s.set("on", False)
        else:
            s.set("brightness", nxt)
    apply_output()
    print("[smart_lamp_mini] brightness -> %s" % (brightness() if lamp_on() else "off"))

def step_color():
    """Hold: one palette step. A free colour from the app is not in the palette:
    the first step goes to warm white instead of from an undefined position."""
    leave_sundown()
    idx = palette_index(color_rgb())
    idx = WARM_WHITE_INDEX if idx is None else (idx + 1) % len(PALETTE)
    s.set("color", rgb_to_hex(PALETTE[idx]))
    apply_output()
    print("[smart_lamp_mini] colour -> %s" % s.get("color"))


# ── Main loop ──────────────────────────────────────────────────────────────────
s.on_change(apply_output)   # app-side changes: repaint (called between our reads)
apply_output()              # reflect the restored settings immediately
if button is not None:
    button.led_off()        # the button LED starts dark (lit only by a press)

press_start = None
long_fired  = False
click_at    = None      # release time of a short press waiting for a possible 2nd click
second      = False     # the press in progress is the 2nd of a double click

while True:
    now = time.monotonic()
    st = button.read() if button else None   # edges auto-clear on read

    if st is not None:
        if st.press_event:
            press_start = now
            long_fired  = False
            second = click_at is not None and (now - click_at) <= DOUBLE_CLICK_S
            if second:
                click_at = None               # this press completes (or extends) the pair
            show_button(now)                  # lit from the first touch
        if st.pressed:
            btn["until"] = now + BUTTON_LIT_S # held: keep it lit, 3 s run from the release
        # Long hold: fire ONCE at the 1-s mark, then wait for the release.
        if (st.pressed and press_start is not None and not long_fired
                and (now - press_start) >= LONG_PRESS_S):
            long_fired = True
            if second:                        # click + hold: the click still counts
                second = False
                step_brightness()
            if lamp_on():                     # nothing to see while off
                step_color()
        if st.release_event:
            btn["until"] = now + BUTTON_LIT_S # the 3 s run from the release
            if long_fired:
                pass                          # a hold already did its job
            elif second:                      # click, click -> sundown on / off
                second = False
                toggle_sundown()
            else:                             # first short press: wait for a 2nd click
                click_at = now
            press_start = None

    # No 2nd click came in time -> it was a single short press: next brightness.
    if click_at is not None and (now - click_at) > DOUBLE_CLICK_S:
        click_at = None
        step_brightness()
        btn["until"] = time.monotonic() + BUTTON_LIT_S   # 3 s from the change itself

    # The sundown fade reached off on the module: mirror it in the settings.
    if sd["end"] is not None and time.monotonic() >= sd["end"]:
        end_of_fade()

    # Lit window over -> button LED dark (a step already repainted it above).
    if button is not None and btn["until"] is not None and now >= btn["until"]:
        btn["until"] = None
        button.led_off()

    c.sleep(LOOP_SLEEP_S)   # also services the app channel (settings changes arrive here)
