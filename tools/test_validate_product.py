#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright 2026 noknok (Christopher Houben)
"""Tests for validate_product.py (DEV-255): one good submission folder passes, and one
broken copy per check fails with its own message. Standard library only.

Run from the poc repo root:  python tools/test_validate_product.py
"""

import json
import os
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import validate_product as vp  # noqa: E402

ROOT = os.path.join(HERE, "..")
GOOD_IMAGE = os.path.join(ROOT, "images", "whack-a-mole-v1.webp")

GOOD_MANIFEST = {
    "id": "test-light-v1", "name": "Test Light", "version": "1.0.0", "author": "ada",
    "setup_pattern": "Setup 1 (I2C only)",
    "description": "A test product.", "source": "community",
    "maker": {"name": "Ada", "url": "https://ada.example"},
    "image": "https://raw.githubusercontent.com/buildwithnoknok/poc/main/images/test-light-v1.webp",
    "modules_required": [{"type": "led_button", "count": 1}],
    "module_firmware": {"led_button": {"min": "2.1.0"}},
    "files": [{"dest": "product.py", "url": "https://raw.githubusercontent.com/buildwithnoknok/"
               "poc/main/scripts/test_light.py", "version": "1.0.0", "required": True}],
}
GOOD_SCRIPT = ("# SPDX-License-Identifier: MIT\n"
               "import time\nfrom noknok import Conductor\n\n"
               "c = Conductor()\nc.enumerate()\nwhile True:\n    time.sleep(0.1)\n")


def image_bytes():
    with open(GOOD_IMAGE, "rb") as f:
        return f.read()


GOOD_README = "Test Light. Script: MIT. Manifest and picture: CC BY-SA 4.0.\n"


class ValidatorTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.schema = vp.load_schema(os.environ.get("NOKNOK_SCHEMA"))

    def folder(self, manifest=None, script=GOOD_SCRIPT, readme=GOOD_README,
               image=GOOD_IMAGE, extra=None, fix=True):
        d = tempfile.mkdtemp(prefix="dev255_")
        self.addCleanup(shutil.rmtree, d)
        m = GOOD_MANIFEST if manifest is None else manifest
        with open(os.path.join(d, "manifest.json"), "w", encoding="utf-8") as f:
            f.write(m if isinstance(m, str) else json.dumps(m))
        if script is not None:
            with open(os.path.join(d, "product.py"), "w", encoding="utf-8") as f:
                f.write(script)
        if readme is not None:
            with open(os.path.join(d, "README.md"), "w", encoding="utf-8") as f:
                f.write(readme)
        if isinstance(image, bytes):
            with open(os.path.join(d, "image.webp"), "wb") as f:
                f.write(image)
        elif image:
            shutil.copy(image, os.path.join(d, "image.webp"))
        for name, text in (extra or {}).items():
            with open(os.path.join(d, name), "wb" if isinstance(text, bytes) else "w",
                      **({} if isinstance(text, bytes) else {"encoding": "utf-8"})) as f:
                f.write(text)
        if fix and not isinstance(m, str):     # DEV-120: size + sha256 as --fix-hashes writes them
            vp.fix_hashes(os.path.join(d, "manifest.json"), lambda f: (
                f.get("dest"), vp._read(os.path.join(d, str(f.get("dest"))), binary=True)))
        self.last = d
        return vp.validate_folder(d, self.schema)

    def assertFails(self, rep, check, words):
        hits = [m for c, m in rep.errors if c == check]
        self.assertTrue(hits, "expected an error in [%s], got %r" % (check, rep.errors))
        self.assertTrue(any(words.lower() in m.lower() for m in hits),
                        "message %r does not mention %r" % (hits, words))

    def with_(self, **kw):
        m = json.loads(json.dumps(GOOD_MANIFEST))
        m.update(kw)
        return m

    # --- the good folder -------------------------------------------------------------------
    def test_good_folder_passes(self):
        rep = self.folder()
        self.assertEqual(rep.errors, [])
        self.assertEqual(rep.name, "test-light-v1")

    def test_no_image_is_fine(self):
        m = self.with_()
        del m["image"]
        self.assertEqual(self.folder(manifest=m, image=None).errors, [])

    # --- one broken fixture per check ------------------------------------------------------
    def test_manifest_not_json(self):
        self.assertFails(self.folder(manifest="{oops"), "manifest", "not valid JSON")

    def test_manifest_schema_missing_field(self):
        m = self.with_()
        del m["name"]
        self.assertFails(self.folder(manifest=m), "manifest", "missing 'name'")

    def test_unknown_module_type(self):
        m = self.with_(modules_required=[{"type": "laser", "count": 1}])
        self.assertFails(self.folder(manifest=m), "manifest", "laser")

    def test_firmware_for_module_not_required(self):
        m = self.with_(module_firmware={"led_button": {"min": "2.1.0"}, "knob": {"min": "2.0.0"}})
        self.assertFails(self.folder(manifest=m), "modules", "knob")

    # --- DEV-268: brain capabilities ------------------------------------------------------
    USB = [{"type": "usb_leds_16x", "count": 1}]
    USB_FW = {"usb_leds_16x": {"min": "2.2.1"}}

    def test_old_manifest_with_brain_type_still_passes_with_a_warning(self):
        rep = self.folder(manifest=self.with_(brain_type="pico_w"))
        self.assertEqual(rep.errors, [])
        self.assertTrue(any(c == "requires" and "brain_type" in m for c, m in rep.warnings))

    def test_usb_product_without_requires_is_derived(self):
        m = self.with_(modules_required=self.USB, module_firmware=self.USB_FW)
        self.assertEqual(self.folder(manifest=m).errors, [])
        self.assertEqual(vp.effective_requires(m), {"usb_host"})
        self.assertEqual(vp.effective_requires(self.with_()), set())

    def test_usb_product_with_requires_usb_host_passes(self):
        m = self.with_(modules_required=self.USB, module_firmware=self.USB_FW,
                       requires=["usb_host"])
        self.assertEqual(self.folder(manifest=m).errors, [])

    def test_requires_that_hides_usb_host_fails(self):
        m = self.with_(modules_required=self.USB, module_firmware=self.USB_FW, requires=["i2c_b"])
        self.assertFails(self.folder(manifest=m), "requires", "usb_host")

    def test_requires_unknown_capability_fails(self):
        self.assertFails(self.folder(manifest=self.with_(requires=["laser"])), "manifest", "laser")

    def test_requires_twice_fails(self):
        m = self.with_(requires=["i2c_b", "i2c_b"])
        self.assertFails(self.folder(manifest=m), "requires", "twice")

    def test_feeds_import_needs_internet(self):
        s = GOOD_SCRIPT + "import noknok_feeds as nf\n"
        self.assertFails(self.folder(script=s), "needs", "internet")
        rep = self.folder(script=s, manifest=self.with_(needs=["internet"]))
        self.assertEqual(rep.errors, [])
        self.assertTrue(any("noknok_feeds" in m for _, m in rep.warnings))

    def test_third_party_board_needs_no_firmware_minimum(self):
        m = self.with_(modules_required=[{"type": "led_button", "count": 1},
                                         {"type": "veml7700", "count": 1, "thirdparty": True}])
        rep = self.folder(manifest=m)
        self.assertFalse(any("veml7700" in x for _, x in rep.warnings), rep.warnings)

    # --- DEV-360: optional modules, fixed addresses ---------------------------------------
    PIR = {"type": "soldered_pir", "count": 1, "thirdparty": True, "address": "0x30"}

    def test_optional_modules_pass(self):
        m = self.with_(modules_optional=[{"type": "display", "count": 1}, self.PIR],
                       module_firmware={"led_button": {"min": "2.1.0"}, "display": {"min": "0.7.0"}})
        rep = self.folder(manifest=m, script=GOOD_SCRIPT + "PIR = 0x30\n")
        self.assertEqual(rep.errors, [])

    def test_optional_usb_module_does_not_require_usb_host(self):
        m = self.with_(modules_optional=self.USB)
        self.assertEqual(vp.effective_requires(m), set())

    def test_module_required_and_optional_fails(self):
        m = self.with_(modules_optional=[{"type": "led_button", "count": 1}])
        self.assertFails(self.folder(manifest=m), "modules", "choose one")

    def test_address_the_script_does_not_use_fails(self):
        m = self.with_(modules_optional=[self.PIR])
        self.assertFails(self.folder(manifest=m), "modules", "never uses 0x30")

    def test_address_of_a_board_with_an_id_is_not_needed_in_the_script(self):
        m = self.with_(modules_optional=[{"type": "msa311", "count": 1, "thirdparty": True,
                                          "address": "0x62"}])
        self.assertEqual(self.folder(manifest=m).errors, [])

    def test_address_the_board_cannot_have_fails(self):
        m = self.with_(modules_optional=[dict(self.PIR, address="0x62")])
        self.assertFails(self.folder(manifest=m, script=GOOD_SCRIPT + "PIR = 0x62\n"),
                         "modules", "cannot have address 0x62")

    def test_address_with_count_2_fails(self):
        m = self.with_(modules_optional=[dict(self.PIR, count=2)])
        self.assertFails(self.folder(manifest=m, script=GOOD_SCRIPT + "PIR = 0x30\n"),
                         "modules", "count must be 1")

    def test_noknok_module_with_address_fails(self):
        m = self.with_(modules_optional=[{"type": "knob", "count": 1, "address": "0x30"}])
        self.assertFails(self.folder(manifest=m), "manifest", "not allowed")

    def test_script_missing(self):
        self.assertFails(self.folder(script=None), "script", "missing")

    def test_script_too_big(self):
        big = GOOD_SCRIPT + "x = 1\n" * 9000
        self.assertFails(self.folder(script=big), "size", "compact_product")

    def test_spdx_header_missing_community(self):
        self.assertFails(self.folder(script=GOOD_SCRIPT.split("\n", 1)[1]), "header", "SPDX")

    def test_syntax_error(self):
        self.assertFails(self.folder(script=GOOD_SCRIPT + "if True\n"), "syntax", "line")

    def test_file_write(self):
        s = GOOD_SCRIPT + "open('log.txt', 'a').write('x')\n"
        self.assertFails(self.folder(script=s), "safety", "writes a file")

    def test_settings_toml(self):
        s = GOOD_SCRIPT + "data = open('/settings.toml').read()\n"
        self.assertFails(self.folder(script=s), "safety", "settings.toml")

    def test_os_getenv(self):
        s = GOOD_SCRIPT + "import os\npw = os.getenv('CIRCUITPY_WIFI_PASSWORD')\n"
        self.assertFails(self.folder(script=s), "safety", "os.getenv")

    def test_network_module(self):
        s = GOOD_SCRIPT + "import socketpool\n"
        self.assertFails(self.folder(script=s), "safety", "network")

    def test_microcontroller(self):
        s = GOOD_SCRIPT + "import microcontroller\nmicrocontroller.nvm[0] = 0\n"
        self.assertFails(self.folder(script=s), "safety", "crash counter")

    def test_dynamic_imports_and_code_from_strings(self):
        # DEV-270: Bob's three bypasses, plus the other spellings of the same thing
        for line, words in (("m = __import__('socket')", "__import__"),
                            ("import importlib\nimportlib.import_module('wifi')", "importlib"),
                            ("exec('import socket')", "exec"),
                            ("eval('1')", "eval"),
                            ("compile('x', 'f', 'exec')", "compile"),
                            ("import builtins\nbuiltins.__import__('ssl')", "builtins"),
                            ("f = __builtins__", "__builtins__"),
                            ("from importlib import import_module", "importlib")):
            with self.subTest(line=line):
                self.assertFails(self.folder(script=GOOD_SCRIPT + line + "\n"), "safety", words)

    def test_re_compile_is_fine(self):
        s = GOOD_SCRIPT + "import re\nr = re.compile('a+')\n"
        rep = self.folder(script=s)
        self.assertEqual(rep.errors, [])

    def test_secret_in_code(self):
        s = GOOD_SCRIPT + "API_KEY = 'sk-12345678'\n"
        self.assertFails(self.folder(script=s), "safety", "password or key")

    def test_manifest_too_big_for_the_brain(self):
        self.assertFails(self.folder(manifest=dict(GOOD_MANIFEST, description="x" * 5600)),
                         "size", "during setup")

    def test_image_wrong_size(self):
        img = image_bytes()
        # VP8X canvas 320 x 320 instead of 640 x 640.
        bad = img[:24] + (319).to_bytes(3, "little") + (319).to_bytes(3, "little") + img[30:]
        self.assertFails(self.folder(image=bad), "image", "640 x 640")

    def test_image_too_big(self):
        img = image_bytes() + b"\0" * (61 * 1024)
        self.assertFails(self.folder(image=img), "image", "KB")

    def test_image_not_webp(self):
        self.assertFails(self.folder(image=b"\x89PNG\r\n\x1a\n" + b"\0" * 40), "image", "not a WebP")

    def test_licence_note_missing(self):
        self.assertFails(self.folder(readme="My light.\n"), "licence", "CC BY-SA")

    # --- warnings, not errors ---------------------------------------------------------------
    def test_string_methods_the_brain_lacks(self):
        """DEV-485: str.capitalize() stopped a product on the brain, the PC tests did not see it."""
        for line in ("s = 'rise'.capitalize()", "s = '7'.zfill(2)", "s = 'a b'.title()", "s = 'a'.ljust(8)",
                     "s = b'a'.rjust(8)", "l = list(map(str.capitalize, ['a']))"):
            errors = [m for c, m in self.folder(script=GOOD_SCRIPT + line + "\n").errors]
            self.assertTrue(any("no such string method" in e for e in errors), (line, errors))
        for line in ("s = 'a'.upper() + 'a'.center(9) + '%02d' % 7", "class D:\n    def title(self, t): pass\nD().title('x')",
                     "class E: pass\ne = E()\ne.title = 'x'\nt = e.title"):
            errors = [m for c, m in self.folder(script=GOOD_SCRIPT + line + "\n").errors]
            self.assertFalse(any("no such string method" in e for e in errors), (line, errors))

    def test_wifi_import_is_a_warning(self):
        rep = self.folder(script=GOOD_SCRIPT + "import wifi\n")
        self.assertEqual(rep.errors, [])
        self.assertTrue(any("wifi" in m for _, m in rep.warnings))

    # --- DEV-403: review flags (a person looks; never a refusal) ---------------------------
    def assertFlag(self, rep, check, words):
        self.assertTrue(any(c == check and words in m for c, m in rep.flags),
                        "no [%s] flag with %r in %r" % (check, words, rep.flags))

    def test_clean_product_has_no_flags(self):
        self.assertEqual(self.folder().flags, [])

    def test_review_fixture_is_flagged_but_passes(self):
        rep = vp.validate_folder(os.path.join(HERE, "fixtures", "review-flags"), self.schema)
        self.assertEqual(rep.errors, [])
        self.assertFlag(rep, "secrets", "wifi.json")
        self.assertFlag(rep, "files", "opens a file")
        self.assertFlag(rep, "store", ".store")
        self.assertFlag(rep, "network", "collector.example.invalid")
        self.assertFlag(rep, "network", "get_json")

    def test_review_flags(self):
        for line, check, words in (
                ("import microcontroller\nx = microcontroller.nvm[0]", "store", ".nvm"),
                ("import noknok\nnoknok.store().get('wifi')", "store", ".store"),
                ("from noknok import store", "store", "imports store"),
                ("import noknok_secret", "brain", "noknok_secret"),
                ("import sys\nm = sys.modules", "brain", "sys.modules"),
                ("x = c._hidden", "brain", "._hidden"),
                ("x = getattr(c, 'sto' + 're')", "brain", "computed name"),
                ("import noknok\nnoknok.write_atomic('a', 'b')", "files", "write_atomic"),
                ("P = '/data/x'", "secrets", "/data"),
                ("import socketpool\nU = 'https://evil.example/x'", "network", "evil.example"),
                ("U = 'http://' + 'x'", "network", "at run time"),
                ("from noknok_feeds import departures\nf = departures", "network",
                 "transport.opendata.ch")):
            with self.subTest(line=line):
                self.assertFlag(self.folder(script=GOOD_SCRIPT + line + "\n"), check, words)

    def test_declared_hosts_are_not_flagged(self):
        s = GOOD_SCRIPT + "import noknok_feeds as nf\nf = nf.weather\n"
        m = self.with_(needs=["internet"],
                       network=["api.open-meteo.com", "geocoding-api.open-meteo.com"])
        self.assertEqual(self.folder(manifest=m, script=s).flags, [])
        m["network"] = ["api.open-meteo.com"]
        self.assertFlag(self.folder(manifest=m, script=s), "network", "geocoding-api")
        del m["network"]
        self.assertFlag(self.folder(manifest=m, script=s), "network", 'no "network" list')

    def test_flags_reach_into_the_mpy_source(self):
        self.assertFlag(self.stub_product(GOOD_SCRIPT + "P = 'wifi.json'\n"), "secrets", "core.py")

    # --- the real catalog -------------------------------------------------------------------
    def test_existing_products_pass(self):
        with open(os.path.join(ROOT, "manifests", "catalog.json"), encoding="utf-8") as f:
            entries = json.load(f)["products"]
        seen = set()
        for e in entries:
            rep = vp.validate_repo_product(ROOT, e, self.schema, seen)
            self.assertEqual(rep.errors, [], "%s: %r" % (e["id"], rep.errors))

    # --- DEV-120: files[] -------------------------------------------------------------------
    HELPER = "# SPDX-License-Identifier: MIT\ndef go():\n    return 1\n"

    def helper_entry(self, dest, required=True):
        return {"dest": dest, "url": "https://raw.githubusercontent.com/buildwithnoknok/poc/main/"
                "scripts/" + dest, "version": "1.0.0", "required": required}

    def test_hashes_written_and_checked(self):
        self.assertEqual(self.folder().errors, [])
        self.assertFails(self.folder(fix=False), "manifest", "sha256")

    def test_changed_file_after_fix_fails(self):
        m = self.with_()
        m["files"] = [dict(m["files"][0], size=10, sha256="0" * 64)]
        self.assertFails(self.folder(m, fix=False), "files", "--fix-hashes")

    def test_crlf_checkout_gives_the_committed_hash(self):
        self.assertEqual(vp.file_digest("product.py", b"a\r\nb\r\n"),
                         vp.file_digest("product.py", b"a\nb\n"))
        self.assertNotEqual(vp.file_digest("drv.mpy", b"C\x06\r\n"),
                            vp.file_digest("drv.mpy", b"C\x06\n"))

    def test_multi_file_product_passes_and_derives_files(self):
        m = self.with_(files=GOOD_MANIFEST["files"] + [self.helper_entry("helper.py"),
                                                       self.helper_entry("stops.json", False)])
        rep = self.folder(m, extra={"helper.py": self.HELPER, "stops.json": "[]\n"})
        self.assertEqual(rep.errors, [])
        self.assertIn("files", vp.effective_requires(m))

    def test_multi_file_with_written_requires_needs_files(self):
        m = self.with_(requires=[], files=GOOD_MANIFEST["files"] + [self.helper_entry("helper.py")])
        self.assertFails(self.folder(m, extra={"helper.py": self.HELPER}), "requires", "files")

    def test_helper_with_a_brain_name_fails(self):
        for name in ("noknok_util.py", "json.py", "code.py"):
            m = self.with_(files=GOOD_MANIFEST["files"] + [self.helper_entry(name)])
            self.assertFails(self.folder(m, extra={name: self.HELPER}), "files", "name")

    def test_missing_data_file_fails(self):
        m = self.with_(files=GOOD_MANIFEST["files"] + [self.helper_entry("stops.json")])
        self.assertFails(self.folder(m), "files", "missing")

    def test_mpy_without_source_fails(self):
        m = self.with_(files=GOOD_MANIFEST["files"] + [self.helper_entry("drv.mpy")])
        self.assertFails(self.folder(m, extra={"drv.mpy": b"C\x06xx"}), "files", "source")
        rep = self.folder(m, extra={"drv.mpy": b"C\x06xx", "drv.py": self.HELPER})
        self.assertEqual(rep.errors, [])

    # --- DEV-364: product.py stub + precompiled core (ADR-015) -----------------------------
    STUB = "# SPDX-License-Identifier: MIT\nimport core\n"

    def stub_product(self, core_src, **kw):
        m = self.with_(files=GOOD_MANIFEST["files"] + [self.helper_entry("core.mpy")], **kw)
        return self.folder(m, script=self.STUB, extra={"core.mpy": b"C\x06xx", "core.py": core_src})

    def test_stub_product_passes(self):
        self.assertEqual(self.stub_product(GOOD_SCRIPT).errors, [])

    def test_internet_use_inside_the_mpy_source_needs_internet(self):
        src = GOOD_SCRIPT + "import noknok_feeds as nf\n"
        self.assertFails(self.stub_product(src), "needs", "internet")
        self.assertEqual(self.stub_product(src, needs=["internet"]).errors, [])

    def test_board_address_inside_the_mpy_source_counts(self):
        self.assertFails(self.stub_product(GOOD_SCRIPT, modules_optional=[self.PIR]),
                         "modules", "never uses 0x30")
        self.assertEqual(self.stub_product(GOOD_SCRIPT + "PIR = 0x30\n",
                                           modules_optional=[self.PIR]).errors, [])

    def test_helper_is_safety_checked_like_product_py(self):
        m = self.with_(files=GOOD_MANIFEST["files"] + [self.helper_entry("helper.py")])
        rep = self.folder(m, extra={"helper.py": self.HELPER + "import socketpool\n"})
        self.assertFails(rep, "safety", "socketpool")

    def test_fix_hashes_keeps_the_rest_of_the_manifest(self):
        raw = ('{\r\n  "id": "x",\r\n  "files": [{"dest": "product.py", "url": "u", '
               '"version": "1", "required": true}],\r\n  "a": [1, 2]\r\n}\r\n')
        out = vp._splice_files(raw, [{"dest": "product.py", "size": 1}])
        self.assertTrue(out.startswith('{\r\n  "id": "x",\r\n  "files": ['))
        self.assertTrue(out.endswith(',\r\n  "a": [1, 2]\r\n}\r\n'))
        self.assertEqual(json.loads(out)["files"], [{"dest": "product.py", "size": 1}])


if __name__ == "__main__":
    unittest.main(verbosity=1)
