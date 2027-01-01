# Changelog - poc (product manifests and scripts)

Newest first. One entry per version bump, written in the same commit as the bump. Format:
`## <version> - <date>` then `- DEV-xx - what changed and why. Breaking: yes/no.`
Convention: Confluence "Development Conventions" (SD space, page 120160257).

## main takes signed products only (CI, no product change) - 2027-01-01

- DEV-59 - the check `signatures` now runs on every branch, and a GitHub rule refuses every commit for `main` on which it
  did not pass, with no exception. It also fails for a file in `scripts/` that no manifest lists and for a catalog
  entry that does not point to a manifest in `manifests/` (`tools/check_signed_files.py`). To publish: push a branch,
  wait for green, push the same commit to `main` (README "How a change reaches main"). Breaking: yes, a direct push to
  `main` of an unchecked commit is refused. No product version change.

## smart-alarm-maxi 1.1.1 - 2026-12-30

- DEV-485 - Smart Alarm Maxi no longer stops when the menu "Tone" is opened. It used `str.capitalize()`, which Python on a computer
  has and the brain's CircuitPython does not. Breaking: no.
- DEV-485 - `tools/validate_product.py` (and so the check on every pull request) refuses string methods the brain does not have:
  `capitalize`, `title`, `zfill`, `ljust`, `rjust` and 15 more, each with what to write instead. The list was read from a Pico 2 W with
  CircuitPython 11.0.0. All other catalog products are free of them. Breaking: only for a product that would stop on the brain.

## tools (dev_install) - 2026-12-28

- DEV-482 - `tools/dev_install.py --pair` pairs the computer with a brain in setup mode; later installs are signed, so they
  work on a brain that was set up with the app. Clear messages when the computer is not paired, when the address is not a brain,
  and when GitHub still serves the old file after a push. Unpaired and older brains work as before. New page:
  Ecosystem `software/own-product.md`. Breaking: no.

## Every product is signed by noknok (no product change) - 2026-12-28

- DEV-422 - each of the 24 manifests has its signature file (`manifests/<product>.json.sig`). A changed product needs a new
  signature before it reaches main: the check `signatures` now fails without one. No product version change. Breaking: no.

## Product review: REVIEW flags and the `network` list - 2026-12-26

- DEV-403 - `tools/validate_product.py` prints `REVIEW` lines for what a person must look at: the WiFi password file,
  the data folder, the Store, `microcontroller.nvm`, brain internals, files, and internet hosts the manifest does not
  list. A flag never fails the check. New checklist `docs/product-review.md`, test fixture
  `tools/fixtures/review-flags/`. New manifest field `network` (schema in Ecosystem) added to Bus Stop Board, Weather
  Board, Power Price Board and Smart Alarm Maxi (empty list: it only reads its own WiFi state). No product version
  change, no script change. Breaking: no.

## Signature check (CI, no product change) - 2026-12-24

- DEV-401 - new check `signatures` on every pull request and push: does each product match its signature
  (`manifests/<product>.json.sig`)? No product is signed yet, so a missing signature is only a warning. A wrong one
  fails. Tool: brain-Pico `tools/signing/ci_verify.py`. Breaking: no.

## tools (dev_install) - 2026-12-23

- DEV-365 - `tools/dev_install.py` takes only the raw https URL of a pushed manifest, no local file any more: brain software
  0.87 installs nothing without a manifest it can read itself, and refuses a file without `size` and `sha256`
  (`--fix-hashes` fills them in). The catalog is unchanged: all 24 products have both. Breaking: yes, for calls with a local file.

## tools (dev_install) - 2026-12-21

- DEV-356 - `tools/dev_install.py` says what to do when the brain answers `controls off`: brain software 0.81 and newer
  takes a product over the network only with `NOKNOK_APP_CONTROLS = 1` in its `settings.toml`. Breaking: no.

## Product build on mpy-cross 11.0.0 (tools, no product change) - 2026-12-19

- DEV-357 - the brain is pinned to CircuitPython 11.0.0 (D-044), so the product precompile follows: CI
  (validate-products) now rebuilds every `.mpy` with the official Linux mpy-cross 11.0.0, and
  `tools/build_product_mpy.py` expects 11.0.0 (10.3.1 is still accepted: same mpy v6.3, byte-identical output, so
  no `.mpy` file changes). README and `validate_product.py` messages name 11.0.0. Breaking: no.

## smart-alarm-maxi 1.1.0, fakebrain 1.4.0 - 2026-12-16

