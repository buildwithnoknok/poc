#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""build_product_mpy.py - ship a product's body as a precompiled .mpy (DEV-340).

Why: the brain COMPILES product.py on the Pico at every start. The compiler builds a table with
one slot per distinct name / short string of the script; above 389 of them that table needs a
4 KB block, which the brain's fragmented heap does not have, and the brain then goes deaf on
WiFi or the product dies with MemoryError. A .mpy is already compiled: it loads with a fraction
of the RAM (the brain's own libraries ship that way, brain-Pico tools/build_mpy.ps1, DEV-283).

How a product uses it (manifest files[] lists three things, the brain installs the first two):
  product.py            stub: one line, `import <name>`            (scripts/<product>.py)
  <name>.mpy            the compiled body                          (scripts/<name>.mpy)
  <name>.py             readable source the .mpy was built from    (scripts/<name>.py, NOT installed:
                        the validator wants it next to the .mpy so the reviewer can read it)

  python tools/build_product_mpy.py scripts/src/smart_alarm_maxi.py smart_alarm_core
      -> scripts/smart_alarm_core.py (compact copy, tools/compact_product.py) + scripts/smart_alarm_core.mpy
  python tools/build_product_mpy.py --check scripts/src/smart_alarm_maxi.py smart_alarm_core
      -> rebuilds into a temp folder and fails if the committed .py / .mpy differ (CI / reviewers)

mpy-cross MUST be 10.3.1 (the CircuitPython on the Pico). Set NK_MPY_CROSS or pass --mpy-cross.
-O1 -s <name>.py: same flags as the brain build (no host path in the file, byte-identical rebuilds).
"""
import argparse
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import compact_product  # noqa: E402

DEFAULT_CROSS = os.path.expanduser("~/noknok/tools/mpy-cross/mpy-cross-10.3.1.exe")


def build(src, name, outdir, cross):
    py = os.path.join(outdir, name + ".py")
    mpy = os.path.join(outdir, name + ".mpy")
    compact_product.main(src, py)
    out = subprocess.run([cross, "--version"], capture_output=True, text=True).stdout
    if "10.3.1" not in out:
        raise SystemExit("mpy-cross must be 10.3.1, found: %s" % out.strip())
    subprocess.run([cross, "-O1", "-s", name + ".py", "-o", mpy, py], check=True)
    return py, mpy


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("src")
    ap.add_argument("name", help="module name, e.g. smart_alarm_core")
    ap.add_argument("--outdir", default=os.path.join(HERE, "..", "scripts"))
    ap.add_argument("--mpy-cross", default=os.environ.get("NK_MPY_CROSS", DEFAULT_CROSS))
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args()
    if not a.check:
        py, mpy = build(a.src, a.name, a.outdir, a.mpy_cross)
        print("%s: %d bytes, %s: %d bytes" % (py, os.path.getsize(py), mpy, os.path.getsize(mpy)))
        return
    with tempfile.TemporaryDirectory() as tmp:
        py, mpy = build(a.src, a.name, tmp, a.mpy_cross)
        bad = []
        for built in (py, mpy):
            have = os.path.join(a.outdir, os.path.basename(built))
            if not os.path.exists(have) or open(have, "rb").read() != open(built, "rb").read():
                bad.append(have)
        if bad:
            raise SystemExit("not rebuilt from the source, run build_product_mpy.py: " + ", ".join(bad))
        print("ok: %s.py and %s.mpy match the source" % (a.name, a.name))


if __name__ == "__main__":
    main()
