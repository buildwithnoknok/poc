<!--
SPDX-FileCopyrightText: 2026 noknok (Christopher Houben)
SPDX-License-Identifier: CC-BY-SA-4.0
-->

# tools/sim: run noknok products on the PC

`fakebrain.py` fakes the brain (Conductor, LED Button, Knob, Buzzer, Display, LEDs 8x and 16x,
c.settings, the knob factory-reset hold and the third-party boards) with a fake clock, so a
`product.py` runs in seconds on the PC. Like CircuitPython, `time.localtime()` is UTC inside a run.
`test_products.py` drives every catalog product (23 on 6 Dec 2026) with scripted presses, knob turns,
app changes and sensor values.

```python
sim = Sim(buttons=2, knob=True, display=True, buzzer=True, leds16=True,   # leds=True: LEDs 8x
          epoch0=1796558400)              # wall clock (UTC) at sim time 0; leave out = no clock set
sim.tap(0, t=1.0)                         # press LED Button 0 at 1 s (sim.press(0, t, hold=1.3) to hold)
sim.turn(2.0, 3); sim.knob_tap(3.0)       # knob: 3 detents at 2 s, a press at 3 s (hold=... to hold)
sim.at(4.0, lambda: sim.settings.app_sets(color="#FF0000"))   # the app changes a setting
sim.leds16.status_["thermal_pct"] = 70    # what the LEDs 16x reports (None = no answer)
sim.run("scripts/<name>.py", seconds=10)
sim.log                                   # [(t, kind, detail)]; sim.where(kind, since, until) filters
```

Log kinds: `btnN.color`, `buzz` (freq, ms, volume), `tune`, `buzz.stop`, `disp.set` (region, text),
`disp.text`, `disp.rect`, `disp.backlight`, `disp.rotation`, `leds` / `leds16` (the whole frame),
`leds.bri` / `leds16.bri`, `leds.preset` / `leds16.preset`, `reset.warn` / `reset.wipe`.
Text that does not fit its region or the panel raises an error, as a too-long label would be cut off
on the module.

```
python tools/sim/test_products.py          # needs a brain-Pico clone next to poc, or:
NK_BRAIN=<path to a brain-Pico clone> python tools/sim/test_products.py
python tools/sim/test_fakebrain_api.py     # golden check: the fake brain matches noknok.py
python tools/sim/test_fuzz_products.py     # random-input sweep of the 13 exploration products (DEV-278) + 3 data products (DEV-281)
```

`test_fuzz_products.py` runs each of the 13 exploration products with the defaults, every setting at its
minimum, every setting at its maximum, random setting mixes and out-of-range numbers (`--runs N` of each,
default 4; the brain checks only a setting's type, not its range, so any LAN client can send `0` or `1e9`), each for `--seconds`
(default 120) of random taps, holds, knob turns, app setting changes and sensor values (extremes and
missing readings). A run fails when the product raises, stops by itself or draws text that does not fit.
The seed of a failing run is printed: replay it with `--seed S --only <product>`.
The three data products (Bus Stop Board, Weather Board, Power Price Board, DEV-281) are swept too, on the REAL brain library
`noknok_feeds` with a fake network that switches at random times between good recorded answers, no WiFi, timeouts, DNS
failure, low memory, HTTP errors, HTML / cut / empty bodies and recorded answers with random fields replaced by null, text or
empty values; a quarter of their runs have no clock (NTP never synced). They need brain-Pico (`NK_BRAIN`), like `test_products.py`.

```
```

**It uses the real brain library where it can.** With brain-Pico found, the constants (`BLACK`, `LANDSCAPE`, ...) come from the real `noknok.py`, and the data products use
the real `noknok_feeds.py` with RECORDED API answers (`brain-Pico/tools/fixtures/feeds/`) instead of
the internet. Without brain-Pico the tests that need it are skipped (CI sets `NK_REQUIRE_BRAIN=1`,
which turns a skip into a failure). Smart Alarm Maxi needs `c.clock`, which the brain library does not have since noknok.py 1.41 (DEV-337); its test is skipped with a note while the brain has no `Clock`, and runs again when `c.clock` returns.

**Golden check.** `test_fakebrain_api.py` parses the real `noknok.py` / `noknok_usb.py` and fails if
a fake offers a method, a parameter name, a default or a constant the real library does not have:
a product that passes the simulator must not crash on the brain because the fake was kinder.
When brain-Pico changes a driver API, fix `fakebrain.py` until it passes.

**CI** (`.github/workflows/validate-products.yml`): every pull request, every push to `main` and once
a day, against brain-Pico `main`. It runs the golden check, then all product tests, then the coverage
check below.

It checks LOGIC (state machine, timing on the fake clock, what is shown / played / lit, that text
fits its region by character count). It does NOT check I2C, real timing, or how the display looks.
Bench-test on a real brain before publishing.

## New product = a `test_*` function

Every product in `manifests/catalog.json` needs a logic test here; CI fails for a catalog product
whose script no test runs. Copy a `test_*` function, script the presses with `sim.tap` / `sim.press` /
`sim.turn` / `sim.at`, run the product with `script("<name>.py")`, check what it showed, played and
lit (`shown`, `seen`, `sim.where`), and add the function to the list at the bottom. To react to what
the product does (press the mole that just lit up), see `on_log` in `test_whack`. `NO_TEST_YET` held
the 6 products published before the rule; all have a test since 6 Dec 2026 and it stays empty.
