#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""check_signed_files.py - is every product file covered by a signed manifest? (DEV-59)

  python -I tools/check_signed_files.py [<poc folder>]

The signatures themselves, and size + sha256 of every file a manifest lists, are checked by
brain-Pico tools/signing/ci_verify.py. This closes what that leaves open:

  1. every file in scripts/ is listed by a manifest in manifests/. Two kinds are never installed on a
     brain and need no entry: the sources in scripts/src/, and the readable scripts/<name>.py next to
     a listed scripts/<name>.mpy.
  2. every entry of manifests/catalog.json points to a manifest in manifests/ of this repository,
     so the app cannot be sent to a manifest nobody checked.

Docs, tools and pictures are not product files and pass. Needs only Python. Exit code 0 good, 1 errors.
"""
import json
import os
import re
import sys
from pathlib import Path

RAW = "https://raw.githubusercontent.com/buildwithnoknok/poc/main/"
MANIFEST_URL = re.compile(re.escape(RAW) + r"manifests/([\w-]+\.json)$")


def listed(poc):
    """Every repo path that some manifest lists in files[]. A broken manifest lists nothing here:
    ci_verify.py reports it."""
    out = set()
    for path in (poc / "manifests").rglob("*.json"):
        try:
            for f in json.loads(path.read_bytes())["files"]:
                url = str(f["url"])
                if url.startswith(RAW):
                    out.add(url[len(RAW):])
        except (ValueError, KeyError, TypeError):
            pass
    return out


def problems(poc):
    poc = Path(poc)
    known, bad = listed(poc), []
    for path in sorted((poc / "scripts").rglob("*")):
        if path.is_dir():
            continue
        name = path.relative_to(poc).as_posix()
        if name.startswith("scripts/src/") and name.endswith(".py"):
            continue
        if name in known or (name.endswith(".py") and name[:-3] + ".mpy" in known):
            continue
        bad.append((name, "no signed manifest lists this file"))
    catalog = "manifests/catalog.json"
    try:
        entries = [str(p["manifest"]) for p in json.loads((poc / catalog).read_bytes())["products"]]
    except (OSError, ValueError, KeyError, TypeError) as e:
        return bad + [(catalog, "cannot be read: %r" % (e,))]
    for url in entries:
        m = MANIFEST_URL.match(url)
        if not m or m.group(1) == "catalog.json" or not (poc / "manifests" / m.group(1)).is_file():
            bad.append((catalog, "points to %r, which is not a manifest in manifests/" % url[:200]))
    return bad


def main(argv):
    found = problems(argv[0] if argv else ".")
    for name, text in found:
        # ascii(): a file name from a branch must not give GitHub Actions a command
        print("  ERROR    %s: %s" % (ascii(name), text))
        if os.environ.get("GITHUB_ACTIONS"):
            print("::error::%s: %s" % (ascii(name), text.replace("%", "%25")))
    print("FAILED: %d file(s) not covered" % len(found) if found else "PASSED: every product file is covered")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
