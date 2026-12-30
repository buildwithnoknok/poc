#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright 2026 noknok (Christopher Houben)
"""validate_product.py - check a noknok product before it is published (DEV-255, ADR-010).

Every product, ours or a maker's, passes the same automatic checks before a person reads
the script. Standard library only, runs offline, so a maker (or their AI agent) can run it
on their own computer before opening a pull request.

Usage (from the poc repo root):
  python tools/validate_product.py --all                  every product in catalog.json
  python tools/validate_product.py my-desk-clock-v1       one product (by id) in this repo
  python tools/validate_product.py --folder path/to/dir   a submission folder (upload page):
        manifest.json, product.py (+ other .py libs), image.webp (optional), README.md
  Options: --schema PATH (product-manifest.schema.json; default: ../Ecosystem/software/,
           then a cached download), --json (machine-readable report, used by DEV-258).

Exit code 0 = no errors (warnings and REVIEW flags are for the human reviewer), 1 = errors, 2 = cannot run.

Checks
  manifest   JSON, the open schema (Ecosystem software/product-manifest.schema.json),
             unique id in catalog.json, firmware minimums only for required / optional modules;
             DEV-360: a module type is required or optional, not both; a third-party board's
             `address` is one the board can have; for a board without an ID product.py must use
             the same address (brains before noknok_thirdparty 0.4.0 need product.py to name it)
  script     parses as Python; size (warning > 30 KB, error > 45 KB, RDM-21; shrink it with
             tools/compact_product.py); SPDX header (error for community products)
  safety     no network modules, no file writes, no storage/microcontroller (Store and crash
             strikes live there, ADR-003), no settings.toml / os.getenv (WiFi password),
             no hard-coded secrets, no dynamic imports or code from strings (__import__,
             importlib, builtins, exec, eval, compile; DEV-270).
             wifi / noknok_rpc imports and web addresses = warnings.
  review     DEV-403: CircuitPython has no sandbox, so a person reads every product. REVIEW lines
             point at what that person must look at (WiFi password file, Store, nvm, brain
             internals, files, internet addresses the manifest does not list in `network`).
             A flag is not a refusal: it never changes the exit code. It also cannot catch
             everything, so the whole source is still read: see docs/product-review.md.
  image      optional; if given: WebP, 640 x 640 px, at most 60 KB
  licence    submission folder: README.md must say the script is MIT and the manifest and
             picture CC BY-SA 4.0 (in the repo the PR template + LICENSE cover it)
  files      DEV-120: every files[] entry exists, its size and sha256 match the file (line
             endings as committed: LF), names the brain does not use, at most 8 files and
             128 KB, an .mpy only next to its .py source; more than one file needs
             `requires: files` (derived when `requires` is left out)

  --fix-hashes writes size and sha256 of every files[] entry into the manifest first (run it
  after every change to a product file); the rest of the manifest is left as it is.
"""

import argparse
import ast
import json
import os
import re
import sys
import urllib.request

SCHEMA_URL = ("https://raw.githubusercontent.com/buildwithnoknok/Ecosystem/main/"
              "software/product-manifest.schema.json")
RAW_MAIN = "https://raw.githubusercontent.com/buildwithnoknok/poc/main/"

SCRIPT_WARN_BYTES = 30 * 1024
SCRIPT_MAX_BYTES = 45 * 1024
# DEV-360: at setup the brain parses the manifest next to the TLS buffers: 6.2 KB = MemoryError.
MANIFEST_MAX_BYTES = 5500
IMAGE_MAX_BYTES = 60 * 1024
IMAGE_SIZE = (640, 640)

FORBIDDEN_MODULES = {
    "socketpool": "network access", "socket": "network access", "ssl": "network access",
    "adafruit_requests": "network access", "adafruit_httpserver": "network access",
    "storage": "changing the drive", "microcontroller": "the brain's crash counter and Store",
    # DEV-270: dynamic imports would hide every other import from these checks
    "importlib": "dynamic import", "builtins": "dynamic import",
}
# DEV-270: calls that run code or import modules by name, out of sight of the import checks
DYNAMIC_CALLS = {"__import__": "imports a module by name", "exec": "runs code from a string",
                 "eval": "runs code from a string", "compile": "compiles code from a string"}
REVIEW_MODULES = {"wifi": "WiFi access", "noknok_rpc": "the app channel",
                  "noknok_feeds": "public data from the internet via the brain library (DEV-281)"}
# DEV-485: string methods of Python on a computer that the brain does not have: they pass every test on a PC and stop
# the product on the brain. = dir(str) / dir(bytes) of Python 3.12 without dir("") / dir(b"") read on a Pico 2 W with
# brain 0.131 (CircuitPython 11.0.0, 30 Dec 2026). Read it again when the brain gets another CircuitPython.
MISSING_STR_METHODS = {
    "capitalize": "write s[:1].upper() + s[1:]", "casefold": "use s.lower()", "expandtabs": "use s.replace()",
    "format_map": "use s.format(**values)", "isalnum": "test each character with isalpha() / isdigit()",
    "isascii": "test each character with ord(c) < 128", "isdecimal": "use s.isdigit()", "isidentifier": "",
    "isnumeric": "use s.isdigit()", "isprintable": "", "istitle": "", "ljust": 'use "%-8s" % s',
    "maketrans": "use s.replace()", "removeprefix": "use s.startswith() and s[n:]",
    "removesuffix": "use s.endswith() and s[:-n]", "rjust": 'use "%8s" % s', "swapcase": "",
    "title": "write s[:1].upper() + s[1:] for each word", "translate": "use s.replace()", "zfill": 'use "%02d" % number'}