- DEV-370 - Smart Alarm Maxi: menu entry "Clock" sets the time by hand (1-min steps, fast turn 10 min), with or without WiFi. A time set by hand is always accepted and kept by the brain as an offset to internet time (for example 2 minutes ahead on purpose): it survives internet syncs and, with WiFi, power cuts. It shows in AMBER digits and the app's info row says "(set by hand, +2 min)"; turning the clock back to the internet time makes it white again. The product also tells the clock its time zone, so the app's "Set time" uses the same zone. Needs brain noknok_clock 1.2.0; older brains show "Update brain" and keep working as before. Manual text (`controls[]`) and the clock help updated. `tools/sim/fakebrain.py` 1.4.0 runs the REAL `noknok_clock` module (the Smart Alarm logic test had been skipped since noknok.py 1.41 moved the clock out, DEV-337, and runs again), `Sim(ntp=False)` for brains without internet. +3 scenarios in `test_products.py`. Breaking: no.

## Data products in the random sweep (tools, no product change) - 2026-12-13

- DEV-281 - `tools/sim/test_fuzz_products.py` now also sweeps Bus Stop Board, Weather Board and Power Price Board with random
  network failures (no WiFi, timeout, DNS, low memory, HTTP errors, HTML / cut / empty bodies, recorded answers with random
  fields set to null / text / empty) and with no clock. Against noknok_feeds 0.3.0 Weather Board crashed on null or text values
  from Open-Meteo (3 of 11 runs); brain-Pico noknok_feeds 0.3.1 fixes it in the library, so the products need no change
  (all 3 pass 19 runs x 300 s plus 3 more seeds). Breaking: no.

## Display text that did not fit - 2026-12-13

- DEV-278 - a new random-input sweep (`tools/sim/test_fuzz_products.py`, in CI) found three products whose Display line could be 11 characters where 10 fit at size 16, so the module cut off the last character: Spirit Level (`-62.6 +10.4` -> whole degrees from 10 degrees: `-63 +10.4`), Reaction Duel (`best 1536ms` -> `best 1.54s` from one second) and Plant Climate Monitor (`min -40.0 C` -> `lo -40.0 C`, `hi` for the maximum). spirit-level, reaction-duel and plant-climate-monitor 1.0.4. Breaking: no.

## Power blocks without supply - 2026-12-13

- DEV-363 - every manifest's `power` block now holds only the plain figures of its modules (`min_v`, `typ_a`, `peak_a`, `estimate`): the rounded `supply` recommendation is gone, the app works it out from `peak_a` (Ecosystem product-manifest.md, "Where rounding happens"; schema 1.3.0). Regenerated with Ecosystem `power_block.py --write`; every product and multi-file-test bumped one patch (e.g. button-light 1.0.4, smart-alarm-maxi 1.0.7, smart-lamp-maxi 1.1.5). Scripts unchanged. Breaking: no (nothing on the brain reads the block; old manifests with `supply` still validate).

## All catalog products precompiled - 2026-12-13

- DEV-364 - every catalog product now ships like Smart Alarm Maxi (ADR-015): the source moved to `scripts/src/<product>.py`, `scripts/<product>.py` is a one-line stub that imports `<product>_core.mpy` (mpy-cross 10.3.1), and the compact `<product>_core.py` sits next to it. Manifests list both files with size / sha256 and `requires: ["files"]`; each product version is bumped one patch (button-light 1.0.3, desk-guard 2.0.5, smart-lamp 2.0.2, smart-lamp-maxi 1.1.4, smart-lamp-mini 1.4.2, bus-stop-board 1.1.2, all others x.y.2). The products behave exactly as before and need less brain memory. `tools/build_product_mpy.py --all` builds every product, `--check-all` (now in the pull request check) rebuilds every `.mpy` and fails on any difference, a non-stub catalog product or a `.mpy` without source. The validator and the logic tests read the core source. Breaking: yes for brains before code.py 0.65 and apps that send only `script_url`: they install the stub alone; `requires: ["files"]` makes current apps refuse such a brain with "update the brain".

## desk-guard 2.0.4 - 2026-12-12

- DEV-372 - the product is now called **Room Guard** (it hangs on a wall and watches a room). New name and description in the manifest, script 2.0.2 with the new name in its messages. The id `desk-guard-v1`, the file names and the URLs are unchanged, so devices already set up keep working; older entries below use the old name. Breaking: no.

## CI (validate-products) - 2026-12-10

