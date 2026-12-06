<!--
SPDX-FileCopyrightText: 2026 noknok (Christopher Houben)
SPDX-License-Identifier: CC-BY-SA-4.0
-->

# tools/sim: run noknok products on the PC

`fakebrain.py` fakes the brain (Conductor, LED Button, Knob, Buzzer, Display, LEDs 16x, c.settings,
c.clock and the third-party boards) with a fake clock, so a `product.py` runs in seconds on the PC.
`test_products.py` drives 18 catalog products (the 13 of DEV-278, the 3 data products of DEV-281,
the Quiz/Duel games and Smart Alarm Maxi) with scripted presses and sensor values.

```
python tools/sim/test_products.py          # needs a brain-Pico clone next to poc, or:
NK_BRAIN=<path to a brain-Pico clone> python tools/sim/test_products.py
python tools/sim/test_fakebrain_api.py     # golden check: the fake brain matches noknok.py
```

**It uses the real brain library where it can.** With brain-Pico found, `c.clock` is the real
`noknok.Clock` code (time zones, summer time, "clock not set before NTP") running on the fake clock,
the constants (`BLACK`, `LANDSCAPE`, ...) come from the real `noknok.py`, and the data products use
the real `noknok_feeds.py` with RECORDED API answers (`brain-Pico/tools/fixtures/feeds/`) instead of
the internet. Without brain-Pico the tests that need it are skipped (CI sets `NK_REQUIRE_BRAIN=1`,
which turns a skip into a failure).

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
lit (`shown`, `seen`, `sim.where`), and add the function to the list at the bottom. The products
published before this rule are listed in `NO_TEST_YET`; that list may only shrink.
