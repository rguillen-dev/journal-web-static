#!/usr/bin/env python3
"""Submit demo.html in a real browser and require that gracias.html shows.

Two servers on this machine stand in for the site and for the form endpoint, which
answers like the real one: 303 back to the site. Every request to any other host is
blocked, so nothing reaches a real server. The page's Content-Security-Policy stays
as written, with only the endpoint's origin swapped for the stand-in.

Usage: check_demo_form.py [site folder]   (default: this repository)
"""

import functools
import http.server
import pathlib
import shutil
import sys
import tempfile
import threading

from playwright.sync_api import sync_playwright

ENDPOINT = "https://agenda.nizzledev.com"
posts = []


class Site(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


def endpoint_handler(site_origin):
    class Endpoint(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            self.rfile.read(int(self.headers.get("Content-Length", 0)))
            posts.append(self.path)
            self.send_response(303)
            self.send_header("Location", site_origin + "/gracias.html")
            self.end_headers()

        def log_message(self, *args):
            pass

    return Endpoint


def serve(handler, host):
    server = http.server.ThreadingHTTPServer((host, 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return f"http://{host}:{server.server_address[1]}"


def main():
    source = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else pathlib.Path(__file__).parent.parent)
    with tempfile.TemporaryDirectory() as tmp:
        site = pathlib.Path(tmp)
        for name in ("demo.html", "gracias.html", "styles.css"):
            shutil.copy(source / name, site / name)

        # Two different host names, so the two servers are two different origins.
        site_origin = serve(functools.partial(Site, directory=tmp), "127.0.0.1")
        endpoint_origin = serve(endpoint_handler(site_origin), "localhost")

        page_file = site / "demo.html"
        html = page_file.read_text(encoding="utf-8")
        if html.count(ENDPOINT) < 2:
            sys.exit(f"FAIL: expected {ENDPOINT} in both the CSP and the form action of demo.html")
        page_file.write_text(html.replace(ENDPOINT, endpoint_origin), encoding="utf-8")

        problems = []
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch()
            page = browser.new_page()
            page.route(
                "**/*",
                lambda route: route.continue_()
                if route.request.url.startswith((site_origin, endpoint_origin))
                else route.abort(),
            )
            page.on("console", lambda m: m.type == "error" and problems.append(m.text.strip()))
            page.goto(site_origin + "/demo.html")

            for field in page.locator("form [required]").all():
                kind = field.get_attribute("type")
                field.fill({"email": "test@example.com", "number": "1"}.get(kind, "test"))
            page.locator("form [type=submit]").click()

            try:
                page.wait_for_url(site_origin + "/gracias.html", timeout=10_000)
                reached = True
            except Exception:
                reached = False
            browser.close()

    if reached and posts:
        print("PASS: the form was sent and the thank-you page showed")
        return
    print(f"FAIL: thank-you page not reached (form received by the endpoint: {bool(posts)})")
    for line in problems:
        print("  browser:", line)
    sys.exit(1)


if __name__ == "__main__":
    main()
