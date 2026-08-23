#!/usr/bin/env python3
"""
Local server that emulates GitHub Pages closely enough to verify against.

    python3 tests/serve_like_pages.py [port]

Plain `python3 -m http.server` is not a fair local stand-in: it 404s on
extensionless URLs and serves its own error page, so /about and the custom
404 both behave differently from production. This adds the two GitHub Pages
behaviours the audit actually depends on:

  - extensionless resolution: /about -> about.html, served 200 with no redirect
  - a real 404 status served from /404.html

It deliberately does NOT negotiate on Accept or set Vary, because GitHub
Pages does not either — keeping the local run honest about that gap.
Content types for .md and .webmanifest are set explicitly since the stdlib
guesses text/plain and octet-stream for them.
"""

from __future__ import annotations

import http.server
import socketserver
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

EXTRA_TYPES = {
    ".md": "text/markdown; charset=utf-8",
    ".webmanifest": "application/manifest+json",
    ".svg": "image/svg+xml",
}


class PagesHandler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(ROOT), **kwargs)

    def guess_type(self, path):
        suffix = Path(str(path)).suffix.lower()
        if suffix in EXTRA_TYPES:
            return EXTRA_TYPES[suffix]
        return super().guess_type(path)

    def translate_path(self, path):
        resolved = super().translate_path(path)
        candidate = Path(resolved)
        # GitHub Pages: /about -> about.html, with no redirect.
        if not candidate.exists() and not candidate.suffix:
            with_html = candidate.with_suffix(".html")
            if with_html.is_file():
                return str(with_html)
        return resolved

    def send_error(self, code, message=None, explain=None):
        """Serve the repo's own 404.html with a real 404 status."""
        if code == 404:
            page = ROOT / "404.html"
            if page.is_file():
                body = page.read_bytes()
                self.send_response(404)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                if self.command != "HEAD":
                    self.wfile.write(body)
                return
        super().send_error(code, message, explain)

    def log_message(self, *args):
        pass  # quiet


def main() -> None:
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8000

    # ThreadingTCPServer, not TCPServer: a browser holds keep-alive
    # connections open, and a single-threaded server then blocks every
    # other request — including a `curl` in another terminal — until it
    # times out. Found the hard way.
    class Server(socketserver.ThreadingTCPServer):
        allow_reuse_address = True
        daemon_threads = True

    with Server(("127.0.0.1", port), PagesHandler) as httpd:
        print(f"Serving {ROOT} like GitHub Pages at http://127.0.0.1:{port}")
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            print("\nstopped")


if __name__ == "__main__":
    main()
