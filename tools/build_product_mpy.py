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
         cannot drift. CI (validate-products) runs it with the official Linux mpy-cross 11.0.0.

Format: mpy-cross 11.0.0 writes .mpy format 6 (header "C" 0x06), which CircuitPython 11.x and 10.x load.
The brain's installer compares the header with its own .mpy files and refuses another format, so a
CircuitPython upgrade with a new format fails the product switch loudly (the old product stays);
rebuild the .mpy with the matching mpy-cross then. Policy question: DEV-347.

mpy-cross MUST be 11.0.0, the CircuitPython pinned on the brain (DEV-357 / D-044). 10.3.1 is still
accepted: it writes byte-identical files for this code (same mpy v6.3). Set NK_MPY_CROSS or pass --mpy-cross.
-O1 -s <name>.py: same flags as the brain build (no host path in the file, byte-identical rebuilds).

DEV-364 (ADR-015): EVERY catalog product ships this way. The maker / reviewer edits
scripts/src/<product>.py only; this tool makes the rest:
  python tools/build_product_mpy.py --all          build every scripts/src/*.py: <core>.py + <core>.mpy,
                                                   and the product.py stub scripts/<product>.py if missing
  python tools/build_product_mpy.py --check-all    CI: every product as --check above, every stub imports
                                                   its core, and every scripts/*.mpy has a source
<core> = the one name the stub imports (smart_alarm_maxi.py -> smart_alarm_core), else <product>_core.
Afterwards: python tools/validate_product.py --fix-hashes <id> (sizes / sha256 in the manifest).
"""
import argparse
import ast
import glob
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import compact_product  # noqa: E402

CROSS_VERSIONS = ("11.0.0", "10.3.1")     # the pin first; 10.3.1 = same bytes (DEV-357)
_CROSS_DIR = os.path.expanduser("~/noknok/tools/mpy-cross")
DEFAULT_CROSS = next((p for p in (os.path.join(_CROSS_DIR, "mpy-cross-%s.exe" % v) for v in CROSS_VERSIONS)
                      if os.path.exists(p)), os.path.join(_CROSS_DIR, "mpy-cross-11.0.0.exe"))


def cross_check(cross):
    out = subprocess.run([cross, "--version"], capture_output=True, text=True).stdout
    if not any("CircuitPython %s " % v in out for v in CROSS_VERSIONS):
        raise SystemExit("mpy-cross must be %s, found: %s" % (" or ".join(CROSS_VERSIONS), out.strip()))


def compile_lf(py, name, out, cross):
    """mpy-cross on an LF copy of `py` (a CRLF checkout compiles to the same bytes as CI's)."""
    with tempfile.TemporaryDirectory() as tmp:
        with open(py, "rb") as fi, open(os.path.join(tmp, name + ".py"), "wb") as fo:
            fo.write(fi.read().replace(b"\r\n", b"\n"))
        tmp_out = os.path.join(tmp, name + ".mpy")
        subprocess.run([cross, "-O1", "-s", name + ".py", "-o", tmp_out, name + ".py"],
                       check=True, cwd=tmp)
        with open(tmp_out, "rb") as fi, open(out, "wb") as fo:
            fo.write(fi.read())


def build(src, name, outdir, cross):
    py = os.path.join(outdir, name + ".py")
    mpy = os.path.join(outdir, name + ".mpy")
    compact_product.main(src, py)
    cross_check(cross)
    compile_lf(py, name, mpy, cross)
    return py, mpy


STUB = """# SPDX-License-Identifier: MIT
# product.py stub (ADR-015, DEV-364). The product is the precompiled {name}.mpy next to it. Readable
# source: {name}.py (built from scripts/src/{src} by tools/build_product_mpy.py; edit only that file).
import {name}
"""


def stub_import(stub):
    """The one module a product.py stub imports, or None when `stub` is not a stub."""
    try:
        tree = ast.parse(open(stub, encoding="utf-8").read())
    except (OSError, SyntaxError):
        return None
    if len(tree.body) == 1 and isinstance(tree.body[0], ast.Import) and len(tree.body[0].names) == 1:
        return tree.body[0].names[0].name
    return None


def products(scripts):
    """(source, core name, stub path) for every scripts/src/*.py."""
    out = []
    for src in sorted(glob.glob(os.path.join(scripts, "src", "*.py"))):
        stem = os.path.splitext(os.path.basename(src))[0]
        stub = os.path.join(scripts, stem + ".py")
        src = src.replace(os.sep, "/")
        out.append((src, stub_import(stub) or stem + "_core", stub))
    return out


def check_one(src, name, outdir, cross):
    """None when <name>.py is the program in `src` and <name>.mpy is it compiled; else the problem."""
    have_py = os.path.join(outdir, name + ".py")
    have_mpy = os.path.join(outdir, name + ".mpy")
    for f in (have_py, have_mpy):
        if not os.path.exists(f):
            return "missing %s: run build_product_mpy.py" % f
    strip = compact_product._DropDocstrings()
    src_ast = ast.dump(strip.visit(ast.parse(open(src, encoding="utf-8").read())))
    py_ast = ast.dump(ast.parse(open(have_py, encoding="utf-8").read()))
    if src_ast != py_ast:
        return "%s is not the same program as %s: run build_product_mpy.py" % (have_py, src)
    with tempfile.TemporaryDirectory() as tmp:
        out = os.path.join(tmp, name + ".mpy")
        compile_lf(have_py, name, out, cross)
        if open(out, "rb").read() != open(have_mpy, "rb").read():
            return ("%s was not built from %s with mpy-cross 11.0.0: run build_product_mpy.py"
                    % (have_mpy, have_py))
    return None


def build_all(scripts, cross):
    for src, name, stub in products(scripts):
        py, mpy = build(src, name, scripts, cross)
        if stub_import(stub) != name:
            with open(stub, "w", encoding="utf-8", newline="\n") as f:
                f.write(STUB.format(name=name, src=os.path.basename(src)))
        print("%-28s -> %s.mpy %6d B   stub %s" % (os.path.basename(src), name, os.path.getsize(mpy),
                                                  os.path.basename(stub)))


def check_all(scripts, cross):
    cross_check(cross)
    bad, cores = [], set()
    for src, name, stub in products(scripts):
        cores.add(name)
        if stub_import(stub) != name:
            bad.append("%s must be the one-line stub `import %s` (run build_product_mpy.py --all)" % (stub, name))
        problem = check_one(src, name, scripts, cross)
        if problem:
            bad.append(problem)
    # every catalog product ships this way: its product.py is a stub of a core built here
    catalog = os.path.join(os.path.dirname(os.path.abspath(scripts)), "manifests", "catalog.json")
    if os.path.exists(catalog):
        import json
        for e in json.load(open(catalog, encoding="utf-8")).get("products", []):
            mpath = os.path.join(os.path.dirname(catalog), str(e.get("manifest", "")).rsplit("/", 1)[-1])
            m = json.load(open(mpath, encoding="utf-8"))
            for f in m.get("files", []):
                if f.get("dest") == "product.py":
                    stub = os.path.join(scripts, str(f.get("url", "")).rsplit("/", 1)[-1])
                    if stub_import(stub) not in cores:
                        bad.append("%s: product.py (%s) is not a stub of a core built from scripts/src/ "
                                   "(ADR-015: put the source in scripts/src/, run --all)" % (e.get("id"), stub))
    for mpy in sorted(glob.glob(os.path.join(scripts, "*.mpy"))):
        if os.path.splitext(os.path.basename(mpy))[0] not in cores:
            bad.append("%s has no source in scripts/src/ (a .mpy nobody can rebuild)" % mpy)
    for b in bad:
        print("FAIL " + b)
    if bad:
        raise SystemExit("%d problem(s): the shipped .mpy files do not match their open source" % len(bad))
    print("ok: %d products, every .mpy is its open source compiled with mpy-cross %s"
          % (len(cores), " or ".join(CROSS_VERSIONS)))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("src", nargs="?")
    ap.add_argument("name", nargs="?", help="module name, e.g. smart_alarm_core")
    ap.add_argument("--outdir", default=os.path.join(HERE, "..", "scripts"))
    ap.add_argument("--mpy-cross", default=os.environ.get("NK_MPY_CROSS", DEFAULT_CROSS))
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--all", action="store_true", help="build every scripts/src/*.py (DEV-364)")
    ap.add_argument("--check-all", action="store_true", help="check every product (CI, DEV-364)")
    a = ap.parse_args()
    if a.all or a.check_all:
        cross_check(a.mpy_cross)
        # repo-relative paths: the generated header names scripts/src/<x>.py, never a local folder
        root = os.path.dirname(HERE)
        a.mpy_cross = os.path.abspath(a.mpy_cross) if os.path.exists(a.mpy_cross) else a.mpy_cross
        a.outdir = os.path.relpath(os.path.abspath(a.outdir), root).replace(os.sep, "/")
        os.chdir(root)
        (check_all if a.check_all else build_all)(a.outdir, a.mpy_cross)
        return
    if not a.src or not a.name:
        ap.error("give SRC and NAME, or --all / --check-all")
    if not a.check:
        py, mpy = build(a.src, a.name, a.outdir, a.mpy_cross)
        print("%s: %d bytes, %s: %d bytes" % (py, os.path.getsize(py), mpy, os.path.getsize(mpy)))
        return
    cross_check(a.mpy_cross)
    problem = check_one(a.src, a.name, a.outdir, a.mpy_cross)
    if problem:
        raise SystemExit(problem)
    print("ok: %s.mpy is %s.py compiled, and %s.py is the source %s" % (a.name, a.name, a.name, a.src))

if __name__ == "__main__":
    main()
