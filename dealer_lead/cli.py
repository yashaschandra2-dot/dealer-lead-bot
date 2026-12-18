"""Command-line entry point.

    python -m dealer_lead https://www.somedealer.com [more urls...]
    python -m dealer_lead --file urls.txt
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse

from playwright.sync_api import sync_playwright

from . import forms, navigator
from .forms import Contact


@dataclass
class RunResult:
    url: str
    status: str = "FAILED"               # CONFIRMED | UNCONFIRMED | FAILED | FILLED_NOT_SUBMITTED
    stage: str = "start"
    inventory_url: str = ""
    vehicle_url: str = ""
    evidence: str = ""
    filled: list = field(default_factory=list)
    errors: list = field(default_factory=list)
    post_requests: list = field(default_factory=list)
    seconds: float = 0.0
    log: list = field(default_factory=list)


def _goto(page, url: str, timeout_ms: int = 45000) -> None:
    page.goto(url, wait_until="domcontentloaded", timeout=timeout_ms)
    try:
        page.wait_for_load_state("networkidle", timeout=6000)
    except Exception:
        pass
    page.wait_for_timeout(800)
    forms.dismiss_overlays(page)


def _is_error_page(page) -> bool:
    try:
        t = (page.title() or "").lower()
    except Exception:
        t = ""
    return bool(re.search(r"404|not found|page cannot|error|access denied|forbidden", t))


def run_one(browser, url: str, contact: Contact, out_dir: Path, submit: bool, max_vdps: int,
            verbose: bool) -> RunResult:
    if not re.match(r"https?://", url):
        url = "https://" + url
    res = RunResult(url=url)
    t0 = time.time()
    host = urlparse(url).hostname or "site"
    shot_dir = out_dir / re.sub(r"[^a-zA-Z0-9.-]", "_", host)
    shot_dir.mkdir(parents=True, exist_ok=True)

    def log(msg: str) -> None:
        line = f"[{time.time() - t0:5.1f}s] {msg}"
        res.log.append(line)
        if verbose:
            print(f"  {host}: {line}", flush=True)

    def shot(page, name: str) -> None:
        try:
            page.screenshot(path=str(shot_dir / f"{name}.png"), full_page=False)
        except Exception:
            pass

    ctx = browser.new_context(viewport={"width": 1366, "height": 900}, locale="en-US",
                              timezone_id="America/Chicago")
    ctx.set_default_timeout(15000)
    page = ctx.new_page()
    # popups from target=_blank links: follow them in the same flow
    try:
        # 1. homepage
        res.stage = "homepage"
        log(f"opening {url}")
        _goto(page, url)
        shot(page, "01_home")
        home = page.url
        title = (page.title() or "").lower()
        if re.search(r"just a moment|attention required|access denied|request blocked|are you a robot", title):
            res.evidence = f"blocked by bot protection on homepage ('{title[:60]}'); retry with --headed --channel chrome"
            return res

        # 2. new inventory
        res.stage = "inventory"
        vdps: list[str] = []
        for inv in navigator.inventory_candidates(page, home)[:8]:
            log(f"trying inventory page {inv}")
            try:
                _goto(page, inv)
            except Exception as e:
                log(f"  failed to load: {str(e).splitlines()[0][:100]}")
                continue
            if _is_error_page(page):
                log("  looks like an error page")
                continue
            inv_page = page.url
            shot(page, "02_inventory")
            vdps = navigator.get_vehicles(page, inv_page, log)
            if vdps:
                res.inventory_url = inv_page
                log(f"  found {len(vdps)} vehicle links")
                break
            log("  no vehicle links found")
        if not vdps:
            res.evidence = "could not find a new-inventory page with vehicle listings"
            return res

        # 3 + 4. vehicle details page and inquiry
        for vdp in vdps[:max_vdps]:
            res.stage = "vehicle"
            log(f"opening vehicle {vdp}")
            try:
                _goto(page, vdp)
            except Exception as e:
                log(f"  failed to load: {str(e).splitlines()[0][:100]}")
                continue
            res.vehicle_url = page.url
            shot(page, "03_vehicle")
            res.stage = "form"
            form = forms.locate_form(page, log)
            if not form:
                log("  no inquiry form found on this vehicle page")
                continue
            res.stage = "fill"
            res.filled = forms.fill_form(form, contact, log)
            log(f"filled: {[(k, n) for k, n, _ in res.filled]}")
            kinds = {k for k, _, _ in res.filled}
            if "email" not in kinds:
                log("  email field could not be filled; trying next vehicle")
                continue
            try:
                form.frame.locator(f'[data-dlb-form="{form.id}"]').first.scroll_into_view_if_needed(timeout=3000)
            except Exception:
                pass
            shot(page, "04_filled")
            if not submit:
                res.status = "FILLED_NOT_SUBMITTED"
                res.stage = "done"
                res.evidence = "dry run: form filled, not submitted"
                return res
            if forms.captcha_blocking(page):
                res.evidence = "visible CAPTCHA on form (not solved by design)"
                res.stage = "submit"
                return res
            res.stage = "submit"
            sr = forms.submit_and_confirm(page, form, log)
            page.wait_for_timeout(500)
            shot(page, "05_after_submit")
            res.status, res.evidence = sr.status, sr.evidence
            res.errors, res.post_requests = sr.errors, sr.post_requests
            res.stage = "done"
            log(f"result: {sr.status} - {sr.evidence}")
            # Only move to another vehicle if the submit clearly failed
            # (never double-submit after a possible success).
            if sr.status == "FAILED" and not sr.post_requests and "CAPTCHA" not in sr.evidence:
                log("  submit failed before any request was sent; trying next vehicle")
                continue
            return res
        if not res.evidence:
            res.evidence = "no usable inquiry form found on the vehicle pages tried"
        return res
    except Exception as e:
        res.evidence = f"error at stage {res.stage}: {str(e).splitlines()[0][:200]}"
        log(res.evidence)
        shot(page, "99_error")
        return res
    finally:
        res.seconds = round(time.time() - t0, 1)
        try:
            ctx.close()
        except Exception:
            pass


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="dealer_lead", description="Submit a test inquiry on a dealership's new-vehicle page.")
    ap.add_argument("urls", nargs="*", help="dealership homepage URL(s)")
    ap.add_argument("--file", help="text file with one homepage URL per line")
    ap.add_argument("--first", default="Test")
    ap.add_argument("--last", default="Lead")
    ap.add_argument("--email", default="testlead@example.com")
    ap.add_argument("--phone", default="3125550142")
    ap.add_argument("--zip", default="60601")
    ap.add_argument("--message", default=Contact.message)
    ap.add_argument("--dry-run", action="store_true", help="find and fill the form but do not submit")
    ap.add_argument("--headed", action="store_true", help="show the browser window")
    ap.add_argument("--channel", default=None, help="browser channel, e.g. 'chrome' to use installed Chrome")
    ap.add_argument("--max-vehicles", type=int, default=3, help="vehicle pages to try per site (default 3)")
    ap.add_argument("--out", default="results", help="output folder for screenshots and JSON")
    ap.add_argument("-q", "--quiet", action="store_true")
    a = ap.parse_args(argv)

    urls = list(a.urls)
    if a.file:
        urls += [l.strip() for l in Path(a.file).read_text().splitlines() if l.strip() and not l.startswith("#")]
    if not urls:
        ap.error("give at least one URL or --file")

    contact = Contact(a.first, a.last, a.email, a.phone, a.zip, a.message)
    out_dir = Path(a.out) / datetime.now().strftime("%Y%m%d-%H%M%S")
    out_dir.mkdir(parents=True, exist_ok=True)

    results: list[RunResult] = []
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=not a.headed, channel=a.channel)
        for u in urls:
            print(f"\n=== {u}", flush=True)
            r = run_one(browser, u, contact, out_dir, submit=not a.dry_run,
                        max_vdps=a.max_vehicles, verbose=not a.quiet)
            results.append(r)
            print(f"--> {r.status}: {r.evidence}  ({r.seconds}s)", flush=True)
            (out_dir / "results.json").write_text(json.dumps([asdict(x) for x in results], indent=2))
        browser.close()

    print("\n" + "=" * 100)
    print(f"{'STATUS':<22}{'SITE':<40}EVIDENCE")
    for r in results:
        print(f"{r.status:<22}{(urlparse(r.url).hostname or r.url)[:38]:<40}{r.evidence[:90]}")
    ok = sum(r.status == "CONFIRMED" for r in results)
    print(f"\nConfirmed {ok}/{len(results)}. Details: {out_dir / 'results.json'}")
    return 0 if ok == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
