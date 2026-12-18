"""Find the new-inventory page and vehicle detail pages (VDPs) heuristically."""
from __future__ import annotations

import re
import time
from urllib.parse import urljoin, urlparse

from . import js

# ---------------------------------------------------------------- inventory

INV_HREF_STRONG = [
    r"/new-inventory", r"/new-vehicles", r"searchnew", r"/inventory/new\b", r"/search/new",
    r"/new-cars", r"/new-trucks", r"vehiclesearchresults.*new", r"[?&](type|condition|search|stocktype|listingtype)=new\b",
    r"/new/?$", r"/new-for-sale", r"/new/inventory", r"/inventory\?.*new", r"/new-[a-z]+-for-sale",
    r"/showroom-?inventory",
]
INV_HREF_NEG = [
    r"used", r"pre-?owned", r"certified", r"cpo", r"special", r"service", r"parts", r"financ",
    r"lease", r"trade", r"research", r"model-?info", r"compare", r"blog", r"about", r"contact",
    r"careers", r"review", r"coupon", r"incentive", r"rebate", r"accessor", r"collision",
    r"commercial", r"fleet", r"mailto:", r"tel:", r"javascript:", r"\.pdf$",
]
INV_TEXT_STRONG = [
    r"^new inventory$", r"^(all|view all|shop all|search all|browse all) new", r"^new vehicles?$",
    r"^(shop|search|view|browse) new", r"new (vehicle|car|truck)s? inventory", r"^new cars$",
    r"^new( vehicles)? for sale", r"^new$",
]
INV_TEXT_NEG = [r"used", r"pre-?owned", r"certified", r"special", r"lease", r"offer", r"incentive",
                r"service", r"parts", r"financ", r"research", r"compare", r"trade", r"commercial", r"electric", r"hybrid"]

# Common inventory paths across Dealer.com, DealerInspire, DealerOn, Dealer eProcess,
# Sincro/CDK, Team Velocity, Fox Dealer, Overfuel, etc. Used only as a fallback.
INV_GUESSES = [
    "/new-inventory/index.htm", "/new-vehicles/", "/searchnew.aspx", "/inventory/new",
    "/search/new/", "/new-inventory/", "/VehicleSearchResults?search=new", "/new-cars-for-sale",
    "/inventory/?type=new", "/new/", "/new-inventory", "/new-vehicles",
]


def _same_site(a: str, b: str) -> bool:
    ha, hb = urlparse(a).hostname or "", urlparse(b).hostname or ""
    strip = lambda h: h[4:] if h.startswith("www.") else h
    return strip(ha) == strip(hb) or strip(ha).endswith("." + strip(hb)) or strip(hb).endswith("." + strip(ha))


def score_inventory_link(link: dict, home: str) -> float:
    href = link["href"]
    if not href or not href.startswith("http"):
        return -99
    if not _same_site(href, home):
        return -99
    p = urlparse(href)
    path_q = (p.path + ("?" + p.query if p.query else "")).lower()
    text = (link["text"] or link["aria"] or link["title"] or "").lower().strip()
    text = re.sub(r"^[\d,]+\s+", "", text)  # "461 New Cars" -> "new cars"
    if href.split("#")[0].rstrip("/") == home.split("#")[0].rstrip("/"):
        return -99
    s = 0.0
    if any(re.search(r, path_q) for r in INV_HREF_STRONG):
        s += 6
    if any(re.search(r, path_q) for r in INV_HREF_NEG):
        s -= 6
    if any(re.search(r, text) for r in INV_TEXT_STRONG):
        s += 5
    elif "new" in text.split() and ("inventory" in text or "vehicle" in text or "car" in text):
        s += 3
    if any(re.search(r, text) for r in INV_TEXT_NEG):
        s -= 4
    # filtered inventory (a single make/model/body) is fine but less ideal
    if re.search(r"(make|model|body|trim|year)=", path_q) or re.search(r"/new-inventory/.+\.htm", path_q) and "index.htm" not in path_q:
        s -= 1.5
    if link["visible"]:
        s += 0.5
    return s


def inventory_candidates(page, home: str) -> list[str]:
    links = page.evaluate(js.COLLECT_LINKS, None)
    scored = {}
    for l in links:
        sc = score_inventory_link(l, home)
        if sc >= 4:
            u = l["href"].split("#")[0]
            scored[u] = max(scored.get(u, -99), sc)
    ranked = sorted(scored, key=lambda u: -scored[u])
    origin = f"{urlparse(page.url).scheme}://{urlparse(page.url).netloc}"
    for g in INV_GUESSES:
        u = urljoin(origin, g)
        if u not in scored:
            ranked.append(u)
    return ranked


