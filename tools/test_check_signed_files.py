#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Self-test of check_signed_files.py:  python -I tools/test_check_signed_files.py"""
import json
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from check_signed_files import RAW, problems  # noqa: E402


def repo(extra=(), catalog=RAW + "manifests/a.json"):
    """The names check_signed_files complains about, for a small product plus `extra` files."""
    with tempfile.TemporaryDirectory() as tmp:
        files = {
            "manifests/a.json": json.dumps({"files": [{"url": RAW + "scripts/a.py"},
                                                      {"url": RAW + "scripts/a_core.mpy"}]}),
            "manifests/catalog.json": json.dumps({"products": [{"manifest": catalog}]}),
            "scripts/a.py": "", "scripts/a_core.mpy": "", "scripts/a_core.py": "", "scripts/src/a.py": "",
        }
        files.update({name: "" for name in extra})
        for name, text in files.items():
            path = Path(tmp, name)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        return [name for name, _ in problems(tmp)]


assert repo() == []
assert repo(["docs/x.md", "tools/x.py", "images/x.webp"]) == []
assert repo(["scripts/new.py"]) == ["scripts/new.py"]
assert repo(["scripts/new.mpy"]) == ["scripts/new.mpy"]
assert repo(["scripts/src/new.mpy"]) == ["scripts/src/new.mpy"]
for url in ("https://example.com/a.json", RAW + "manifests/missing.json", RAW + "scripts/a.py",
            RAW + "manifests/catalog.json"):
    assert repo(catalog=url) == ["manifests/catalog.json"], url
print("ok")
