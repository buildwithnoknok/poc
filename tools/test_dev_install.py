#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright 2026 noknok (Christopher Houben)
"""Self-test of dev_install.py error messages (DEV-271). Offline, standard library only.

  python -I tools/test_dev_install.py

A brain that cannot be reached, or something that is not a brain, must give ONE plain line
and exit 1, never a Python traceback. The validator is skipped (--skip-check): this test is
about the network side only.
"""

import contextlib
import hashlib
import hmac
import http.server
import io
import json
import os
import socket
import sys
import tempfile
import threading
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import dev_install  # noqa: E402

MANIFEST = "https://raw.githubusercontent.com/buildwithnoknok/poc/main/manifests/button-light.json"
LOCAL = os.path.join(HERE, "..", "manifests", "button-light.json")
_load = dev_install.load_manifest
dev_install.load_manifest = lambda src: _load(LOCAL if src == MANIFEST else src)   # offline


def free_port():
    """A local port with nothing listening on it."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class NotABrain(http.server.BaseHTTPRequestHandler):
    """Answers like a home router: HTML for /rpc, or 404 when the path says so."""
    def do_POST(self):
        self.rfile.read(int(self.headers["Content-Length"]))     # unread: Windows may reset the connection
        code = 404 if self.server.code == 404 else 200
        self.send_response(code)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        self.wfile.write(b"<html>router</html>")

    def log_message(self, *a):
        pass


class Tool(unittest.TestCase):
    def run_tool(self, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = dev_install.main(list(args) + ["--skip-check"])
        text = out.getvalue()
        self.assertNotIn("Traceback", text)
        return code, text


class DevInstallErrors(Tool):
    def server(self, code):
        srv = http.server.HTTPServer(("127.0.0.1", 0), NotABrain)
        srv.code = code
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        return "127.0.0.1:%d" % srv.server_address[1]

    def test_nothing_listening(self):
        code, text = self.run_tool("--manifest", MANIFEST, "--brain", "127.0.0.1:%d" % free_port())
        self.assertEqual(code, 1)
        self.assertIn("Cannot reach a brain at 127.0.0.1", text)
        self.assertEqual(len(text.strip().splitlines()), 1)

    def test_unknown_name(self):
        code, text = self.run_tool("--manifest", MANIFEST, "--brain", "no-such-brain.invalid")
        self.assertEqual(code, 1)
        self.assertIn("Cannot reach a brain at no-such-brain.invalid", text)

    def test_not_a_brain_html(self):
        code, text = self.run_tool("--manifest", MANIFEST, "--brain", self.server(200))
        self.assertEqual(code, 1)
        self.assertIn("not like a noknok brain", text)

    def test_not_a_brain_404(self):
        code, text = self.run_tool("--manifest", MANIFEST, "--brain", self.server(404))
        self.assertEqual(code, 1)
        self.assertIn("HTTP 404", text)

    def test_manifest_missing(self):
        code, text = self.run_tool("--manifest", "https://no-such-host.invalid/m.json", "--brain", "x")
        self.assertEqual(code, 2)
        self.assertIn("Cannot read the manifest", text)

    def test_local_file_refused(self):                  # DEV-365
        code, text = self.run_tool("--manifest", LOCAL, "--brain", "x")
        self.assertEqual(code, 2)
        self.assertIn("raw https URL", text)


class FakeBrain(http.server.BaseHTTPRequestHandler):
    """The pairing rules of a real brain (DEV-482): one key, counter, boot id, paired = signed only."""
    def do_POST(self):
        s, m = self.server, json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        op, a = m["op"], m.get("auth")
        if op == "hello":
            r = {"device": "dev1", "name": "noknok-test", "ap": s.ap, "versions": {}, "product": {"id": "old"}}
            if s.pairing:
                r["auth"] = {"v": 1, "boot": "b1" if s.stale else s.boot, "paired": bool(s.key)}
        elif op == "pair":
            s.phone, s.key = m["args"]["phone"], os.urandom(32)
            r = {"ok": True, "phone": s.phone, "key": s.key.hex()} if s.ap else {"error": "pair_setup_only"}
        elif s.key and not a:
            r = {"error": "unauthorized", "reason": "not_signed"}
        elif s.key:
            text = "\n".join(("nk-rpc-v1", a["b"], str(a["c"]), op, m["argj"])).encode()
            if a["b"] != s.boot:
                r = {"error": "unauthorized", "reason": "boot", "boot": s.boot}
            elif a["c"] <= s.last:
                r = {"error": "unauthorized", "reason": "counter", "last": s.last}
            elif a["m"] != hmac.new(s.key, text, hashlib.sha256).hexdigest():
                r = {"error": "unauthorized", "reason": "bad_signature"}
            else:
                s.last, s.got, r = a["c"], json.loads(m["argj"]), {"accepted": True}
        else:
            s.got, r = m["args"], {"accepted": True}
        out = json.dumps(r).encode()
        self.send_response(200)
        self.end_headers()
        self.wfile.write(out)

    def log_message(self, *a):
        pass


class Pairing(Tool):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        os.environ["NOKNOK_PAIR_DIR"] = d.name
        self.addCleanup(os.environ.pop, "NOKNOK_PAIR_DIR")
        s = self.srv = http.server.HTTPServer(("127.0.0.1", 0), FakeBrain)
        s.ap, s.pairing, s.key, s.boot, s.last, s.got, s.stale = True, True, None, "b1", 0, None, False
        threading.Thread(target=s.serve_forever, daemon=True).start()
        self.addCleanup(s.server_close)
        self.addCleanup(s.shutdown)
        self.host = "127.0.0.1:%d" % s.server_address[1]

    def install(self):
        return self.run_tool("--manifest", MANIFEST, "--brain", self.host)

    def test_pair_then_install(self):
        code, text = self.run_tool("--pair", "--brain", self.host)
        self.assertEqual(code, 0, text)
        self.assertNotIn(self.srv.key.hex(), text)          # the key is never shown
        self.srv.ap, self.srv.last = False, 7               # set up; this computer spoke to it before
        code, text = self.install()
        self.assertEqual(code, 0, text)
        self.assertEqual(self.srv.got["manifest_url"], MANIFEST)
        self.srv.boot, self.srv.last, self.srv.stale = "b2", 0, True     # restarts between hello and provision
        self.assertEqual(self.install()[0], 0)

    def test_not_paired_here(self):
        self.srv.ap, self.srv.key = False, b"x" * 32
        code, text = self.install()
        self.assertEqual(code, 1)
        self.assertIn("not paired with the brain", text)
        self.assertIsNone(self.srv.got)

    def test_key_of_a_reset_brain(self):
        self.run_tool("--pair", "--brain", self.host)
        self.srv.ap, self.srv.key = False, b"x" * 32
        code, text = self.install()
        self.assertEqual(code, 1)
        self.assertIn("--pair", text)

    def test_pair_needs_setup_mode(self):
        self.srv.ap = False
        code, text = self.run_tool("--pair", "--brain", self.host)
        self.assertEqual(code, 1)
        self.assertIn("not in setup mode", text)

    def test_unpaired_and_old_brain_as_before(self):
        self.srv.ap = False
        self.assertEqual(self.install()[0], 0)
        self.srv.pairing = False
        self.assertEqual(self.install()[0], 0)
        self.assertEqual(self.run_tool("--pair", "--brain", self.host)[0], 1)


if __name__ == "__main__":
    unittest.main(verbosity=1)
