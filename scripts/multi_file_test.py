# SPDX-FileCopyrightText: 2026 noknok (Christopher Houben)
# SPDX-License-Identifier: MIT
#
# multi_file_test.py - DEV-120 test product (not in the catalog): proves that the brain
# installs every files[] entry. product.py imports a helper module (mf_colors.py), which
# reads a data file (mf_colors.json) from the same slot folder. One LED Button: each press
# shows the next colour of the list. Prints "DEV-120 multi-file OK" when all three are there.
from noknok import Conductor
import mf_colors

c = Conductor()
c.enumerate_all()
btn = c.ledbutton[0] if c.ledbutton else None
colors = mf_colors.load()
print("DEV-120 multi-file OK: helper %s, %d colours from mf_colors.json"
      % (mf_colors.VERSION, len(colors)))

i = 0
was = False
if btn:
    btn.set_color(*colors[0])
while True:
    st = btn.read() if btn else None
    pressed = bool(st and st.pressed)
    if pressed and not was:
        i = (i + 1) % len(colors)
        btn.set_color(*colors[i])
    was = pressed
    c.sleep(0.03)