- DEV-369 - the `validate-products` check now also runs Ecosystem `software/tools/power_block.py --check` on every product manifest: changing `modules_required` / `modules_optional` without regenerating the `power` block fails the check. Fix with `power_block.py --write manifests/<product>.json` and bump the product version. Breaking: no.

## desk-guard 2.0.3 - 2026-12-10

- DEV-360 - a new setup works again: the 2.0.0 to 2.0.2 manifest had grown to 6.2 KB and the brain ran out of memory while reading it during setup, so it went back to its setup hotspot. The manifest is compact now (4.2 KB, shorter texts, same settings); the script stays 2.0.1. `tools/validate_product.py` refuses a manifest over 5500 bytes. Breaking: no.

## desk-guard 2.0.2 - 2026-12-10

- DEV-360 - the app shows the guard's state, problem, sensors, temperature and last trigger at the top of the settings page instead of below all settings. Manifest only, the script stays 2.0.1. Breaking: no.

## desk-guard 2.0.1 - 2026-12-10

- DEV-360 - the siren no longer has gaps between its two tones: each tone now lasts until the next one replaces it. Reading the sensors and answering the app made the loop slower than the 300 ms tone. Breaking: no.

## desk-guard 2.0.0 - 2026-12-10

- DEV-360 - Desk Guard guards with the sensors you have. It needs a Buzzer and an LED Button; the PIR, the MSA311 accelerometer, the VEML7700 light sensor (new), the TMP102 temperature sensor (new) and a noknok Display (new) are optional, in any combination. Before, it stopped after three tries when the PIR or the MSA311 was missing, or when the PIR was on bus B. New: a sudden light change starts the alarm (`light_on`, `light_change`; slow daylight does not), the temperature is shown and never alarms, the Display shows state, countdown, trigger and faults, the app shows the sensors found and any problem. Fixed: a sensor that stops answering while armed is reported (two low beeps every minute, amber glow, name in the app) and the others keep guarding; the PIR must go quiet after arming, so leaving the room is no false alarm; it refuses to arm without a working alarm sensor; "Alarms since power-on" counts sirens only; the PIR is found on either bus; the assembly guide says how to split the boards over the buses. Logic tests rewritten (all board combinations, every trigger, faults). Breaking: no (existing settings are kept).

## tools (validator, simulator) - 2026-12-10

- DEV-360 - `tools/validate_product.py` knows the manifest fields of Ecosystem schema 1.2.0: `modules_optional` (a type is required or optional, not both; firmware minimums allowed) and `address` of a third-party board (one the board can have, count 1; for a board without an ID the script must use the same address). `tools/sim` (fakebrain 1.3.0): a list for every third-party type like the real library, boards without an ID (`Sim(unknown=...)`) and `tp.assign()`. Breaking: no.

## all product manifests (power blocks) - 2026-12-10

- DEV-216 - Every product manifest now carries a generated `power` block (Ecosystem schema 1.1.0, module registry 2.2.0, `software/tools/power_block.py --write`): which charger the app should recommend. Products with a USB LEDs module (Smart Lamp, Smart Lamp Mini, Smart Lamp Maxi, Smart Alarm Maxi, Multicolor Lamp 16x, Breathing Guide) recommend 5 V / 2 A with USB-PD recommended; Whack-a-Mole (10 buttons) 5 V / 1.5 A; all others 5 V / 1 A. All values are estimates for now (`estimate: true`) until the module currents are measured. Each manifest gets a patch version bump: breathing-guide 1.0.1, bus-stop-board 1.1.1, button-light 1.0.2, desk-guard 1.0.1, dice-roller 1.0.1, focus-timer 1.0.1, light-meter 1.0.1, metronome 1.0.1, morse-tapper 1.0.1, multi-file-test 1.0.1, multicolor-lamp-16x 1.0.1, plant-climate-monitor 1.0.1, power-price-board 1.0.1, puzzle-box 1.0.1, quiz-buzzers 1.0.1, reaction-duel 1.0.1, smart-alarm-maxi 1.0.6, smart-lamp-maxi 1.1.3, smart-lamp-mini 1.4.1, smart-lamp 2.0.1, spirit-level 1.0.1, stopwatch 1.0.1, weather-board 1.0.1, whack-a-mole 1.0.1. Scripts unchanged. Breaking: no (the brain ignores the block).

## tools (dev_install) - 2026-12-10