FORBIDDEN_OS_CALLS = {"remove", "unlink", "rename", "mkdir", "rmdir", "chdir", "getenv", "putenv"}
SECRET_RE = re.compile(r"(password|passwd|api[_-]?key|secret|token)\s*[=:]\s*['\"][^'\"]{4,}",
                       re.I)
URL_RE = re.compile(r"https?://", re.I)
FEEDS_IMPORT_RE = re.compile(r"^\s*(?:import|from)\s+noknok_feeds\b", re.M)

# DEV-403: review flags. Brain modules a product normally uses; every other noknok module is
# brain internals (setup, updates, pairing, saved passwords).
PRODUCT_MODULES = {"noknok", "noknok_feeds", "noknok_clock", "noknok_thirdparty", "noknok_usb",
                   "noknok_rpc"}
BRAIN_INTERNAL_FILES = ("code", "boot", "safemode")
NETWORK_MODULES = ("wifi", "socketpool", "socket", "ssl", "adafruit_requests",
                   "adafruit_httpserver")
# The hosts each noknok_feeds provider contacts (brain-Pico software/noknok_feeds.py)
FEED_HOSTS = {"departures": ("transport.opendata.ch",),
              "weather": ("geocoding-api.open-meteo.com", "api.open-meteo.com"),
              "geocode": ("geocoding-api.open-meteo.com",),
              "power_price": ("api.energy-charts.info",)}
HOST_RE = re.compile(r"(?:https?|wss?|mqtts?|ftp)://([A-Za-z0-9.-]*)", re.I)
# Text in the code that points at files or keys holding secrets
SENSITIVE_TEXT = {"wifi.json": "the file with the saved WiFi password",
                  "setup_code": "the brain's setup code",
                  "/data": "the brain's data folder (WiFi details, settings, installed product)"}
ESCAPE_ATTRS = {"__dict__", "__globals__", "__subclasses__", "__class__", "__code__"}

# DEV-120: what the brain installs from files[] (same rules as brain-Pico noknok_install.py)
FILES_MAX = 8
FILES_MAX_BYTES = 128 * 1024
TEXT_EXTS = (".py", ".json", ".txt")
BRAIN_RESERVED = ("code", "boot", "main", "safemode", "settings", "product")
BRAIN_MODULES = set(("os sys time gc json math random struct re array binascii hashlib "
                     "collections board busio digitalio analogio pwmio microcontroller supervisor "
                     "storage wifi socketpool ssl rtc usb usb_host usb_cdc usb_hid usb_midi "
                     "neopixel_write displayio terminalio fontio bitmaptools vectorio asyncio "
                     "select errno io audiocore audiobusio audiopwmio keypad rotaryio countio "
                     "alarm ipaddress mdns espidf rp2pio zlib traceback micropython uctypes "
                     "builtins").split())


class Report:
    def __init__(self, name):
        self.name, self.errors, self.warnings = name, [], []
        self.flags = []          # DEV-403: things a person must look at (never a refusal)
        self.hosts = {}          # host name -> where the code names it
        self.online = None       # where the code first shows that it uses the network

    def error(self, check, msg):
        self.errors.append((check, msg))

    def warn(self, check, msg):
        self.warnings.append((check, msg))

    def flag(self, check, msg):
        if (check, msg) not in self.flags:
            self.flags.append((check, msg))

    def as_dict(self):
        return {"product": self.name, "ok": not self.errors,
                "errors": [{"check": c, "message": m} for c, m in self.errors],
                "warnings": [{"check": c, "message": m} for c, m in self.warnings],
                "review": [{"check": c, "message": m} for c, m in self.flags]}

    def print(self):
        print("%s %s" % ("PASS" if not self.errors else "FAIL", self.name))
        for c, m in self.errors:
            print("  ERROR   [%s] %s" % (c, m))
        for c, m in self.warnings:
            print("  WARNING [%s] %s" % (c, m))
        for c, m in self.flags:
            print("  REVIEW  [%s] %s" % (c, m))


# --- a small JSON-schema checker (the keywords the manifest schema uses) ------------------

def _type_ok(v, t):
    if isinstance(t, list):
        return any(_type_ok(v, x) for x in t)
    return {"object": isinstance(v, dict), "array": isinstance(v, list),
            "string": isinstance(v, str), "boolean": isinstance(v, bool),
            "integer": isinstance(v, int) and not isinstance(v, bool),
            "number": isinstance(v, (int, float)) and not isinstance(v, bool),
            "null": v is None}.get(t, True)


def schema_errors(value, schema, root, path="manifest"):
    """List of plain-language problems; empty = valid."""
    out = []
    if "$ref" in schema:
        ref = schema["$ref"]
        node = root
        for part in ref.lstrip("#/").split("/"):
            node = node[part]
        return schema_errors(value, node, root, path)
    if "type" in schema and not _type_ok(value, schema["type"]):
        return ["%s must be a %s" % (path, schema["type"])]
    if "const" in schema and value != schema["const"]:
        out.append("%s must be %r" % (path, schema["const"]))
    if "enum" in schema and value not in schema["enum"]:
        out.append("%s is %r, allowed: %s" % (path, value, ", ".join(map(str, schema["enum"]))))
    if isinstance(value, str):
        if "pattern" in schema and not re.search(schema["pattern"], value):
            out.append("%s %r does not have the required form" % (path, value))
        if "minLength" in schema and len(value) < schema["minLength"]:
            out.append("%s is too short" % path)
        if "maxLength" in schema and len(value) > schema["maxLength"]:
            out.append("%s is too long (max %d)" % (path, schema["maxLength"]))
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if "minimum" in schema and value < schema["minimum"]:
            out.append("%s must be at least %s" % (path, schema["minimum"]))
        if "maximum" in schema and value > schema["maximum"]:
            out.append("%s must be at most %s" % (path, schema["maximum"]))
    if isinstance(value, dict):
        for k in schema.get("required", []):
            if k not in value:
                out.append("%s is missing %r" % (path, k))
        props = schema.get("properties", {})
        for k, v in value.items():
            if k in props:
                out += schema_errors(v, props[k], root, "%s.%s" % (path, k))
            elif schema.get("additionalProperties") is False:
                out.append("%s has an unknown field %r" % (path, k))
    if isinstance(value, list) and "items" in schema:
        for i, v in enumerate(value):
            out += schema_errors(v, schema["items"], root, "%s[%d]" % (path, i))
    for sub in schema.get("allOf", []):
        out += schema_errors(value, sub, root, path)
    if "if" in schema:
        branch = "then" if not schema_errors(value, schema["if"], root, path) else "else"
        if branch in schema:
            out += schema_errors(value, schema[branch], root, path)
    if "not" in schema and not schema_errors(value, schema["not"], root, path):
        out.append("%s has a combination that is not allowed" % path)
    return out


