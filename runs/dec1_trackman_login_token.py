#!/usr/bin/env python3
"""Log into Trackman via Playwright and write a fresh TRACKMAN_REPORTS_TOKEN to .env.trackman.

Credentials come from env vars TRACKMAN_EMAIL / TRACKMAN_PASSWORD (never stored).
Only the token is written; nothing secret is printed.
"""
from __future__ import annotations

import json
import os
import re
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
ENV = ROOT / ".env.trackman"
EMAIL = os.environ["TRACKMAN_EMAIL"]
PW = os.environ["TRACKMAN_PASSWORD"]
HEADLESS = os.environ.get("HEADLESS", "1") == "1"


def main() -> None:
    token = None
    with sync_playwright() as p:
        try:
            b = p.chromium.launch(headless=HEADLESS, channel="chrome")
        except Exception:
            b = p.chromium.launch(headless=HEADLESS)
        ctx = b.new_context(viewport={"width": 1280, "height": 900})
        page = ctx.new_page()

        def on_req(req):
            nonlocal token
            a = req.headers.get("authorization", "")
            if a.lower().startswith("bearer ") and "reportservices" in req.url and not token:
                token = a.split(None, 1)[1]

        page.on("request", on_req)
        page.goto("https://reports.trackmanbaseball.com/", wait_until="domcontentloaded")
        page.wait_for_timeout(4000)
        print("url:", re.sub(r"\?.*", "", page.url))
        if "login" in page.url:
            page.fill('input[type="email"], input[name="email"], input[name="Email"], input[name="username"]', EMAIL)
            try:
                page.fill('input[type="password"]', PW, timeout=3000)
            except Exception:
                page.keyboard.press("Enter")
                page.wait_for_timeout(2000)
                page.fill('input[type="password"]', PW)
            page.keyboard.press("Enter")
            page.wait_for_timeout(8000)
        print("after url:", re.sub(r"\?.*", "", page.url))
        # try account/me for token
        if not token:
            try:
                for _ in range(10):
                    page.wait_for_timeout(1500)
                    if token:
                        break
            except Exception:
                pass
        if not token:
            # look at storage
            blob = page.evaluate(
                "() => JSON.stringify({l:Object.assign({},localStorage),s:Object.assign({},sessionStorage)})"
            )
            m = re.search(r"eyJ[A-Za-z0-9_\-]+\.[A-Za-z0-9_\-]+\.[A-Za-z0-9_\-]+", blob)
            if m:
                token = m.group(0)
        page.screenshot(path=str(ROOT / "runs" / "dec1_trackman_login_state.png"))
        b.close()
    if not token:
        print("NO TOKEN")
        sys.exit(2)
    ENV.write_text(f"TRACKMAN_REPORTS_TOKEN={token}\n")
    print("token written, len", len(token))


if __name__ == "__main__":
    main()
