"""Exercise the sealed private reader in Chromium without hosting or uploading its packet."""

import argparse
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
import gzip
import hashlib
import json
from pathlib import Path
import shutil

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]


def check(yes, message):
    if not yes:
        raise AssertionError(message)


@contextmanager
def loopback_reader():
    """Serve only the two published assets, never any file in the owner packet directory."""
    assets = {
        "/private-matchups.html": "text/html; charset=utf-8",
        "/private-matchups.js": "text/javascript; charset=utf-8",
    }

    class Files(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path not in assets:
                self.send_error(404)
                return
            data = (ROOT / "site" / self.path[1:]).read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", assets[self.path])
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *args):
            pass

    http = ThreadingHTTPServer(("127.0.0.1", 0), Files)
    thread = Thread(target=http.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{http.server_port}/private-matchups.html"
    finally:
        http.shutdown()
        http.server_close()
        thread.join()


def run(page_url, files):
    evidence = []
    with sync_playwright() as p:
        browser = p.chromium.launch(
            executable_path=shutil.which("chromium"),
            headless=True,
            args=["--disable-dev-shm-usage", "--no-sandbox"],
        )
        for path in files:
            baseline = json.loads(gzip.decompress(path.read_bytes()))
            c = baseline["cases"][0]
            ctx = browser.new_context(viewport={"width": 390, "height": 844})
            page = ctx.new_page()
            attempted = []
            page.on("request", lambda r: attempted.append(r.url))
            page.goto(page_url, wait_until="load")
            check(
                page.locator("#slate").is_hidden(),
                "Private records appeared before explicit file selection",
            )
            pre = len(attempted)
            # The page has finished loading its two public assets; subsequent operations must work offline.
            ctx.set_offline(True)
            page.locator("#packet").set_input_files(str(path))
            page.locator("#status").filter(has_text="verified locally").wait_for(
                timeout=12000
            )
            check(
                "486" in page.locator("#matches").inner_text(),
                "Source packet row count failed",
            )
            check(
                len(page.locator("#candidates tr").all()) == 10,
                "Pagination capacity changed",
            )
            before = page.locator("#candidates button").first.inner_text()
            page.locator("#next").click()
            check(
                "11–20" in page.locator("#matches").inner_text(),
                "Next set of unique rows unavailable",
            )
            page.locator("#prev").click()
            check(
                page.locator("#candidates button").first.inner_text() == before,
                "Previous page differs",
            )
            page.locator("#search").fill(c["gsis"])
            page.locator("#offense").select_option(c["team"])
            page.locator("#opponent").select_option(c["opponent"])
            page.locator("#role").select_option(c["role"])
            page.locator("#category").select_option(c["category"])
            page.locator("#book").select_option(c["book"])
            page.locator("#period").select_option(c["period"])
            page.locator("#line").fill(str(c["line"]))
            selected = page.locator("#details")
            for w in ("4", "8", "12", "all"):
                page.locator("#window").select_option(w)
                s = c["windows"][w]
                check(
                    c["gsis"] in selected.inner_text()
                    and c["game"] in selected.inner_text(),
                    "Original source/event unbound",
                )
                for i, key in enumerate(("player", "defense")):
                    cells = (
                        selected.locator("table")
                        .first.locator("tbody tr")
                        .nth(i)
                        .locator("td")
                        .all_text_contents()
                    )
                    check(
                        cells[1] == str(s[key]["known"])
                        and cells[2]
                        == str(
                            len(set(s["player_games"]))
                            if key == "player"
                            else s["defense_games"]
                        ),
                        "Historical count or distinct NFL game count changed",
                    )
                    for column, field in [(5, "mean"), (6, "median")]:
                        value = s[key][field]
                        check(
                            cells[column] == "Unavailable"
                            if value is None
                            else abs(float(cells[column]) - value) <= 0.000500001,
                            "Descriptive mean or median differs from the source",
                        )
                    if s[key]["known"]:
                        check(
                            cells[3].startswith(f"{s[key]['over']} / {s[key]['known']}")
                            and cells[4].startswith(
                                f"{s[key]['under']} / {s[key]['known']}"
                            ),
                            "Original threshold count or share changed",
                        )
                direction = c["decisions"]["mixed-" + w]
                actual = (
                    selected.locator("table")
                    .nth(1)
                    .locator("tbody tr")
                    .nth(2)
                    .locator("td")
                    .nth(1)
                    .inner_text()
                )
                check(
                    actual
                    == (
                        direction["side"].title()
                        if direction and direction["side"]
                        else "Abstain · tie"
                        if direction
                        else "Abstain · unavailable"
                    ),
                    "Issued direction changed",
                )
            text = selected.inner_text()
            check(
                "Unavailable in the issued packet" in text
                and "source_multiplier" not in text
                and "payout" not in text,
                "Unexpected odds or ranking",
            )
            check(
                page.evaluate("document.documentElement.scrollWidth <= innerWidth"),
                "Mobile page overflows",
            )
            page.set_viewport_size({"width": 1280, "height": 820})
            check(
                page.evaluate("document.documentElement.scrollWidth <= innerWidth"),
                "Desktop page overflows",
            )
            page.locator("#search").fill("no-such-stable-id")
            check(
                page.locator("#detail").is_hidden()
                and "No offers match" in page.locator("#matches").inner_text(),
                "Stale results after empty filter",
            )
            # Chromium must reject even a script-initiated connection; verify the enforcing directive.
            block = page.evaluate("""async () => {
              const event=new Promise(resolve=>document.addEventListener('securitypolicyviolation', e=>resolve(e.effectiveDirective), {once:true}));
              const denied=await fetch('https://example.invalid/private-reader-block-check').then(()=>false,()=>true);
              return [denied,await event,window.localStorage.length,window.sessionStorage.length];
            }""")
            check(
                block == [True, "connect-src", 0, 0],
                "Unexpected permitted connection or persistent storage",
            )
            # Reject a tampered same-sized packet and discard any earlier issue on replacement.
            payload = bytearray(path.read_bytes())
            payload[-1] ^= 1
            page.locator("#packet").set_input_files(
                {
                    "name": "tampered.json.gz",
                    "mimeType": "application/gzip",
                    "buffer": bytes(payload),
                }
            )
            page.locator("#status").filter(has_text="SHA-256 differs").wait_for(
                timeout=12000
            )
            check(
                page.locator("#slate").is_hidden()
                and page.locator("#candidates").text_content() == "",
                "Tampered input or old state retained",
            )
            page.locator("#packet").set_input_files(str(path))
            page.wait_for_selector("#slate")
            page.locator("#clear").click()
            check(
                page.locator("#slate").is_hidden()
                and selected.text_content() == ""
                and page.locator("#packet").input_value() == "",
                "Clear retained evidence",
            )
            sources = [
                r
                for r in attempted[pre:]
                if not r.endswith("/private-reader-block-check")
            ]
            check(
                not sources,
                "Reader requested another network or local resource after loading",
            )
            evidence.append(
                dict(
                    compressed_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                    cases=len(baseline["cases"]),
                    windows_checked=4,
                    desktop_mobile=True,
                    browser_offline_after_page_load=True,
                    connection_denied=block[1],
                    subsequent_reader_requests=len(sources),
                    local_storage_keys=block[2],
                    session_storage_keys=block[3],
                    tamper_rejected=True,
                    clear_discarded_state=True,
                )
            )
            ctx.close()
        browser.close()
    return dict(
        browser="Chromium",
        launch_response="local file" if page_url.startswith("file:") else "HTTP",
        verified_packets=evidence,
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--url")
    p.add_argument("--packet", type=Path, action="append", required=True)
    p.add_argument("--output", type=Path)
    a = p.parse_args()
    if a.url:
        r = run(a.url, a.packet)
    else:
        with loopback_reader() as url:
            r = run(url, a.packet)
    raw = json.dumps(r, sort_keys=True, indent=2) + "\n"
    if a.output:
        a.output.write_text(raw)
    print(raw)
