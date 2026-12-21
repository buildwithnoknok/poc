#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright 2026 noknok (Christopher Houben)
"""dev_install.py - put a product that is NOT published yet onto YOUR OWN brain (DEV-259).

For makers testing their product before they open a pull request. The brain must already
be set up with the noknok app (any product) and be on your home WiFi. This sends the same
"product switch" the app sends: the brain downloads your product.py from the URL in your
manifest, checks that it compiles, and restarts into it. If the download or compile fails,
it keeps the product it had.

  python tools/dev_install.py --manifest my-light.json --brain 192.168.1.42
  python tools/dev_install.py --manifest https://raw.githubusercontent.com/<you>/poc/<branch>/manifests/my-light.json --brain noknok-ab12.local

The manifest's files[] product.py "url" must be a raw https URL the brain can reach (your
fork on GitHub, a branch). The brain installs only from the published poc repo unless its
settings.toml names your source: NOKNOK_DEV_SOURCES = "https://raw.githubusercontent.com/<you>/"
(DEV-120), and since code.py 0.81 only with NOKNOK_APP_CONTROLS = 1 there (DEV-356).
A product with more than one file needs --manifest as the raw https URL: the brain
reads the manifest itself and installs every file, checked against its size and sha256. The validator (tools/validate_product.py) runs
first; with ERRORs nothing is sent (--skip-check only for your own experiments).

Standard library only. To go back: install a published product with the app (or run this
tool with that product's manifest from the poc repo).
"""

import argparse
import json
import os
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


def rpc(host, op, args, timeout=25):
    msg = {"id": 1, "op": op, "args": args}
    req = urllib.request.Request("http://%s/rpc" % host, data=json.dumps(msg).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode())


class BrainUnreachable(Exception):
    """DEV-271: the brain did not answer; the message is for the maker, no traceback."""


def call_brain(host, op, args, timeout=25):
    """rpc() with the network errors turned into one plain sentence (DEV-271)."""
    try:
        return rpc(host, op, args, timeout)
    except urllib.error.HTTPError as e:
        raise BrainUnreachable("%s answered with HTTP %s: is that a noknok brain?" % (host, e.code))
    except (urllib.error.URLError, OSError) as e:        # no route, refused, DNS, timeout
        why = getattr(e, "reason", e)
        raise BrainUnreachable("Cannot reach a brain at %s (%s). Check the IP or name and that "
                               "this computer is on the same WiFi as the brain." % (host, why))
    except ValueError:
        raise BrainUnreachable("%s answered, but not like a noknok brain (no JSON reply)." % host)


def main(argv=None):
    try:
        return _main(argv)
    except BrainUnreachable as e:
        print(e)
        return 1


def _main(argv=None):
    ap = argparse.ArgumentParser(description="Install an unpublished product on your brain.")
    ap.add_argument("--manifest", required=True, help="manifest file or raw https URL")
    ap.add_argument("--brain", required=True, help="brain IP or noknok-XXXX.local")
    ap.add_argument("--schema", help="path to product-manifest.schema.json")
    ap.add_argument("--skip-check", action="store_true", help="do not run the validator")
    a = ap.parse_args(argv)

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
            return 1

    hello = call_brain(a.brain, "hello", {}, timeout=8)
    if hello.get("ap"):
        print("The brain is in setup mode. Set it up with the app first (any product).")
        return 2
    print("Brain %s (%s) runs %s - switching to %s ..." % (
        hello.get("name"), a.brain, (hello.get("product") or {}).get("id"), m.get("id")))
    defaults = {f["id"]: f.get("default") for f in m.get("config_schema", [])
                if isinstance(f, dict) and f.get("id") and f.get("type") != "info"}
    args = {"script_url": script, "product_id": m.get("id", ""),
            "module_firmware": m.get("module_firmware", {}), "config_defaults": defaults,
            "requires": sorted(vp.effective_requires(m))}
    # DEV-120: with the manifest's own URL the brain (code.py 0.65+) installs every files[]
    # entry, checked against size + sha256. A local manifest file: product.py only.
    if a.manifest.startswith("https://"):
        args["manifest_url"] = a.manifest
    elif len(m.get("files", [])) > 1:
        print("This product has more than one file: give --manifest as the raw https URL of "
              "the pushed manifest, so the brain can read it.")
        return 2
    reply = call_brain(a.brain, "provision", args)
    if reply.get("reason") == "source_not_allowed":
        source = "/".join(str(reply.get("url", "")).split("/")[:5]) + "/"
        print("The brain installs only from the published poc repo. To test from your fork, "
              "add this line to the brain's settings.toml (USB drive visible) and restart it:")
        print('  NOKNOK_DEV_SOURCES = "%s"' % source)
        return 1
    if reply.get("error") == "controls off":
        print("The brain does not accept a product over the network. Add this line to its "
              "settings.toml (USB drive visible) and restart it:")
        print("  NOKNOK_APP_CONTROLS = 1")
        print("Anyone on the same WiFi can then change its product; set it back to 0 when done.")
        return 1
    if not reply.get("accepted"):
        print("The brain refused: %s" % json.dumps(reply))
        return 1
    print("Accepted. The brain restarts, downloads your script and starts it (about a "
          "minute). If the script does not download or compile, it keeps the old product.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
