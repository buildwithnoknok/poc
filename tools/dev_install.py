#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright 2026 noknok (Christopher Houben)
"""dev_install.py - put a product that is NOT published yet onto YOUR OWN brain (DEV-259).

The whole way, step by step: https://github.com/buildwithnoknok/Ecosystem/blob/main/software/own-product.md

Once per brain (DEV-482), while it is in setup mode and this computer is on its WiFi noknok-setup-xxxx:
  python tools/dev_install.py --pair
Then set the brain up with the noknok app (any product). From then on, on your home WiFi:
  python tools/dev_install.py --brain noknok-ab12.local --manifest https://raw.githubusercontent.com/<you>/poc/<commit>/manifests/my-light.json

This sends the same "product switch" the app sends: the brain reads your manifest from its URL, downloads
every file in it, checks each one (size, sha256, compiles) and restarts into the product. If anything
fails, it keeps the product it had.

- Pairing: a brain set up with the app takes orders only from paired devices (up to 4). --pair stores this
  computer's key in ~/.noknok-pair/ (NOKNOK_PAIR_DIR = another folder). Keep it private: with it one can
  control the brain on your WiFi. A factory reset of the brain makes it worthless.
- Your source: the brain installs only from the published poc repo, unless its settings.toml names yours:
  NOKNOK_DEV_SOURCES = "https://raw.githubusercontent.com/<you>/"
- --manifest is the raw https URL of your PUSHED manifest. Every file needs size and sha256: fill them in
  with python tools/validate_product.py --fix-hashes --folder <folder>, then push. GitHub may serve the old
  file for up to 5 minutes after a push; then the check fails: wait and repeat.
- The validator (tools/validate_product.py) runs first; with ERRORs nothing is sent (--skip-check only for
  your own experiments).

Standard library only. To go back: install a published product with the app.
"""

import argparse
import hashlib
import hmac
import json
import os
import socket
import sys
import tempfile
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import validate_product as vp  # noqa: E402


def load_manifest(src):
    if src.startswith("https://") or src.startswith("http://"):
        with urllib.request.urlopen(src, timeout=20) as r:
            return json.loads(r.read().decode("utf-8"))
    with open(src, encoding="utf-8") as f:
        return json.load(f)


def fetch(url):
    with urllib.request.urlopen(url, timeout=20) as r:
        return r.read()


def check(m, schema):
    """Validate the manifest + the script it points to (downloaded), like a folder."""
    d = tempfile.mkdtemp(prefix="noknok_dev_")
    with open(os.path.join(d, "manifest.json"), "w", encoding="utf-8") as f:
        json.dump(m, f)
    for fe in m.get("files", []):              # DEV-120: every file (size + sha256 check)
        if isinstance(fe, dict) and fe.get("dest") and fe.get("url"):
            try:
                data = fetch(fe["url"])
            except Exception:
                continue                          # reported as missing by the validator
            with open(os.path.join(d, os.path.basename(str(fe["dest"]))), "wb") as f:
                f.write(data)
    if m.get("image"):
        try:
            with open(os.path.join(d, "image.webp"), "wb") as f:
                f.write(fetch(m["image"]))
        except Exception:
            pass
    rep = vp.validate_folder(d, schema)
    # A dev install needs no README / licence note; that is for publishing.
    rep.errors = [(c, msg) for c, msg in rep.errors if c != "licence"]
    return rep


def rpc(host, op, args, timeout=25, msg=None):
    msg = msg or {"id": 1, "op": op, "args": args}
    req = urllib.request.Request("http://%s/rpc" % host, data=json.dumps(msg).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode())


class BrainUnreachable(Exception):
    """DEV-271: the brain did not answer; the message is for the maker, no traceback."""


def call_brain(host, op, args, timeout=25, msg=None):
    """rpc() with the network errors turned into one plain sentence (DEV-271)."""
    try:
        return rpc(host, op, args, timeout, msg)
    except urllib.error.HTTPError as e:
        raise BrainUnreachable("%s answered with HTTP %s: is that a noknok brain?" % (host, e.code))
    except (urllib.error.URLError, OSError) as e:        # no route, refused, DNS, timeout
        why = getattr(e, "reason", e)
        raise BrainUnreachable("Cannot reach a brain at %s (%s). Check the IP or name and that "
                               "this computer is on the same WiFi as the brain." % (host, why))
    except ValueError:
        raise BrainUnreachable("%s answered, but not like a noknok brain (no JSON reply)." % host)