- DEV-271 - `tools/dev_install.py` gives one plain line instead of a Python traceback when the brain cannot be reached ("Cannot reach a brain at <ip> (<reason>). Check the IP or name and that this computer is on the same WiFi as the brain.", exit 1), when something else answers (a router page: "not like a noknok brain"; an HTTP error), and when the manifest file or URL cannot be read (exit 2). New offline self-test `tools/test_dev_install.py`, run in CI. Breaking: no.

## tools (validator) - 2026-12-10

- DEV-270 - `tools/validate_product.py` no longer lets dynamic imports through: `__import__`, `exec`, `eval`, `compile` (called, or just named), `__builtins__`, and imports of `importlib` / `builtins` are now errors (Bob found `__import__('socket')`, `importlib.import_module('wifi')` and `exec('import socket')` passing with exit 0). Module methods such as `re.compile` stay allowed. No catalog product uses any of these; all 23 still pass. Two new self-tests. Breaking: no (only for a maker script that used them).

## bus-stop-board 1.1.0 - 2026-12-09

- Readable board (Christopher, bench). Text was drawn at size 12, which the Pico squashes from its 8x16 font (uneven, "skewed" letters), and the rows ran from x=0/y=0 into the Display's rounded corners. Now: the 8x16 font 1:1 (`d.native_text = False`, size 16), everything inside the same 5 px safe area as Smart Alarm Maxi (x 5-155, y 5-75), header + 3 rows, each row split into line / destination / minutes boxes (minutes right-aligned). Destinations are shortened to what a rider recognises in 10 characters ("Bern Wankdorf, Bahnhof" -> "Wankdorf" at a stop in Bern, "Koeniz, Weiermatt" -> "Koeniz", cut at a word). Setting `rows` is now 2-3 (default 3); a saved 4 shows 3. Simulator test rewritten (safe area, one text size, 3 rows, old rows=4). Breaking: no.

## tools (precompiled products) - 2026-12-07

- DEV-340 follow-up (Tom's conditions) - Smart Alarm Maxi ships PRECOMPILED: the brain runs `scripts/smart_alarm_core.mpy`, whose open source is `scripts/smart_alarm_core.py` (generated from `scripts/src/smart_alarm_maxi.py`). CI now downloads the official Linux mpy-cross 10.3.1 and runs `tools/build_product_mpy.py --check`: the committed .py must be the same program as the source, and compiling it must give the committed .mpy byte for byte. The validator refuses an .mpy that is not format 6 (mpy-cross 10.3.1 / CircuitPython 10.x). README section "Precompiled products". Policy for other products and makers: DEV-347. Product files unchanged. Breaking: no.

## smart-alarm-maxi 1.0.5 - 2026-12-07

- DEV-340 - Smart Alarm Maxi no longer makes the brain deaf on WiFi or crash with MemoryError a few seconds after it starts (code.py 0.73, Pi4RFID). Cause: the brain compiled the 46 KB script on the Pico; the compiler's name table (one slot per distinct name / short string, 396 here, 305 in Smart Lamp Maxi) needs a 4 KB block above 389 entries, and the brain heap has none. Now the body ships precompiled: `product.py` is a one-line stub (`import smart_alarm_core`) and the manifest installs `smart_alarm_core.mpy` (mpy-cross 10.3.1, like the brain's own libraries); the readable source is `scripts/smart_alarm_core.py` (generated from `scripts/src/smart_alarm_maxi.py`). New `tools/build_product_mpy.py` builds and `--check`s it; the validator now runs the safety checks on the source next to an .mpy; `.mpy` is binary in `.gitattributes`. Also slimmer at run time: the clock is read once a second (was 22 x per second), the display repaints only on change, the main loop is split into small functions, palette and tones are computed / decoded on demand instead of kept as 64 + 50 tuples, 20 named constants written out as numbers (RAM and compile memory). The manifest is smaller (7.0 KB -> 5.1 KB): its download in the TLS run failed with MemoryError above ~6 KB; `requires` now includes `files` (brains before 0.65 cannot install a multi-file product). Features and settings unchanged. `tools/sim/test_products.py` runs `smart_alarm_core.py`. Breaking: no.

## smart-lamp-mini 1.4.0 - 2026-12-06
- Sundown: a double click on the LED Button switches it on or off. The LEDs flash 5 times to confirm (both ways), then the LEDs module fades the lamp from the colour and brightness last set down to off over `sundown_minutes` (new app setting, 5-60 min, default 30; a `mode` setting lets the app start and stop it too). A second double click, or any brightness / colour step, ends it and returns to the steady light at the stored values; when the fade finishes the lamp is off and the app agrees, colour and brightness stay as set. From off, a double click turns the lamp on and starts the fade. A power cycle never resumes a fade. Side effect: a single short press now acts about 0.4 s after you let go (it waits for a possible 2nd click); a click followed by a hold still does both. 16 new simulator checks. Breaking: no.