# ---------------------------------------------------------------------- VDP

VIN_RE = re.compile(r"(?<![A-Za-z0-9])[A-HJ-NPR-Z0-9]{17}(?![A-Za-z0-9])", re.I)
YEAR_RE = r"(19[89]\d|20[0-3]\d)"
VDP_HREF_PATTERNS = [
    rf"/new/[^/]+/{YEAR_RE}-[^/]+\.htm",                 # Dealer.com
    rf"/inventory/new-{YEAR_RE}-",                        # DealerInspire
    rf"/new-[a-z0-9-]+/{YEAR_RE}-[a-z0-9-]+",             # DealerOn
    rf"/auto/new-{YEAR_RE}-",                             # Dealer eProcess
    rf"/vehicle-details/",                                 # Team Velocity / misc
    r"/vehicledetails", r"/vdp/", r"/detail/", r"/details/", r"/viewdetails",
    rf"/{YEAR_RE}-[a-z0-9-]+-[a-z0-9-]+-[a-z0-9]{{6,}}",  # generic year-make-model-stock
    rf"/new-{YEAR_RE}-[a-z0-9-]+",
]
VDP_NEG = [r"used", r"pre-?owned", r"certified", r"cpo", r"/compare", r"window-?sticker", r"carfax",
           r"build-and-price", r"research", r"credit", r"financ", r"trade", r"mailto:", r"tel:",
           r"javascript:", r"\.pdf", r"monroneylabels", r"specials"]


def score_vdp_link(link: dict, inv_url: str) -> float:
    href = link["href"]
    if not href or not href.startswith("http") or not _same_site(href, inv_url):
        return -99
    href = href.split("#")[0]
    low = href.lower()
    if low.split("#")[0].rstrip("/") == inv_url.lower().split("#")[0].rstrip("/"):
        return -99
    p = urlparse(href)
    path = p.path.lower()
    # never pick used / certified vehicles
    if re.search(r"(^|[/_+-])(used|pre-?owned|certified|cpo)([/_+-]|$)", path) or re.search(r"(type|condition)=(used|cpo)", p.query.lower()):
        return -99
    s = 0.0
    if VIN_RE.search(p.path) or VIN_RE.search(p.query):
        s += 6
    if any(re.search(r, path) for r in VDP_HREF_PATTERNS):
        s += 5
    if any(re.search(r, low.split("?")[0]) for r in VDP_NEG):
        s -= 8
    text = (link["text"] or "").lower()
    if re.search(YEAR_RE, text) and len(text.split()) >= 3:
        s += 2
    ctx = (link.get("ctx") or "").lower()
    if re.search(r"msrp|\$\s?\d|vin|stock", ctx):
        s += 1.5
    if re.search(r"used|pre-owned|certified", ctx) and "new" not in ctx:
        s -= 3
    # listing pages, filters, pagination
    if re.search(r"[?&](page|start|sort|make|model|year|body)=", p.query.lower()) and s < 6:
        s -= 4
    if link["visible"]:
        s += 0.5
    return s


def find_vdps(page, inv_url: str, timeout_s: float = 20) -> list[str]:
    """Poll (and scroll) until JS-rendered listings expose VDP links."""
    deadline = time.time() + timeout_s
    best: list[str] = []
    while time.time() < deadline:
        try:
            links = page.evaluate(js.COLLECT_LINKS, None)
        except Exception:
            links = []
        scored: dict[str, float] = {}
        for l in links:
            sc = score_vdp_link(l, inv_url)
            if sc >= 5:
                u = l["href"].split("#")[0]
                scored[u] = max(scored.get(u, -99), sc)
        best = sorted(scored, key=lambda u: -scored[u])
        if len(best) >= 2:
            return best
        try:
            page.mouse.wheel(0, 1500)
        except Exception:
            pass
        page.wait_for_timeout(1000)
    return best


def _click_and_wait_nav(page, locator, timeout_ms: int = 9000) -> bool:
    """Click an element; return True if the URL changed (SPA or full navigation)."""
    before = page.url
    try:
        locator.scroll_into_view_if_needed(timeout=3000)
        locator.click(timeout=5000)
    except Exception:
        try:
            locator.click(timeout=3000, force=True)
        except Exception:
            return False
    waited = 0
    while waited < timeout_ms:
        page.wait_for_timeout(500)
        waited += 500
        if page.url != before:
            try:
                page.wait_for_load_state("domcontentloaded", timeout=10000)
            except Exception:
                pass
            page.wait_for_timeout(1500)
            return True
    return False