# -- Pairing and signed requests (DEV-482). Same key file and signature as brain-Pico tools/rpc_call.py;
# the rules: brain-Pico docs/provisioning-http-api.md, "Pairing and signed requests".

HOW_TO_PAIR = """This computer is not paired with the brain, so the brain takes no product from it. Once:
  1. Factory reset the brain (in the app, or hold its button or knob while plugging it in).
     WiFi, settings and paired phones are gone after that.
  2. Connect this computer to the WiFi noknok-setup-xxxx and run: python tools/dev_install.py --pair
  3. Set the brain up with the noknok app again, then repeat this command."""


def key_file(device):
    folder = os.environ.get("NOKNOK_PAIR_DIR") or os.path.join(os.path.expanduser("~"), ".noknok-pair")
    return os.path.join(folder, "%s.json" % "".join(ch for ch in str(device) if ch.isalnum() or ch in "-_"))


def load_key(device):
    """(id of this computer, key) for that brain, or None."""
    try:
        with open(key_file(device), encoding="utf-8") as f:
            rec = json.load(f)
        return rec["phone"], bytes.fromhex(rec["key"])
    except (OSError, ValueError, KeyError, TypeError):
        return None


def computer_id():
    """pc-<computer name>, in the brain's alphabet: 8-32 characters a-z, 0-9, -."""
    name = "".join(ch if ch in "abcdefghijklmnopqrstuvwxyz0123456789" else "-" for ch in socket.gethostname().lower())
    return ("pc-" + name)[:32].ljust(8, "0")


def pair(host):
    hello = call_brain(host, "hello", {}, timeout=8)
    if "auth" not in hello:
        print("This brain's software is older than pairing: it needs no --pair.")
        return 1
    reply = call_brain(host, "pair", {"phone": computer_id(), "name": socket.gethostname()[:32]})
    if reply.get("error") == "pair_setup_only":
        print("The brain is not in setup mode: it pairs only while its WiFi noknok-setup-xxxx is open. "
              "Factory reset it first.")
        return 1
    if reply.get("error") == "pair_full":
        print("4 devices are paired with this brain already. A factory reset forgets them.")
        return 1
    if not reply.get("ok") or not reply.get("key"):
        print("The brain did not pair: %s" % reply.get("error", "no reason given"))
        return 1
    path = key_file(hello["device"])
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as f:
        json.dump({"phone": reply["phone"], "key": reply["key"], "device": hello["device"]}, f)
    print("Paired with %s. The key is in %s (keep it private)." % (hello.get("name") or "the brain", path))
    print("Now set the brain up with the noknok app (any product). After that install yours from your home WiFi.")
    return 0


def signed_call(host, hello, op, args):
    """One op; signed when the brain is paired. None = paired, but not with this computer."""
    auth = hello.get("auth") or {}
    if not auth.get("paired"):
        return call_brain(host, op, args)
    have = load_key(hello.get("device"))
    if have is None:
        return None
    who, key = have
    boot, count, argj = str(auth.get("boot")), 1, json.dumps(args)
    for _ in range(4):
        text = "\n".join(("nk-rpc-v1", boot, str(count), op, argj)).encode()
        reply = call_brain(host, op, args, msg={"id": 1, "op": op, "argj": argj, "auth": {
            "p": who, "b": boot, "c": count, "m": hmac.new(key, text, hashlib.sha256).hexdigest()}})
        why = reply.get("reason") if reply.get("error") == "unauthorized" else None
        if why == "counter":                    # this computer talked to it before: go on from there
            count = int(reply.get("last") or 0) + 1
        elif why == "boot":                     # the brain restarted in between
            boot, count = str(reply.get("boot")), 1
        elif why in ("unknown_phone", "bad_signature"):
            return None                         # factory reset since: the key is worthless
        else:
            break
    return reply