## smart-lamp-mini 1.3.0 - 2026-12-06
- The button LED is no longer lit all the time. It is dark by default, lights in the lamp colour when the button is pressed, follows any brightness or colour step, and goes dark 3 s after the last press. Changes from the app do not light it. The `controls` line for the button LED says so. Simulator tests added (dark at start, lit on press, dark after 3 s, app change leaves it dark, colour step repaints it). Breaking: no.

## smart-lamp-mini 1.2.0 - 2026-12-06
- Colour hold now steps ONE warm white plus 11 hues (12 colours total); neutral white and cool white are removed. A neutral/cool white saved earlier is not in the palette, so the next hold goes to warm white first. Bench (Christopher, LEDs 16x): 1 s hold steps colours, app settings page works. Breaking: no.

## smart-lamp-mini 1.1.0 - 2026-12-06
- Smart Lamp Mini also runs on the noknok LEDs 16x (type 0x06), alone or next to an 8x module. Before, a 16x on its own left the lamp with no LEDs module, it crashed three times and parked (`no USB LEDs module found`). The script now drives `c.leds` + `c.leds16`; the 16x white die stays off, so the colours match the 8x. Simulator test added (16x alone: warm white on 16 LEDs, brightness steps 120 > 180); all products pass `validate_product.py` and `test_products.py`. Not yet bench-proven on the lamp itself (Mini has never run on hardware, DEV-72). Breaking: no.

## tools/sim (fakebrain 1.2.1) - 2026-12-06

- DEV-339 - the simulator follows brain-Pico noknok.py 1.41, which took `noknok.Clock` / `c.clock` out again (DEV-337). `c.clock` and the fake `noknok.Clock` / `clock` exist only while the real `noknok.py` has them, the golden check asserts exactly that, and the Smart Alarm Maxi test is skipped with a note (and no longer counts as a missing brain under `NK_REQUIRE_BRAIN`) until DEV-296 comes back. README updated. Brain library untouched, products unchanged. Breaking: no.

## tools/sim (fakebrain 1.2.0) - 2026-12-06

- DEV-297 - every catalog product now has a logic test: Button Light, Whack-a-Mole, Smart Lamp Mini, Smart Lamp (Midi), Multicolor Lamp 16x and Smart Lamp Maxi got theirs, and `NO_TEST_YET` is empty (keep it so). The simulator gained what they need: the noknok LEDs 8x (`Sim(leds=True)`, same class tree as `noknok_usb.NoknokLEDs`), the LEDs 16x `status()` with the real dict (temperature, thermal / USB-power dimming and cuts, `None` = no answer), the knob factory-reset hold (`c.check_factory_reset`), and `time.localtime()` / `time.mktime()` in UTC like CircuitPython, so a product doing its own time-zone maths gets the same answer on a desk PC and in CI. The golden check covers the 8x too. No product changed. Breaking: no.

## tools/sim (fakebrain 1.1.0) - 2026-12-06

- DEV-297 - the PC product simulator runs in CI (`validate-products` workflow, the same job as the validator, plus a daily run) against the brain library from brain-Pico `main`. New `tools/sim/test_fakebrain_api.py`, a golden check: every method, parameter name, default and constant of the fake brain must exist in the real `noknok.py` / `noknok_usb.py` (it found and fixed seven differences, among them a fake `buzzer.beep()` and `button.is_pressed()` that do not exist on the brain, and renamed parameters). `c.clock` in the simulator IS the real `noknok.Clock` code on the fake clock, and `noknok_feeds` uses it too, so the sim and the brain cannot disagree on time zones and summer time. `Settings.set` returns changed / rejected like the real one; the display model knows `native_text` and `rotation`. New logic test for Smart Alarm Maxi (alarm, wake-up light, snooze, summer-time switch, four zones, no NTP, portrait). Rule: a product in the catalog needs a `test_*` function, CI fails otherwise; the six products published before the rule are listed in `NO_TEST_YET` (the list may only shrink). Breaking: no (products unchanged).

## smart-lamp-maxi 1.1.2, smart-alarm-maxi 1.0.4 - 2026-12-06