def click_vehicle_card(page, log) -> str | None:
    """For SPA listings whose cards have no href: click a card, return the VDP URL."""
    try:
        cands = page.evaluate(js.FIND_CLICK_TARGETS, "vehicle")
    except Exception:
        return None
    start = page.url
    for c in cands[:3]:
        log(f"clicking vehicle card '{c['text'][:60]}'")
        if _click_and_wait_nav(page, page.locator(f'[data-dlb-click="{c["id"]}"]').first):
            return page.url
        if page.url != start:
            page.goto(start, wait_until="domcontentloaded")
    return None


def drill_into_model(page, log) -> bool:
    """Model-picker pages ("Available New Models"): open the first model's listings."""
    try:
        cands = page.evaluate(js.FIND_CLICK_TARGETS, "model")
    except Exception:
        return False
    for c in cands[:2]:
        log(f"model picker: clicking '{c['text'][:60]}'")
        loc = page.locator(f'[data-dlb-click="{c["id"]}"]').first
        if _click_and_wait_nav(page, loc):
            return True
    return False


def _vdp_links(page, inv_url: str) -> list[str]:
    try:
        links = page.evaluate(js.COLLECT_LINKS, None)
    except Exception:
        return []
    scored: dict[str, float] = {}
    for l in links:
        sc = score_vdp_link(l, inv_url)
        if sc >= 5:
            u = l["href"].split("#")[0]
            scored[u] = max(scored.get(u, -99), sc)
    return sorted(scored, key=lambda u: -scored[u])


def model_subinventory_links(page, inv_url: str) -> list[str]:
    """Inventory pages that are a grid of models link to per-model inventory pages
    (e.g. /inventory/new/toyota/camry). Return those, most specific first."""
    try:
        links = page.evaluate(js.COLLECT_LINKS, None)
    except Exception:
        return []
    base = urlparse(inv_url)
    base_path = base.path.rstrip("/").lower()
    out = []
    for l in links:
        h = l["href"].split("#")[0]
        if not h.startswith("http") or not _same_site(h, inv_url):
            continue
        u = urlparse(h)
        path = u.path.rstrip("/").lower()
        if re.search(r"used|pre-?owned|certified|cpo", path + "?" + u.query.lower()):
            continue
        if base_path and path.startswith(base_path + "/") and path != base_path:
            out.append(h)
        elif re.search(r"(model|series|md)=", u.query.lower()) and re.search(r"new", path + u.query.lower()):
            out.append(h)
    return list(dict.fromkeys(out))[:3]


def get_vehicles(page, inv_url: str, log, timeout_s: float = 15) -> list[str]:
    """Poll the inventory page for vehicles. Tries, in order each second:
    VDP <a href> links, clickable vehicle cards (SPA), and after a few seconds
    a model-picker tile to drill into (once)."""
    deadline = time.time() + timeout_s
    start = time.time()
    drilled = False
    while time.time() < deadline:
        vdps = _vdp_links(page, page.url if drilled else inv_url)
        if vdps:
            return vdps
        try:
            has_cards = bool(page.evaluate(js.FIND_CLICK_TARGETS, "vehicle"))
        except Exception:
            has_cards = False
        if has_cards and time.time() - start > 2:
            u = click_vehicle_card(page, log)
            if u:
                return [u]
        if not drilled and time.time() - start > 4:
            try:
                has_models = bool(page.evaluate(js.FIND_CLICK_TARGETS, "model"))
            except Exception:
                has_models = False
            if has_models and drill_into_model(page, log):
                drilled = True
                deadline = time.time() + timeout_s
                start = time.time()
                continue
            subs = model_subinventory_links(page, inv_url)
            if subs:
                log(f"model grid: opening {subs[0]}")
                try:
                    page.goto(subs[0], wait_until="domcontentloaded", timeout=30000)
                    page.wait_for_timeout(1500)
                except Exception:
                    pass
                drilled = True
                deadline = time.time() + timeout_s
                start = time.time()
                continue
        try:
            page.mouse.wheel(0, 1200)
        except Exception:
            pass
        page.wait_for_timeout(1000)
    return []