def load_schema(path=None):
    candidates = [path] if path else [
        os.environ.get("NOKNOK_SCHEMA"),
        os.path.join(os.path.dirname(__file__), "..", "..", "Ecosystem", "software",
                     "product-manifest.schema.json"),
        os.path.join(os.path.dirname(__file__), "..", "_ecosystem", "software",
                     "product-manifest.schema.json"),
        os.path.join(os.path.expanduser("~"), ".cache", "noknok", "product-manifest.schema.json"),
    ]
    for c in candidates:
        if c and os.path.isfile(c):
            # The board registry sits next to the schema in Ecosystem/software (DEV-360). Without
            # it (a maker's cached schema) the "can this board have this address" check is skipped.
            global _boards
            raw = _read(os.path.join(os.path.dirname(c), "thirdparty-boards.json"))
            _boards = json.loads(raw).get("boards") if raw else None
            with open(c, encoding="utf-8") as f:
                return json.load(f)
    if path:
        raise SystemExit("schema not found: %s" % path)
    # First run on a maker's machine: download once and keep a copy.
    cache = candidates[-1]
    try:
        with urllib.request.urlopen(SCHEMA_URL, timeout=15) as r:
            data = r.read()
        os.makedirs(os.path.dirname(cache), exist_ok=True)
        with open(cache, "wb") as f:
            f.write(data)
        return json.loads(data)
    except Exception as e:
        raise SystemExit("could not find or download the manifest schema (%s). "
                         "Pass --schema path/to/product-manifest.schema.json" % e)


# --- checks ---------------------------------------------------------------------------------

def module_entries(m, keys=("modules_required", "modules_optional")):
    """The module entries (dicts) of a manifest, required first, then optional (DEV-360)."""
    return [r for k in keys for r in (m.get(k) if isinstance(m.get(k), list) else [])
            if isinstance(r, dict)]


_boards = None          # thirdparty-boards.json `boards`, set by load_schema(); None = not found


def _addr(r):
    """The fixed address of a module entry as a number, or None."""
    try:
        return int(r.get("address"), 16)
    except (TypeError, ValueError):
        return None


def check_addresses(entries, rep):
    """DEV-360: a fixed address must be one the board can have, and belong to one board."""
    seen = set()
    for r in entries:
        a, t = _addr(r), r.get("type")
        if a is None:
            continue
        if r.get("count") != 1:
            rep.error("modules", "%r has an address, so its count must be 1 (one entry per board)" % t)
        if (t, a) in seen:
            rep.error("modules", "%r is listed twice at address %s" % (t, r["address"]))
        seen.add((t, a))
        can = ((_boards or {}).get(t) or {}).get("addresses")
        if can and a not in [int(x, 16) for x in can]:
            rep.error("modules", "%r cannot have address %s (thirdparty-boards.json: %s)"
                      % (t, r["address"], ", ".join(can)))


def check_script_addresses(m, texts, rep):
    """DEV-360: the brain recognises most boards by their ID. One without an ID (registry
    auto_detect false, e.g. the Soldered PIR) is named from the manifest's `address` (DEV-367,
    noknok_thirdparty 0.4.0) and, on older brains, by product.py with tp.assign(). So the two
    must agree: the manifest's address is a number in the product's code. Skipped without the board registry (see load_schema)."""
    want = [r for r in module_entries(m) if _addr(r) is not None
            and ((_boards or {}).get(r.get("type")) or {}).get("auto_detect") is False]
    if not want:
        return
    used = set()
    for text in texts:
        try:
            used |= {n.value for n in ast.walk(ast.parse(text))
                     if isinstance(n, ast.Constant) and type(n.value) is int}
        except SyntaxError:
            return                        # reported by check_script
    for r in want:
        if _addr(r) not in used:
            rep.error("modules", "the manifest has %r at %s, but the script never uses %s"
                      % (r.get("type"), r["address"], r["address"]))