- DEV-296 (redo after the DEV-337 revert) - both take local time from the brain's shared clock `noknok_clock` (brain-Pico code.py 0.72; it is no longer `c.clock` in noknok.py). With it the brain re-syncs NTP every 6 h, so a lamp running for weeks no longer drifts; same zones, same answers. On an older brain Smart Lamp Maxi keeps using its own zone code, Smart Alarm Maxi shows UTC as before (1.0.3 already did on brains without the clock). Bench: Pi4RFID, Smart Lamp Maxi 1.1.2 on code 0.72, 5 of 5 power cycles reachable, re-sync seen in the log. Compact copy of Smart Alarm Maxi regenerated, hashes updated. Breaking: no.

## smart-alarm-maxi 1.0.3 - 2026-12-05

- DEV-296 - Smart Alarm Maxi takes local time from `c.clock` (brain-Pico noknok.py 1.40): the time-zone / summer-time code moved into the brain library, and the brain now re-syncs NTP every 6 h, so a clock running for weeks no longer drifts. Same zones, same answers. On a brain library older than 1.40 the clock shows UTC until the brain is updated. Compact copy regenerated, hashes updated. Breaking: no.

## Products + tooling - 2026-12-04 (DEV-120)

- DEV-120 - multi-file products. Every manifest's `files[]` entry now carries `size` and `sha256` (all 24 manifests filled in): the brain (code.py 0.65+) reads the manifest itself and refuses a file that does not match. `tools/validate_product.py`: new `--fix-hashes` writes them (only the files[] block of the manifest is rewritten; hashes are over the committed bytes, so a Windows CRLF checkout gives the same value); new `files` checks (every entry present and matching, names the brain does not use, at most 8 files / 128 KB, an .mpy only next to its .py source, helper .py files get the same safety checks as product.py); more than one file derives `requires: files` (brains before 0.65 install product.py only). `tools/dev_install.py`: downloads every file for the check, sends `manifest_url` when `--manifest` is a raw URL (needed for more than one file), and explains `NOKNOK_DEV_SOURCES` when the brain refuses a fork as `source_not_allowed`. New test product `multi-file-test-v1` (NOT in the catalog): product.py + helper `mf_colors.py` + data file `mf_colors.json`. `.gitattributes`: `*.bmp binary`. Validator tests 30 -> 40. Needs the Ecosystem schema with `size` / `sha256` (same day). Breaking: a manifest without size / sha256 now fails the validator.

## catalog 2.9.0 - 2026-11-26

- DEV-281 - three data products listed in the catalog: bus-stop-board-v1, weather-board-v1, power-price-board-v1. They need the brain library `noknok_feeds` (brain-Pico, merged) and the home Wi-Fi (`needs: ["internet"]`). Prototype listing: bench-proven only on weak Wi-Fi, not yet compared with the SBB app at a real stop. Breaking: no.

## Products + tooling - 2026-11-25 (DEV-278, DEV-281)

- DEV-278 - 13 new products on main (listed in catalog 2.8.0 below): Quiz Buzzers, Reaction Duel, Focus Timer, Puzzle Box, Breathing Guide, Plant Climate Monitor, Desk Guard, Metronome, Dice Roller, Stopwatch, Morse Tapper, Spirit Level, Light Meter (manifest + script each, v1.0.0). Each script read by Sue before merge; validator 0 errors. They enter the catalog only with the catalog PR after the bench PASS per product (Bob). Breaking: no.
- DEV-281 - `tools/sim/`: the PC product simulator (fake brain + fake clock + scenario tests, 23 groups) moved here from the exploration repo; new products get a logic test before the bench. Breaking: no.
- DEV-281 - `tools/validate_product.py`: third-party boards no longer get "no firmware minimum" warnings (the authoring guide says to leave them out; naming one in `module_firmware` is now a warning); importing `noknok_feeds` is a review warning and an ERROR unless the manifest says `"needs": ["internet"]` (needs the schema field from Ecosystem PR 5); the three data products now say needs internet. Breaking: no.

## catalog 2.8.0 - 2026-11-25

- DEV-278 - thirteen new products, each added by its own pull request (manifest + script); this entry lists them in the catalog. noknok modules only: quiz-buzzers-v1, reaction-duel-v1, focus-timer-v1, puzzle-box-v1, breathing-guide-v1, metronome-v1, dice-roller-v1, stopwatch-v1, morse-tapper-v1. With third-party Qwiic / Stemma QT boards (manifest `thirdparty: true`, library `noknok_thirdparty` from DEV-248): plant-climate-monitor-v1, desk-guard-v1, spirit-level-v1, light-meter-v1. Merge this PR LAST and delete the line of any product that was not merged. All pass `validate_product.py` against current main (DEV-268 `requires`; warnings only: no firmware minimum for third-party types). The three data products (bus-stop-board, weather-board, power-price-board) are NOT in this entry: they need the brain library `noknok_feeds` (brain-Pico PR 6, DEV-281). Breaking: no.

