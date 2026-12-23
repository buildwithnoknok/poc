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
import http.server
import io
import os
import socket
import sys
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
        code = 404 if self.server.code == 404 else 200
        self.send_response(code)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        self.wfile.write(b"<html>router</html>")

    def log_message(self, *a):
        pass


class DevInstallErrors(unittest.TestCase):
    def run_tool(self, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = dev_install.main(list(args) + ["--skip-check"])
        text = out.getvalue()
        self.assertNotIn("Traceback", text)
        return code, text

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


if __name__ == "__main__":
    unittest.main(verbosity=1)
