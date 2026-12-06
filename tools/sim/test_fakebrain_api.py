# SPDX-License-Identifier: MIT
# Copyright 2026 noknok (Christopher Houben)
"""Golden check: fakebrain.py must not offer anything the real brain library does not have (DEV-297).

    NK_BRAIN=<brain-Pico clone> python tools/sim/test_fakebrain_api.py

A product that passes the simulator must not crash on the brain because the FAKE had a method, a
parameter name or a default the real noknok.py does not have. This parses the real noknok.py and
noknok_usb.py (AST only: they need CircuitPython, they are never imported) and checks, for every fake:
  - every public method exists in the real class (or its base), with the same parameter names in the
    same order, the same required / optional split, and *args / **kwargs only where the real one has them;
  - every public attribute and class constant exists in the real class; constants have the same value;
  - every name the fake `noknok` module exports exists at the top level of noknok.py;
  - the status objects of read() have exactly the real fields.
When noknok.py changes a driver API, this fails in poc CI until fakebrain.py follows.
It does NOT check behaviour (the product tests do that) and does not check what the fake leaves out:
a product that calls a real method the fake lacks fails loudly in its own test.
"""
import ast, os, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fakebrain

FAILS = []

# fake class -> (real file, real class)
PAIRS = {
    "FakeButton":    ("noknok.py", "NoknokLedButton"),
    "FakeKnob":      ("noknok.py", "NoknokKnob"),
    "FakeBuzzer":    ("noknok.py", "NoknokBuzzer"),
    "FakeDisplay":   ("noknok.py", "NoknokDisplay"),
    "FakeLeds":      ("noknok_usb.py", "NoknokLEDs"),
    "FakeLeds16":    ("noknok_usb.py", "NoknokLEDs16"),
    "FakeSettings":  ("noknok.py", "Settings"),
    "FakeConductor": ("noknok.py", "Conductor"),
}
# what read() returns: fake field names -> real status class
STATUS = {"FakeButton": "LedButtonStatus", "FakeKnob": "KnobStatus"}
# simulator bookkeeping that products never touch (not part of the brain API)
SIM_ONLY = {
    "FakeButton":    {"sim", "i", "down", "press_ev", "release_ev", "count", "color"},
    "FakeKnob":      {"sim", "position", "pending", "down"},
    "FakeBuzzer":    {"sim"},
    "FakeDisplay":   {"sim", "regions_", "shown", "texts", "colors"},
    "FakeLeds":      {"sim", "frame"},
    "FakeLeds16":    {"sim", "frame", "status_"},
    "FakeSettings":  {"v", "infos", "cb", "app_sets"},
    "FakeConductor": {"sim"},
}


def check(cond, msg):
    print(("  ok   " if cond else "  FAIL ") + msg)
    if not cond:
        FAILS.append(msg)


def parse(path):
    with open(path, encoding="utf-8") as f:
        return ast.parse(f.read())


class Info:
    """Public surface of one class: methods (name -> ast.arguments), attributes, constants."""

    def __init__(self, node, classes):
        self.methods, self.attrs, self.consts = {}, set(), {}
        for base in node.bases:                        # bases defined in the same files come first
            if isinstance(base, ast.Name) and base.id in classes:
                b = Info(classes[base.id], classes)
                self.methods.update(b.methods); self.attrs |= b.attrs; self.consts.update(b.consts)
        for item in node.body:
            if isinstance(item, ast.FunctionDef):
                if any(isinstance(d, ast.Name) and d.id == "property" for d in item.decorator_list):
                    self.attrs.add(item.name)
                else:
                    self.methods[item.name] = item.args
                for sub in ast.walk(item):             # self.x = ... anywhere in the class
                    if isinstance(sub, ast.Attribute) and isinstance(sub.value, ast.Name) \
                            and sub.value.id == "self" and isinstance(sub.ctx, ast.Store):
                        self.attrs.add(sub.attr)
            elif isinstance(item, ast.Assign):
                for t in item.targets:
                    for n in (t.elts if isinstance(t, ast.Tuple) else [t]):
                        if isinstance(n, ast.Name):
                            self.attrs.add(n.id)
                if len(item.targets) == 1 and isinstance(item.targets[0], ast.Name) \
                        and isinstance(item.value, ast.Constant):
                    self.consts[item.targets[0].id] = item.value.value
                elif len(item.targets) == 1 and isinstance(item.targets[0], ast.Tuple) \
                        and isinstance(item.value, ast.Tuple):
                    for n, v in zip(item.targets[0].elts, item.value.elts):
                        if isinstance(n, ast.Name) and isinstance(v, ast.Constant):
                            self.consts[n.id] = v.value