## Scripts - 2026-11-23 (DEV-258)

- DEV-258 - `scripts/button_light.py`: SPDX licence header (MIT) and its own description; the header still described it as the brain-Pico bench product it started from. Found by the validator on the first maker-upload test. Comment-only change, no behaviour change. Breaking: no.

## Manifests + tooling - 2026-11-20 (DEV-268)

- DEV-268 - manifests no longer carry `brain_type` (deprecated in the Ecosystem schema: it named a board, not a need). The five products with a USB LEDs module (Smart Lamp, Smart Lamp Mini, Smart Lamp Maxi, Smart Alarm Maxi, Multicolor Lamp 16x) now say `"requires": ["usb_host"]`; Button Light and Whack-a-Mole need nothing beyond I2C. `tools/validate_product.py`: `requires` must not leave out `usb_host` when a `usb_*` module is required (error), a capability twice is an error, a leftover `brain_type` is a warning; `derived_requires()` / `effective_requires()` give the rule the app uses too. Tests +6 (28). Product versions unchanged (nothing a customer sees changes; the app never read `brain_type`). Breaking: no.

## Tooling - 2026-11-18 (DEV-259)

- DEV-259 - `tools/dev_install.py`: a maker puts a product that is not published yet onto their OWN brain (already set up with the app, on home WiFi): `python tools/dev_install.py --manifest <file or raw URL> --brain <ip or noknok-XXXX.local>`. Runs the validator first (no install with ERRORs), then sends the same product switch the app sends (`provision` op on the home network: the brain downloads product.py from the manifest URL, compile-checks it, keeps the old product if that fails). Standard library only. Breaking: no.

## Tooling - 2026-11-18 (DEV-255)

- DEV-255 - `tools/validate_product.py`: one check for every product before it is published (ADR-010), Python standard library only, offline. Modes: `<id>` / `--all` (this repo, via catalog.json) and `--folder <dir>` (upload folder: manifest.json, product.py, image.webp, README.md); `--json` for the upload page (DEV-258). Checks: manifest against the Ecosystem schema, catalog id unique and matching, firmware minimums only for required modules; script parses, size (warning > 30 KB, error > 45 KB), SPDX header (error for community, warning for ours), no network modules / file writes / storage / microcontroller / settings.toml / os.getenv / secrets (wifi and noknok_rpc imports and web addresses = warnings); image WebP 640x640 <= 60 KB; licence note in a folder README. GitHub Action `.github/workflows/validate-products.yml` runs the self-test and `--all` on every pull request and push to main. Tests: `tools/test_validate_product.py` (22). All 7 products pass (warnings: 4 scripts without SPDX header, Smart Lamp Maxi 36 KB, Smart Alarm Maxi imports wifi/noknok_rpc). Breaking: no.

## Repo docs - 2026-11-18 (DEV-256)

- DEV-256 - contributing notes for makers in README.md (flat layout, unique id, `source: community`, optional `maker` credit, licence, merge = published), pull-request template and CODEOWNERS (`@TunalunaORG`). Pictures licence line added. No product or catalog change. Breaking: no.

## catalog 2.7.0 - 2026-11-18

- DEV-240 - product pictures: new optional manifest field `image` (raw URL of `images/<product-id>.webp`, 640x640 transparent WebP, max 60 KB, CC BY-SA 4.0; spec in Ecosystem `software/product-manifest.md`). Set for Multicolor Lamp 16x, Smart Lamp Maxi, Smart Alarm Maxi and Whack-a-Mole; Button Light, Smart Lamp Mini and Smart Lamp (Midi) have no photo yet and show the app's placeholder. Product versions unchanged (no script or settings change). Breaking: no.

## smart-alarm-maxi 1.0.2 - 2026-11-15

- DEV-236 - new menu page "Info": turn the knob to page through WiFi up/down, IP address, free memory now, the lowest free memory seen since start, and the WiFi drop / rejoin counters. Read on the lamp itself, so it also works when the app cannot reach the lamp (added to find why the brain left the WiFi while 1.0.1 ran). Breaking: no.

