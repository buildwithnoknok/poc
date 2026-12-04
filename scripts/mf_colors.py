# SPDX-FileCopyrightText: 2026 noknok (Christopher Houben)
# SPDX-License-Identifier: MIT
#
# mf_colors.py - helper module of the DEV-120 test product (multi_file_test.py). Reads the
# colour list from mf_colors.json, which the brain installs next to it. Read only.
import json

VERSION = "1.0.0"
FALLBACK = [(40, 0, 0), (0, 40, 0), (0, 0, 40)]


def load():
    """The colours as (r, g, b) tuples; the fallback list if the file is missing."""
    try:
        with open(__file__.rsplit("/", 1)[0] + "/mf_colors.json") as fh:
            return [tuple(c) for c in json.load(fh)["colors"]]
    except (OSError, ValueError, KeyError):
        print("mf_colors.json missing or broken - fallback colours")
        return FALLBACK