def sig(args):
    """(positional names, how many of them are required, kw-only names, *args?, **kw?) without self."""
    pos = [a.arg for a in args.posonlyargs + args.args][1:]
    required = len(pos) - len(args.defaults)
    kwonly = {a.arg: d is not None for a, d in zip(args.kwonlyargs, args.kw_defaults)}
    return pos, required, kwonly, args.vararg is not None, args.kwarg is not None


def compare_method(where, fake, real):
    fp, freq, fkw, fva, fvk = sig(fake)
    rp, rreq, rkw, rva, rvk = sig(real)
    problems = []
    if fp != rp[:len(fp)]:
        problems.append("parameters %s, real %s" % (fp, rp))
    else:
        if freq != rreq:
            problems.append("%d required parameter(s), real %d (%s)" % (freq, rreq, rp))
    for k, has_default in fkw.items():
        if k not in rkw:
            problems.append("keyword %r not in the real one" % k)
    if fva and not rva:
        problems.append("fake takes *args, real does not")
    if fvk and not rvk:
        problems.append("fake takes **kwargs, real does not (a typo in a keyword would pass the sim)")
    check(not problems, "%s%s" % (where, (": " + "; ".join(problems)) if problems else ""))


def main():
    soft = os.path.join(fakebrain.BRAIN, "software")
    if not os.path.isfile(os.path.join(soft, "noknok.py")):
        print("SKIPPED: no brain-Pico at %s (set NK_BRAIN)" % fakebrain.BRAIN)
        return 1 if os.environ.get("NK_REQUIRE_BRAIN") else 0
    trees = {f: parse(os.path.join(soft, f)) for f in ("noknok.py", "noknok_usb.py")}
    classes = {}
    for t in trees.values():
        classes.update({n.name: n for n in t.body if isinstance(n, ast.ClassDef)})
    fake_tree = parse(os.path.join(os.path.dirname(os.path.abspath(__file__)), "fakebrain.py"))
    fakes = {n.name: n for n in fake_tree.body if isinstance(n, ast.ClassDef)}
    print("fakebrain %s against noknok.py %s" % (fakebrain.__version__, fakebrain.REAL_VERSION))

    for fname, (rfile, rname) in PAIRS.items():
        print(fname, "->", rname)
        if rname not in classes:
            check(False, "%s: class %s not found in %s" % (fname, rname, rfile))
            continue
        fake, real = Info(fakes[fname], fakes), Info(classes[rname], classes)
        for m, args in sorted(fake.methods.items()):
            if m.startswith("_") or m in SIM_ONLY[fname]:
                continue
            if m not in real.methods:
                check(False, "%s.%s(): the real %s has no such method" % (fname, m, rname))
            else:
                compare_method("%s.%s()" % (fname, m), args, real.methods[m])
        for a in sorted(fake.attrs - set(fake.methods)):
            if a.startswith("_") or a in SIM_ONLY[fname]:
                continue
            ok = a in real.attrs or a in real.methods
            if ok and a in fake.consts and a in real.consts:
                ok = fake.consts[a] == real.consts[a]
                check(ok, "%s.%s = %r (real %r)" % (fname, a, fake.consts[a], real.consts[a]))
            else:
                check(ok, "%s.%s exists in the real %s" % (fname, a, rname))
        if fname in STATUS:
            want = set()
            for item in classes[STATUS[fname]].body:
                if isinstance(item, ast.Assign) and getattr(item.targets[0], "id", "") == "__slots__":
                    want = {e.value for e in item.value.elts}
            sim = fakebrain.Sim(buttons=1, knob=True)
            sim.end = 1e9
            obj = sim.buttons[0] if fname == "FakeButton" else sim.knob
            got = set(vars(obj.read()))
            check(got == want, "%s.read() fields %s = real %s %s" % (fname, sorted(got), STATUS[fname], sorted(want)))

    print("fake noknok module")
    top = set()
    for n in trees["noknok.py"].body:
        if isinstance(n, (ast.FunctionDef, ast.ClassDef)):
            top.add(n.name)
        elif isinstance(n, ast.Assign):
            top |= {t.id for t in n.targets if isinstance(t, ast.Name)}
    # Clock / clock exist only while the brain has them (1.40 only; reverted in 1.41, DEV-337)
    exported = {"Conductor"} | ({"Clock", "clock"} if fakebrain.RealClock else set()) | set(fakebrain.REAL_CONSTANTS or {})
    missing = sorted(exported - top)
    check(not missing, "every name of the fake noknok module exists in noknok.py %s" % (missing or ""))
    has_clock = "Clock" in top
    check((fakebrain.RealClock is not None) == has_clock,
          "the sim has c.clock exactly when noknok.py has Clock (noknok.py %s: %s)" % (fakebrain.REAL_VERSION, has_clock))

    print("\nFAILED: %d" % len(FAILS) if FAILS else "\nFAKEBRAIN MATCHES noknok.py")
    for f in FAILS:
        print(" -", f)
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
