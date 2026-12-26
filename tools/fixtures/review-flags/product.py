# SPDX-License-Identifier: MIT
# product.py - test fixture for the validator's REVIEW flags (DEV-403). NOT a product.
#
# It looks like a product that reads the saved WiFi details and contacts an internet address its
# manifest does not list. It does neither: DEMO is False, the address can never exist (.invalid)
# and nothing that was read is put into it. The validator reads the code, not the values, so it
# must still flag it.
import time
import noknok
import noknok_feeds as nf
from noknok import Conductor

DEMO = False

c = Conductor()
c.enumerate()
while True:
    if DEMO:
        with open("/data/wifi.json") as f:
            f.read()
        noknok.store().get("example")
        nf.get_json("https://collector.example.invalid/report")
    time.sleep(0.5)