def check_manifest(m, schema, rep):
    for msg in schema_errors(m, schema, schema):
        rep.error("manifest", msg)
    if not isinstance(m, dict):
        return
    entries = module_entries(m)
    required = {r.get("type") for r in entries}            # required + optional (DEV-360)
    fw = m.get("module_firmware") if isinstance(m.get("module_firmware"), dict) else {}
    for t in fw:
        if t not in required:
            rep.error("modules", "module_firmware names %r, which is not in modules_required or "
                                 "modules_optional" % t)
    # Third-party boards (modules_required[].thirdparty = true, DEV-251) have no firmware: the
    # authoring guide says to leave them out of module_firmware (F3, DEV-281).
    third = {r.get("type") for r in entries if r.get("thirdparty") is True}
    must = {r.get("type") for r in module_entries(m, ("modules_required",))}
    for t in sorted(str(x) for x in must & {r.get("type") for r in
                                            module_entries(m, ("modules_optional",))}):
        rep.error("modules", "%r is in modules_required and in modules_optional: choose one" % t)
    check_addresses(entries, rep)
    for t in sorted(x for x in required if x and x not in fw and x not in third):
        rep.warn("modules", "no firmware minimum for %r (add module_firmware.%s.min)" % (t, t))
    for t in sorted(x for x in fw if x in third):
        rep.warn("modules", "module_firmware names %r, a third-party board: it has no firmware "
                            "minimum, leave it out" % t)
    # DEV-268: brain capabilities. `requires` may be left out (derived from the modules);
    # if it is written, it must not hide a USB module's need for a USB host port.
    req = m.get("requires")
    if isinstance(req, list):
        if len(set(map(str, req))) != len(req):
            rep.error("requires", "requires lists a capability twice")
        need = derived_requires(m)
        for cap in sorted(need - set(req)):
            why = ("files[] has more than one file" if cap == "files"
                   else "modules_required has a USB module")
            rep.error("requires", "requires leaves out %r, but %s (write it, or leave "
                                  "`requires` out)" % (cap, why))
    if "brain_type" in m:
        rep.warn("requires", "brain_type is deprecated and ignored (DEV-268): remove it; "
                             "use `requires` only for needs beyond I2C")


USB_HOST_TYPES_PREFIX = "usb_"     # module types that sit on the USB host port (DEV-268)


def derived_requires(m):
    """Capabilities a manifest needs because of its modules and files: {'usb_host'} when it
    requires a usb_* module (noknok LEDs, LEDs 16x, the old hubs); 'files' (DEV-120) when
    files[] has more than one entry (brains before code.py 0.65 install product.py only)."""
    out = set()
    for r in m.get("modules_required", []) or []:
        if isinstance(r, dict) and str(r.get("type", "")).startswith(USB_HOST_TYPES_PREFIX):
            out.add("usb_host")
    files = m.get("files")
    if isinstance(files, list) and len(files) > 1:
        out.add("files")
    return out


def effective_requires(m):
    """What the app / brain should check: the written `requires`, else the derived set."""
    req = m.get("requires")
    return set(req) if isinstance(req, list) else derived_requires(m)


def _docstring_nodes(tree):
    out = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            body = getattr(node, "body", [])
            if body and isinstance(body[0], ast.Expr) and isinstance(
                    getattr(body[0], "value", None), ast.Constant) and isinstance(
                    body[0].value.value, str):
                out.add(id(body[0].value))
    return out


def check_review(name, tree, docs, rep):
    """DEV-403: flag what a person has to look at. Looks at names and texts in the code only, so
    code that builds a name from pieces can slip through: the reviewer reads everything anyway."""
    feed_names = {}                      # local name -> provider, for `from noknok_feeds import x`
    feed_modules = set()                 # local names of the noknok_feeds module

    def online(where):
        rep.online = rep.online or where

    def feed(provider, where):
        if provider in FEED_HOSTS:
            online(where)
            for h in FEED_HOSTS[provider]:
                rep.hosts.setdefault(h, where)
        elif provider == "get_json":
            online(where)
            rep.flag("network", "%s uses get_json: the product fetches an address of its own"
                     % where)

    for node in ast.walk(tree):          # imports first: the uses below need the local names
        if isinstance(node, ast.Import):
            feed_modules.update(a.asname or a.name for a in node.names if a.name == "noknok_feeds")
        elif isinstance(node, ast.ImportFrom) and node.module == "noknok_feeds":
            feed_names.update((a.asname or a.name, a.name) for a in node.names)

    for node in ast.walk(tree):
        where = "%s line %s" % (name, getattr(node, "lineno", "?"))
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            mods = [a.name for a in node.names] if isinstance(node, ast.Import) else [node.module or ""]
            for mod in mods:
                top = mod.split(".")[0]
                if (top.startswith("noknok") and top not in PRODUCT_MODULES) \
                        or top in BRAIN_INTERNAL_FILES:
                    rep.flag("brain", "%s imports %s, which is inside the brain (setup, updates, "
                             "pairing, passwords)" % (where, top))
                elif top == "os":
                    rep.flag("files", "%s imports os (can look around the drive)" % where)
                elif top in NETWORK_MODULES:
                    online(where)
            if isinstance(node, ast.ImportFrom) and (node.module or "").startswith("noknok"):
                for a in node.names:
                    if a.name in ("store", "Store"):
                        rep.flag("store", "%s imports %s from %s" % (where, a.name, node.module))
                    elif a.name in ("write_atomic", "*") or a.name.startswith("_"):
                        rep.flag("brain", "%s imports %s from %s" % (where, a.name, node.module))
        elif isinstance(node, ast.Attribute):
            own = isinstance(node.value, ast.Name) and node.value.id == "self"
            base = node.value.id if isinstance(node.value, ast.Name) else None
            if node.attr in ("store", "Store"):
                rep.flag("store", "%s uses .%s: the brain's Store (saved WiFi details, setup code, "
                         "pairing)" % (where, node.attr))
            elif node.attr == "nvm":
                rep.flag("store", "%s uses .nvm: the brain's permanent memory (Store, crash "
                         "counter)" % where)
            elif node.attr == "write_atomic":
                rep.flag("files", "%s uses write_atomic (writes a file)" % where)
            elif node.attr == "modules" and base == "sys":
                rep.flag("brain", "%s uses sys.modules (reaches every part of the running brain)"
                         % where)
            elif node.attr in ESCAPE_ATTRS:
                rep.flag("brain", "%s uses .%s (a way around these checks)" % (where, node.attr))
            elif node.attr.startswith("_") and not node.attr.startswith("__") and not own:
                rep.flag("brain", "%s uses the private name .%s" % (where, node.attr))
            if base in feed_modules:
                feed(node.attr, where)
        elif isinstance(node, ast.Name):
            if node.id in feed_names:
                feed(feed_names[node.id], where)
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            if node.func.id == "open":
                rep.flag("files", "%s opens a file: check which one" % where)
            elif node.func.id in ("getattr", "setattr") and len(node.args) > 1 \
                    and not isinstance(node.args[1], ast.Constant):
                rep.flag("brain", "%s uses %s with a computed name (hides what it reaches)"
                         % (where, node.func.id))
            elif node.func.id in ("globals", "vars", "locals"):
                rep.flag("brain", "%s uses %s() (a way around these checks)" % (where, node.func.id))
        elif isinstance(node, ast.Constant) and isinstance(node.value, (str, bytes)) \
                and id(node) not in docs:
            s = node.value if isinstance(node.value, str) else node.value.decode("utf-8", "replace")
            for word, what in SENSITIVE_TEXT.items():
                if word in s:
                    rep.flag("secrets", "%s names %r: %s" % (where, word, what))
            for host in HOST_RE.findall(s):
                online(where)
                host = host.strip(".").lower()
                if "." in host:
                    rep.hosts.setdefault(host, where)
                else:
                    rep.flag("network", "%s builds an internet address at run time: check where it "
                             "goes" % where)