## smart-alarm-maxi 1.0.1 - 2026-11-15

- DEV-236 - 1.0.0 stopped on the brain with MemoryError (three crashes, then parked): the brain keeps the whole product source text in RAM, and the 45 KB script did not fit next to everything else. The brain now gets a compact copy without comments (26 KB): `scripts/smart_alarm_maxi.py` is GENERATED by the new `tools/compact_product.py` from the readable source in `scripts/src/smart_alarm_maxi.py`. Edit the source, then regenerate. Same behaviour as 1.0.0. Breaking: no.

## smart-alarm-maxi 1.0.0 / 2.6.0 (catalog) - 2026-11-15

- DEV-236 - NEW Smart Alarm Maxi (`smart-alarm-maxi-v1`, `scripts/smart_alarm_maxi.py`), same modules as the Smart Lamp Maxi (which stays unchanged at 1.1.1). Two alarms (`alarm1_time`, `alarm2_time`) armed with one setting `alarm_armed` = off / 1 / 2 / both; the wake-up light ramps towards the next armed alarm. LED Button on the home screen: press = arm Alarm 1 -> Alarm 2 -> both -> off (1/2/3 beeps, low beep = off), double press = Sundown, hold 1 s = lamp on/off. In the menu the LED Button goes one step back, the knob tap is OK. Six alarm tones (`alarm_tone`): Classic, Gentle chime, Mozart (Eine kleine Nachtmusik), Chiptune, Birds, Sunrise scale, previewed while choosing in the menu. Display direction setting (`rotation` 0/90/180/270) with its own portrait layout, changeable in the app and in the menu. Everything is drawn inside a 150x70 (portrait 70x150) safe area because the panel has rounded corners. Menu "Reset" keeps the time zone and the display direction. Breaking: no (new product).

## smart-lamp-maxi 1.1.1 - 2026-10-23

- DEV-151 - switching the lamp on and off several times very quickly could leave it in the wrong colour for up to 10 seconds. The lamp now sends its state once more half a second after the last press, so it shows the right colour (or stays off) right away. Breaking: no.

## smart-lamp-maxi 1.1.0 - 2026-10-04

- DEV-73 - Smart Lamp Maxi 1.1.0 (Christopher's bench feedback): the button LED stays dark and only shows a new colour for 3 s after a change (knob or app). After a Sundown ends, the display backlight drops to its dimmest real level (raw 3; raw 1-2 are brighter on this panel) until the lamp is switched on again or an alarm/timer rings. Breaking: no.

## 2.5.0 (catalog) - 2026-10-03

- DEV-73 - NEW Smart Lamp Maxi 1.0.0 (`smart-lamp-maxi-v1`, `scripts/smart_lamp_maxi.py`): LEDs 16x + LED Button + Knob + Buzzer + Display. Lamp, clock, kitchen timer (1-120 min) and wake-up light (eased sunrise before the alarm). The knob sets brightness, or colour after a tap; hold it 2 s for the menu. Time zone is a setting, and summer time (EU/US rules) is computed on the brain. Sundown and sunrise are stepped from the Pico with global brightness (the module's SUNDOWN preset drifts in colour at low levels). Every lamp update re-sends the full colour and the state is re-asserted every 10 s, so the occasional corrupted LED frame (DEV-78) heals by itself. Breaking: no.

## Baseline - 2026-10-02

- Changelog starts here. Current: button-light 1.0.1, multicolor-lamp-16x 1.0.0, smart-lamp-mini 1.0.0, smart-lamp 2.0.0, whack-a-mole 1.0.0. Name the product in each entry. Earlier history: git log and the README.

## multicolor-lamp-16x 1.0.0 / 2.4.0 (catalog) - 2026-10-02 (backfilled for DEV-46)

- DEV-46 - NEW Multicolor Lamp 16x (`multicolor-lamp-16x-v1`), the first product for the LEDs 16x (manifest type `usb_leds_16x`, needs one, app-controlled). Settings: on, brightness, Light = White / Colour / Colour + white, colour, white amount. Two read-only `info` rows: Temperature (°C) and Light (Normal / Dimmed - warm / Dimmed - weak USB power / Off - too hot / Off - USB power too weak / Off), sharing one GET_STATUS per app poll (0.5 s cache). Drives every connected 16x. `min 2.2.0` in the manifest cannot be enforced yet (`usb_leds_16x` is not in the module registry). Needs brain `noknok.py` 1.11 and `noknok_usb.py` 1.1. Breaking: no.