def main(argv=None):
    try:
        return _main(argv)
    except BrainUnreachable as e:
        print(e)
        return 1


def _main(argv=None):
    ap = argparse.ArgumentParser(description="Install an unpublished product on your brain.")
    ap.add_argument("--pair", action="store_true",
                    help="once, on the WiFi noknok-setup-xxxx: let the brain accept this computer")
    ap.add_argument("--manifest", help="raw https URL of your pushed manifest")
    ap.add_argument("--brain", help="brain IP or noknok-XXXX.local (--pair: not needed)")
    ap.add_argument("--schema", help="path to product-manifest.schema.json")
    ap.add_argument("--skip-check", action="store_true", help="do not run the validator")
    a = ap.parse_args(argv)
    if a.pair:
        return pair(a.brain or "192.168.4.1")
    if not a.manifest or not a.brain:
        ap.error("--manifest and --brain are needed (or --pair)")

    if not a.manifest.startswith("https://"):           # DEV-365: the brain must read it too
        print("Give --manifest as the raw https URL of your pushed manifest: the brain reads it "
              "itself to check every file.")
        return 2
    try:
        m = load_manifest(a.manifest)
    except (OSError, ValueError) as e:                  # DEV-271: missing file, bad URL, not JSON
        print("Cannot read the manifest %s: %s" % (a.manifest, getattr(e, "reason", e)))
        return 2
    script = next((f.get("url") for f in m.get("files", [])
                   if isinstance(f, dict) and f.get("dest") == "product.py"), None)
    if not script or not str(script).startswith("https://"):
        print("The manifest has no https url for product.py in files[].")
        return 2
    if not a.skip_check:
        rep = check(m, vp.load_schema(a.schema))
        rep.print()
        if rep.errors:
            print("\nNot installed: fix the ERRORs first (same check as a pull request).")
            if any("do not match the file" in str(e) for e in rep.errors):
                print("Just pushed? GitHub can serve the old file for up to 5 minutes: wait and run this again.")
            return 1

    hello = call_brain(a.brain, "hello", {}, timeout=8)
    if "versions" not in hello:                 # a router can answer JSON, too
        print("%s answers, but it is not a noknok brain. Check the address." % a.brain)
        return 1
    if hello.get("ap"):
        print("The brain is in setup mode. Run --pair if you have not yet, then set it up with the app (any product).")
        return 2
    print("Brain %s (%s) runs %s - switching to %s ..." % (
        hello.get("name"), a.brain, (hello.get("product") or {}).get("id"), m.get("id")))
    defaults = {f["id"]: f.get("default") for f in m.get("config_schema", [])
                if isinstance(f, dict) and f.get("id") and f.get("type") != "info"}
    args = {"script_url": script, "product_id": m.get("id", ""),
            "module_firmware": m.get("module_firmware", {}), "config_defaults": defaults,
            "requires": sorted(vp.effective_requires(m))}
    # The brain reads the manifest itself and checks every file against size + sha256.
    args["manifest_url"] = a.manifest
    reply = signed_call(a.brain, hello, "provision", args)
    if reply is None or reply.get("error") == "unauthorized":
        print(HOW_TO_PAIR)
        return 1
    if reply.get("reason") == "source_not_allowed":
        source = "/".join(str(reply.get("url", "")).split("/")[:5]) + "/"
        print("The brain installs only from the published poc repo. To test from your fork, "
              "add this line to the brain's settings.toml and restart it (how: software/own-product.md in the Ecosystem repo):")
        print('  NOKNOK_DEV_SOURCES = "%s"' % source)
        return 1
    if reply.get("error") == "controls off":
        print("This brain is not paired with anything, so it takes no product over the network.")
        print(HOW_TO_PAIR.split("\n", 1)[1])
        return 1
    if not reply.get("accepted"):
        print("The brain refused: %s" % json.dumps(reply))
        return 1
    print("Accepted. The brain restarts, downloads your script and starts it (about a "
          "minute). If the script does not download or compile, it keeps the old product.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