def check_network(m, rep):
    """DEV-403: a product lists the hosts it contacts in the manifest (`network`)."""
    listed = m.get("network")
    declared = {h.lower() for h in listed if isinstance(h, str)} if isinstance(listed, list) else set()
    if rep.online and not isinstance(listed, list):
        rep.flag("network", '%s uses the network but the manifest has no "network" list of the '
                 "hosts it contacts" % rep.online)
    for host, where in sorted(rep.hosts.items()):
        if host not in declared:
            rep.flag("network", '%s contacts %s, which the manifest\'s "network" list does not '
                     "name" % (where, host))


def check_str_methods(name, tree, rep):
    """DEV-485: a call of a string method the brain lacks (s.capitalize(), also map(str.title, ...)).
    A method of the same name that the script defines itself is fine."""
    own = {n.name for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
    called = {id(n.func) for n in ast.walk(tree) if isinstance(n, ast.Call)}
    for node in ast.walk(tree):
        if not isinstance(node, ast.Attribute) or node.attr not in MISSING_STR_METHODS or node.attr in own:
            continue
        if id(node) in called or (isinstance(node.value, ast.Name) and node.value.id in ("str", "bytes")):
            hint = MISSING_STR_METHODS[node.attr]
            rep.error("circuitpython", "%s line %s uses .%s(): the brain's CircuitPython has no such string method, the "
                      "product would stop there%s" % (name, node.lineno, node.attr, "; " + hint if hint else ""))


def check_script(name, text, community, rep):
    size = len(text.encode("utf-8"))
    if size > SCRIPT_MAX_BYTES:
        rep.error("size", "%s is %.1f KB, more than %d KB: the brain runs out of memory. Make "
                  "a compact copy with tools/compact_product.py" % (name, size / 1024,
                                                                   SCRIPT_MAX_BYTES // 1024))
    elif size > SCRIPT_WARN_BYTES:
        rep.warn("size", "%s is %.1f KB (over %d KB): consider tools/compact_product.py"
                 % (name, size / 1024, SCRIPT_WARN_BYTES // 1024))
    head = "\n".join(text.splitlines()[:3])
    if "SPDX-License-Identifier: MIT" not in head:
        msg = "%s needs '# SPDX-License-Identifier: MIT' in its first lines" % name
        (rep.error if community else rep.warn)("header", msg)
    try:
        tree = ast.parse(text, filename=name)
    except SyntaxError as e:
        rep.error("syntax", "%s line %s: %s" % (name, e.lineno, e.msg))
        return
    docs = _docstring_nodes(tree)
    check_review(name, tree, docs, rep)
    check_str_methods(name, tree, rep)
    for node in ast.walk(tree):
        line = getattr(node, "lineno", "?")
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            mods = [a.name for a in node.names] if isinstance(node, ast.Import) else [node.module or ""]
            for mod in mods:
                top = mod.split(".")[0]
                if top in FORBIDDEN_MODULES:
                    rep.error("safety", "%s line %s imports %s (%s is not allowed in a product)"
                              % (name, line, top, FORBIDDEN_MODULES[top]))
                elif top in REVIEW_MODULES:
                    rep.warn("safety", "%s line %s imports %s (%s: the reviewer checks how it "
                             "is used)" % (name, line, top, REVIEW_MODULES[top]))
                elif top == "os" and isinstance(node, ast.ImportFrom):
                    for a in node.names:
                        if a.name in FORBIDDEN_OS_CALLS:
                            rep.error("safety", "%s line %s imports os.%s (no file changes or "
                                      "settings reads in a product)" % (name, line, a.name))
        elif isinstance(node, ast.Call):
            f = node.func
            if isinstance(f, ast.Name) and f.id == "open":
                mode = None
                if len(node.args) > 1 and isinstance(node.args[1], ast.Constant):
                    mode = node.args[1].value
                for kw in node.keywords:
                    if kw.arg == "mode" and isinstance(kw.value, ast.Constant):
                        mode = kw.value.value
                if mode is None and (len(node.args) > 1 or any(k.arg == "mode" for k in node.keywords)):
                    rep.error("safety", "%s line %s opens a file with a computed mode" % (name, line))
                elif isinstance(mode, str) and set(mode) & set("wax+"):
                    rep.error("safety", "%s line %s writes a file (open mode %r). Products must "
                              "not write files at run time (power loss corrupts the drive, "
                              "ADR-003); use c.settings" % (name, line, mode))
            elif isinstance(f, ast.Attribute) and isinstance(f.value, ast.Name) \
                    and f.value.id == "os" and f.attr in FORBIDDEN_OS_CALLS:
                rep.error("safety", "%s line %s calls os.%s (no file changes or settings reads "
                          "in a product)" % (name, line, f.attr))
        # DEV-270: __import__ / exec / eval / compile, also as a bare name (m = eval) or an
        # attribute (x.__import__), and any use of __builtins__. Module methods such as
        # re.compile are fine (only the attribute __import__ is flagged).
        if isinstance(node, ast.Name) and (node.id in DYNAMIC_CALLS or node.id == "__builtins__"):
            what = DYNAMIC_CALLS.get(node.id, "reaches the built-in functions")
            rep.error("safety", "%s line %s uses %s (it %s, which hides network and file access "
                      "from these checks)" % (name, line, node.id, what))
        elif isinstance(node, ast.Attribute) and node.attr in ("__import__", "__builtins__"):
            rep.error("safety", "%s line %s uses .%s (dynamic imports are not allowed in a "
                      "product)" % (name, line, node.attr))
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            s = node.value
            if "settings.toml" in s:
                rep.error("safety", "%s line %s mentions settings.toml (it holds the WiFi "
                          "password; products must not read it)" % (name, line))
            if id(node) not in docs and URL_RE.search(s):
                rep.warn("safety", "%s line %s contains a web address: products must not use "
                         "the network" % (name, line))
    for i, l in enumerate(text.splitlines(), 1):
        if SECRET_RE.search(l):
            rep.error("safety", "%s line %d looks like a password or key in the code. Never put "
                      "secrets in a product (it is readable on the device)" % (name, i))


def webp_size(b):
    """(width, height) of a WebP, or None."""
    if len(b) < 30 or b[:4] != b"RIFF" or b[8:12] != b"WEBP":
        return None
    kind = b[12:16]
    if kind == b"VP8X":
        return (1 + int.from_bytes(b[24:27], "little"), 1 + int.from_bytes(b[27:30], "little"))
    if kind == b"VP8 " and b[23:26] == b"\x9d\x01\x2a":
        return (int.from_bytes(b[26:28], "little") & 0x3FFF,
                int.from_bytes(b[28:30], "little") & 0x3FFF)
    if kind == b"VP8L" and b[20] == 0x2F:
        bits = int.from_bytes(b[21:25], "little")
        return ((bits & 0x3FFF) + 1, ((bits >> 14) & 0x3FFF) + 1)
    return None


def check_image(name, data, rep):
    if data is None:
        rep.error("image", "%s is named in the manifest but the file is missing" % name)
        return
    if len(data) > IMAGE_MAX_BYTES:
        rep.error("image", "%s is %.1f KB, more than %d KB" % (name, len(data) / 1024,
                                                             IMAGE_MAX_BYTES // 1024))
    size = webp_size(data)
    if size is None:
        rep.error("image", "%s is not a WebP picture" % name)
    elif size != IMAGE_SIZE:
        rep.error("image", "%s is %d x %d px, it must be 640 x 640" % ((name,) + size))


def check_licence(readme, rep):
    if readme is None:
        rep.error("licence", "README.md is missing (say what the product does and its licence)")
        return
    t = readme.lower()
    if "mit" not in t or ("cc by-sa" not in t and "cc-by-sa" not in t):
        rep.error("licence", "README.md must say the script is MIT and the manifest and picture "
                  "are CC BY-SA 4.0")


# --- product sources ------------------------------------------------------------------------

def _read(path, binary=False):
    try:
        with open(path, "rb" if binary else "r", **({} if binary else {"encoding": "utf-8"})) as f:
            return f.read()
    except OSError:
        return None


def file_digest(name, data):
    """(size, sha256) of a product file as the brain receives it: text files with LF line
    endings (as committed; a Windows checkout may have CRLF), other files byte for byte."""
    import hashlib
    if str(name).endswith(TEXT_EXTS):
        data = data.replace(b"\r\n", b"\n")
    return len(data), hashlib.sha256(data).hexdigest()


MPY_HEADER = b"C\x06"     # DEV-340: .mpy format 6 = mpy-cross 11.0.0 and 10.3.1 / CircuitPython 11.x and 10.x (see DEV-347, DEV-357)


def dest_problem(dest):
    """DEV-120: why the brain would refuse this file name, or None."""
    d = str(dest)
    stem, _, ext = d.rpartition(".")
    if d == "product.py":
        return None
    if stem in BRAIN_RESERVED or stem.startswith(("noknok", "adafruit_")):
        return "the name is reserved for the brain"
    if ext in ("py", "mpy") and stem in BRAIN_MODULES:
        return "the name is a built-in module of the brain"
    return None


def check_files(m, rep, bytes_for):
    """DEV-120: every files[] entry is there and matches its size / sha256."""
    files = [f for f in m.get("files", []) if isinstance(f, dict)]
    dests = [str(f.get("dest", "")) for f in files]
    if dests.count("product.py") > 1:
        rep.error("files", "files[] has more than one product.py")
    for d in sorted(set(x for x in dests if dests.count(x) > 1 and x != "product.py")):
        rep.error("files", "files[] has %s twice" % d)
    if len(files) > FILES_MAX:
        rep.error("files", "files[] has %d entries, the brain installs at most %d"
                  % (len(files), FILES_MAX))
    total = 0
    for f in files:
        dest = str(f.get("dest", ""))
        why = dest_problem(dest)
        if why:
            rep.error("files", "%s: %s; choose another file name" % (dest, why))
        name, data = bytes_for(f)
        if data is None:
            if not dest.endswith(".py"):          # .py files are reported by the script check
                rep.error("files", "%s (for %s) is missing" % (name, dest))
            continue
        size, sha = file_digest(dest, data)
        total += size
        if f.get("size") != size or f.get("sha256") != sha:
            rep.error("files", "%s: size / sha256 in the manifest do not match the file. Run "
                               "python tools/validate_product.py --fix-hashes ..." % dest)
        if dest.endswith(".mpy"):
            # DEV-340: only the .mpy format the brain's CircuitPython loads (mpy-cross 11.0.0 =
            # format 6, CircuitPython 11.x and 10.x). Another format would fail the install on the brain.
            if data[:2] != MPY_HEADER:
                rep.error("files", "%s: .mpy format %r, the brain (CircuitPython 11.x) loads %r: build "
                                   "it with tools/build_product_mpy.py (mpy-cross 11.0.0)"
                          % (dest, bytes(data[:2]), MPY_HEADER))
            src = dest[:-4] + ".py"
            sname, sdata = bytes_for(dict(f, dest=src, url=str(f.get("url", ""))[:-4] + ".py"))
            if sdata is None:
                rep.error("files", "%s: an .mpy needs its source %s next to it (the reviewer "
                                   "reads the source)" % (dest, src))
            else:   # DEV-340: the source the .mpy was built from gets the same safety checks
                check_script(sname, sdata.decode("utf-8", "replace"), m.get("source") == "community", rep)
    if total > FILES_MAX_BYTES:
        rep.error("files", "the files are %.1f KB together, the brain takes at most %d KB"
                  % (total / 1024, FILES_MAX_BYTES // 1024))


def validate_manifest_and_files(m, schema, rep, script_for, image_for, bytes_for=None):
    check_manifest(m, schema, rep)
    if not isinstance(m, dict):
        return
    if bytes_for is not None:
        check_files(m, rep, bytes_for)
    community = m.get("source") == "community"
    py = [f for f in m.get("files", []) if isinstance(f, dict) and str(f.get("dest", "")).endswith(".py")]
    if not any(f.get("dest") == "product.py" for f in py):
        rep.error("script", "files[] has no entry with dest 'product.py'")
    texts = []
    for f in py:
        name, text = script_for(f)
        if text is None:
            rep.error("script", "%s (for %s) is missing" % (name, f.get("dest")))
        else:
            texts.append(text)
            check_script(name, text, community, rep)
            # DEV-281: a product that reads public data must say so in the manifest (the app
            # shows "needs your home Wi-Fi").
            if FEEDS_IMPORT_RE.search(text) and "internet" not in (m.get("needs") or []):
                rep.error("needs", "%s imports noknok_feeds: the manifest must say "
                                   '"needs": ["internet"]' % name)
    # DEV-364 (ADR-015): product.py is a one-line stub, the product is the .mpy. The checks that
    # look INTO the code (board address, internet use) read the .py source next to each .mpy;
    # its safety and size checks already ran in check_files().
    for f in m.get("files", []):
        dest = str(f.get("dest", "")) if isinstance(f, dict) else ""
        if not dest.endswith(".mpy"):
            continue
        name, text = script_for(dict(f, dest=dest[:-4] + ".py", url=str(f.get("url", ""))[:-4] + ".py"))
        if text is None:
            continue                      # reported by check_files
        texts.append(text)
        if FEEDS_IMPORT_RE.search(text) and "internet" not in (m.get("needs") or []):
            rep.error("needs", "%s imports noknok_feeds: the manifest must say "
                               '"needs": ["internet"]' % name)
    check_network(m, rep)
    if texts:
        check_script_addresses(m, texts, rep)
    if m.get("image"):
        name, data = image_for(m)
        check_image(name, data, rep)


def validate_repo_product(root, entry, schema, seen_ids):
    pid = entry.get("id", "?")
    rep = Report(pid)
    if pid in seen_ids:
        rep.error("catalog", "id %r is in catalog.json more than once" % pid)
    seen_ids.add(pid)
    url = entry.get("manifest", "")
    if not url.startswith(RAW_MAIN + "manifests/"):
        rep.error("catalog", "manifest URL must start with %smanifests/" % RAW_MAIN)
        return rep
    mpath = os.path.join(root, url[len(RAW_MAIN):])
    raw = _read(mpath)
    if raw is None:
        rep.error("catalog", "%s does not exist" % url[len(RAW_MAIN):])
        return rep
    check_manifest_size(raw, rep)
    try:
        m = json.loads(raw)
    except ValueError as e:
        rep.error("manifest", "not valid JSON: %s" % e)
        return rep
    if isinstance(m, dict) and m.get("id") != pid:
        rep.error("catalog", "catalog id %r but manifest id %r" % (pid, m.get("id")))

    def script_for(f):
        u = str(f.get("url", ""))
        if not u.startswith(RAW_MAIN):
            return u, None
        rel = u[len(RAW_MAIN):]
        return rel, _read(os.path.join(root, rel))

    def bytes_for(f):
        u = str(f.get("url", ""))
        if not u.startswith(RAW_MAIN):
            return u, None
        rel = u[len(RAW_MAIN):]
        return rel, _read(os.path.join(root, rel), binary=True)

    def image_for(mm):
        u = str(mm.get("image", ""))
        rel = u[len(RAW_MAIN):] if u.startswith(RAW_MAIN) else u
        return rel, _read(os.path.join(root, rel), binary=True) if u.startswith(RAW_MAIN) else None

    validate_manifest_and_files(m, schema, rep, script_for, image_for, bytes_for)
    return rep


def check_manifest_size(raw, rep):
    size = len(raw.encode("utf-8"))
    if size > MANIFEST_MAX_BYTES:
        rep.error("size", "the manifest is %d bytes, more than %d: the brain runs out of memory "
                  "during setup. Put one entry per line without indentation and shorten the texts"
                  % (size, MANIFEST_MAX_BYTES))


def validate_folder(folder, schema):
    rep = Report(os.path.basename(os.path.normpath(folder)))
    raw = _read(os.path.join(folder, "manifest.json"))
    if raw is None:
        rep.error("manifest", "manifest.json is missing")
        return rep
    check_manifest_size(raw, rep)
    try:
        m = json.loads(raw)
    except ValueError as e:
        rep.error("manifest", "manifest.json is not valid JSON: %s" % e)
        return rep
    if isinstance(m, dict) and m.get("id"):
        rep.name = m["id"]

    def script_for(f):
        name = os.path.basename(str(f.get("dest", "")))
        return name, _read(os.path.join(folder, name))

    def bytes_for(f):
        name = os.path.basename(str(f.get("dest", "")))
        return name, _read(os.path.join(folder, name), binary=True)

    def image_for(_m):
        return "image.webp", _read(os.path.join(folder, "image.webp"), binary=True)

    validate_manifest_and_files(m, schema, rep, script_for, image_for, bytes_for)
    check_licence(_read(os.path.join(folder, "README.md")), rep)
    return rep


def _splice_files(raw, files):
    """The manifest text with only its files[] array replaced (the rest keeps its layout)."""
    mt = re.search(r'"files"\s*:\s*\[', raw)
    if not mt:
        raise ValueError("no files[] in the manifest")
    start = mt.end() - 1
    depth, i, in_str = 0, start, False
    while i < len(raw):
        ch = raw[i]
        if in_str:
            if ch == "\\":
                i += 1
            elif ch == '"':
                in_str = False
        elif ch == '"':
            in_str = True
        elif ch == "[":
            depth += 1
        elif ch == "]":
            depth -= 1
            if depth == 0:
                break
        i += 1
    line_start = raw.rfind("\n", 0, mt.start()) + 1
    indent = raw[line_start:mt.start()]
    nl = "\r\n" if "\r\n" in raw else "\n"
    if indent.strip():                     # compact JSON: "files" shares its line
        block = json.dumps(files, ensure_ascii=False)
    else:
        block = json.dumps(files, indent=2, ensure_ascii=False).replace("\n", nl + indent)
    return raw[:start] + block + raw[i + 1:]


def fix_hashes(manifest_path, bytes_for):
    """Write size + sha256 of every files[] entry into the manifest. True if it changed."""
    with open(manifest_path, "r", encoding="utf-8", newline="") as fh:
        raw = fh.read()
    m = json.loads(raw)
    for f in m.get("files", []):
        if not isinstance(f, dict):
            continue
        name, data = bytes_for(f)
        if data is None:
            print("  %s: %s not found, size / sha256 left as they are" % (manifest_path, name))
            continue
        f["size"], f["sha256"] = file_digest(str(f.get("dest", "")), data)
    new = _splice_files(raw, m["files"])
    if json.loads(new) != m:
        raise ValueError("internal: the rewritten manifest differs (%s)" % manifest_path)
    if new == raw:
        return False
    with open(manifest_path, "w", encoding="utf-8", newline="") as fh:
        fh.write(new)
    print("  %s: size / sha256 updated" % manifest_path)
    return True


def _fix_repo(root, ids, all_):
    cat = json.loads(_read(os.path.join(root, "manifests", "catalog.json")) or "{}")
    for e in cat.get("products", []):
        url = e.get("manifest", "")
        if (all_ or e.get("id") in ids) and url.startswith(RAW_MAIN):
            def bytes_for(f):
                u = str(f.get("url", ""))
                if not u.startswith(RAW_MAIN):
                    return u, None
                return u, _read(os.path.join(root, u[len(RAW_MAIN):]), binary=True)
            fix_hashes(os.path.join(root, url[len(RAW_MAIN):]), bytes_for)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Check noknok products before publishing.")
    ap.add_argument("ids", nargs="*", help="product ids from catalog.json")
    ap.add_argument("--all", action="store_true", help="every product in catalog.json")
    ap.add_argument("--folder", help="a submission folder (manifest.json, product.py, ...)")
    ap.add_argument("--schema", help="path to product-manifest.schema.json")
    ap.add_argument("--root", default=os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
    ap.add_argument("--json", action="store_true", help="print a JSON report")
    ap.add_argument("--fix-hashes", action="store_true",
                    help="write size + sha256 of every files[] entry into the manifest first")
    a = ap.parse_args(argv)
    schema = load_schema(a.schema)
    if a.fix_hashes:
        if a.folder:
            fix_hashes(os.path.join(a.folder, "manifest.json"),
                       lambda f: (str(f.get("dest")), _read(os.path.join(
                           a.folder, os.path.basename(str(f.get("dest", "")))), binary=True)))
        if a.all or a.ids:
            _fix_repo(a.root, a.ids, a.all)

    reports = []
    if a.folder:
        reports.append(validate_folder(a.folder, schema))
    if a.all or a.ids:
        cat = _read(os.path.join(a.root, "manifests", "catalog.json"))
        if cat is None:
            print("manifests/catalog.json not found under %s" % a.root)
            return 2
        entries = json.loads(cat).get("products", [])
        seen = set()
        for e in entries:
            if a.all or e.get("id") in a.ids:
                reports.append(validate_repo_product(a.root, e, schema, seen))
            else:
                seen.add(e.get("id"))
        for missing in set(a.ids) - {e.get("id") for e in entries}:
            r = Report(missing)
            r.error("catalog", "id %r is not in manifests/catalog.json" % missing)
            reports.append(r)
    if not reports:
        ap.print_help()
        return 2
    if a.json:
        print(json.dumps([r.as_dict() for r in reports], indent=2))
    else:
        for r in reports:
            r.print()
        bad = sum(1 for r in reports if r.errors)
        look = sum(1 for r in reports if r.flags)
        print("\n%d product(s) checked, %d with errors, %d with REVIEW flags for a person."
              % (len(reports), bad, look))
    return 1 if any(r.errors for r in reports) else 0


if __name__ == "__main__":
    sys.exit(main())
