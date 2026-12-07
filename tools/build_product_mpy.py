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
      -> fails unless (a) the committed scripts/smart_alarm_core.py is the same program as the source
         (AST compare, independent of the Python version) and (b) mpy-cross turns that committed .py
         into exactly the committed .mpy, byte for byte. So the open source and the shipped file
         cannot drift. CI (validate-products) runs it with the official Linux mpy-cross 10.3.1.

Format: mpy-cross 10.3.1 writes .mpy format 6 (header "C" 0x06), which CircuitPython 10.x loads.
The brain's installer compares the header with its own .mpy files and refuses another format, so a
CircuitPython upgrade with a new format fails the product switch loudly (the old product stays);
rebuild the .mpy with the matching mpy-cross then. Policy question: DEV-347.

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


def cross_check(cross):
    out = subprocess.run([cross, "--version"], capture_output=True, text=True).stdout
    if "10.3.1" not in out:
        raise SystemExit("mpy-cross must be 10.3.1, found: %s" % out.strip())


def build(src, name, outdir, cross):
    py = os.path.join(outdir, name + ".py")
    mpy = os.path.join(outdir, name + ".mpy")
    compact_product.main(src, py)
    cross_check(cross)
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
    import ast
    have_py = os.path.join(a.outdir, a.name + ".py")
    have_mpy = os.path.join(a.outdir, a.name + ".mpy")
    for f in (have_py, have_mpy):
        if not os.path.exists(f):
            raise SystemExit("missing %s: run build_product_mpy.py" % f)
    strip = compact_product._DropDocstrings()
    src_ast = ast.dump(strip.visit(ast.parse(open(a.src, encoding="utf-8").read())))
    py_ast = ast.dump(ast.parse(open(have_py, encoding="utf-8").read()))
    if src_ast != py_ast:
        raise SystemExit("%s is not the same program as %s: run build_product_mpy.py" % (have_py, a.src))
    with tempfile.TemporaryDirectory() as tmp:
        cross_check(a.mpy_cross)
        out = os.path.join(tmp, a.name + ".mpy")
        with open(have_py, "rb") as fi, open(os.path.join(tmp, a.name + ".py"), "wb") as fo:
            fo.write(fi.read().replace(b"\r\n", b"\n"))       # a CRLF checkout compiles the same
        subprocess.run([a.mpy_cross, "-O1", "-s", a.name + ".py", "-o", out, a.name + ".py"],
                       check=True, cwd=tmp)
        if open(out, "rb").read() != open(have_mpy, "rb").read():
            raise SystemExit("%s was not built from %s with mpy-cross 10.3.1: run build_product_mpy.py"
                             % (have_mpy, have_py))
    print("ok: %s.mpy is %s.py compiled, and %s.py is the source %s" % (a.name, a.name, a.name, a.src))

if __name__ == "__main__":
    main()
