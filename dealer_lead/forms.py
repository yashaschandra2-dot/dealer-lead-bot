"""Locate, fill, submit and verify a vehicle inquiry form."""
from __future__ import annotations

import re
import time
from dataclasses import dataclass, field

from . import js

NEG_FORM = re.compile(r"newsletter|subscribe|sign up for|log ?in|sign ?in|password|search inventory|"
                      r"value your trade|trade-?in value|credit app|apply for financ|pre-?qualif|careers|"
                      r"service appointment|schedule service", re.I)
POS_FORM = re.compile(r"availab|price|quote|question|interested|contact|inquir|request|more info|"
                      r"message|comments|test drive|vehicle|e-?price", re.I)

CONFIRM_RE = re.compile(
    r"thank you|thanks( for| so much|!|,)|we('ve| have) received|has been (received|sent|submitted)|"
    r"(was|were) (successfully )?(received|sent|submitted)|successfully (sent|submitted|received)|"
    r"submission (received|successful|complete)|request (has been |was )?(received|sent|submitted)|"
    r"we('ll| will) (be in touch|contact you|get back|reach out|respond|follow up|be contacting)|"
    r"(someone|a representative|our team|a member of our team|a specialist|we) will (be in touch|contact you|reach out|get back|follow up)|"
    r"message (has been |was )?sent|inquiry (has been |was )?(received|sent|submitted)|lead (has been )?submitted|"
    r"you'?re all set|all set!|got your (request|message|info)|received your (request|message|inquiry|info)|"
    r"request sent|appreciate your (interest|inquiry)|success(fully)?!",
    re.I)


@dataclass
class Contact:
    first: str = "Test"
    last: str = "Lead"
    email: str = "testlead@example.com"
    phone: str = "3125550142"
    zip: str = "60601"
    message: str = ("This is an automated TEST inquiry submitted for a software evaluation. "
                    "Please disregard - no follow-up needed.")

    @property
    def full(self) -> str:
        return f"{self.first} {self.last}"


@dataclass
class FormRef:
    frame: object
    id: str
    meta: dict
    score: float


@dataclass
class SubmitResult:
    status: str                      # CONFIRMED | UNCONFIRMED | FAILED
    evidence: str = ""
    filled: list = field(default_factory=list)
    errors: list = field(default_factory=list)
    post_requests: list = field(default_factory=list)


# ------------------------------------------------------------------ locating

def _score_form(m: dict) -> float:
    if m["hasPassword"]:
        return -99
    text = m["text"] + " " + m["cls"] + " " + m["action"]
    s = float(min(m["nFields"], 8))
    if m["nFields"] < 2:
        s -= 10                      # email-only → newsletter
    low = m["text"].lower()
    has_name = m["hasName"] or bool(re.search(r"\b(first|last|full|your)?\s?name\b", low))
    has_phone = m["hasPhone"] or "phone" in low
    s += 3 * has_name + 2 * has_phone + 1.5 * m["hasTextarea"]
    if POS_FORM.search(text):
        s += 3
    if NEG_FORM.search(text):
        s -= 8
    return s


def scan_forms(page) -> list[FormRef]:
    refs: list[FormRef] = []
    for i, fr in enumerate(page.frames):
        try:
            metas = fr.evaluate(js.SCAN_FORMS, f"dlb{i}_")
        except Exception:
            continue
        for m in metas:
            sc = _score_form(m)
            if sc >= 5:
                refs.append(FormRef(fr, m["id"], m, sc))
    refs.sort(key=lambda r: -r.score)
    return refs


def dismiss_overlays(page) -> None:
    for _ in range(2):
        n = 0
        for fr in page.frames[:1]:
            try:
                n += fr.evaluate(js.DISMISS_OVERLAYS, None)
            except Exception:
                pass
        if not n:
            break
        page.wait_for_timeout(600)


def _scroll_through(page) -> None:
    """Scroll down the page in steps so lazy-loaded inline forms render."""
    try:
        h = page.evaluate("() => document.body ? document.body.scrollHeight : 0")
        y = 0
        while y < min(h, 15000):
            y += 1200
            page.evaluate(f"window.scrollTo(0, {y})")
            page.wait_for_timeout(250)
        page.evaluate("window.scrollTo(0, 0)")
    except Exception:
        pass


def _same_vehicle(vdp_url: str, url: str) -> bool:
    """A CTA may open a vehicle-specific page (e.g. /eprice?vin=...). Accept it only
    if it still identifies the same vehicle; generic /contact pages are rejected."""
    from .navigator import VIN_RE
    m = VIN_RE.search(vdp_url)
    return bool(m and m.group(0).lower() in url.lower())


def locate_form(page, log) -> FormRef | None:
    """Find a lead form on the VDP: inline first, then via CTA buttons."""
    _scroll_through(page)
    forms = scan_forms(page)
    # An inline form that clearly targets this vehicle is good enough.
    if forms and forms[0].score >= 9:
        log(f"inline form found (score {forms[0].score:.1f})")
        return forms[0]
    inline_best = forms[0] if forms else None

    vdp_url = page.url
    try:
        ctas = page.evaluate(js.FIND_CTAS, "cta")
    except Exception:
        ctas = []
    log(f"CTAs: {[c['text'] for c in ctas]}")
    tried = set()
    for c in ctas:
        if c["text"].lower() in tried:
            continue
        tried.add(c["text"].lower())
        loc = page.locator(f'[data-dlb-cta="{c["id"]}"]').first
        try:
            loc.scroll_into_view_if_needed(timeout=3000)
            loc.click(timeout=5000)
        except Exception:
            try:
                loc.click(timeout=3000, force=True)
            except Exception:
                continue
        # modal / iframe / third-party widget may take a moment to load
        for _ in range(12):
            page.wait_for_timeout(700)
            if page.url != vdp_url and not _same_vehicle(vdp_url, page.url):
                log(f"  '{c['text']}' left the vehicle page ({page.url[:80]}); going back")
                break
            forms = scan_forms(page)
            if forms and (not inline_best or forms[0].score >= inline_best.score):
                log(f"form after clicking '{c['text']}' (score {forms[0].score:.1f})")
                return forms[0]
        # restore state: close modal / navigate back
        page.keyboard.press("Escape")
        if page.url != vdp_url:
            try:
                page.goto(vdp_url, wait_until="domcontentloaded", timeout=30000)
                page.wait_for_timeout(1500)
            except Exception:
                pass
        if len(tried) >= 4:
            break
        try:
            page.evaluate(js.FIND_CTAS, "cta")  # re-tag after DOM changes
        except Exception:
            pass
    if inline_best:
        forms = scan_forms(page)
        if forms:
            log(f"using best inline form (score {forms[0].score:.1f})")
            return forms[0]
    return None


# ------------------------------------------------------------------- filling

def _classify(f: dict) -> str:
    blob = " ".join([f["name"], f["id"], f["placeholder"], f["aria"], f["autocomplete"], f["label"]]).lower()
    t = f["type"]
    if t == "checkbox":
        return "checkbox"
    if t == "radio":
        return "radio"
    if f["tag"] == "select":
        return "select"
    if t == "email" or "email" in blob or "e-mail" in blob:
        return "email"
    if t == "tel" or re.search(r"phone|mobile|cell|tel\b|telephone", blob):
        return "phone"
    if re.search(r"full.?name", blob):
        return "fullname"
    if re.search(r"first|\bf_?name\b|given", blob):
        return "first"
    if re.search(r"last|\bl_?name\b|surname|family", blob):
        return "last"
    if re.search(r"zip|postal", blob):
        return "zip"
    if f["tag"] == "textarea" or re.search(r"comment|message|question|note|inquiry|details", blob):
        return "message"
    if re.search(r"\bname\b|full.?name|your.?name|^name|name$|contact.?name", blob) and not re.search(r"company|business|user", blob):
        return "fullname"
    if t in ("date", "datetime-local", "time"):
        return "date"
    if re.search(r"\bdate\b|preferred day|appointment day", blob):
        return "datetext"
    if re.search(r"\btime\b", blob) and t in ("text", ""):
        return "timetext"
    if t in ("text", "search", "number", "") or f["tag"] == "input":
        return "other"
    return "skip"


CONSENT_RE = re.compile(r"consent|agree|terms|privacy|acknowledg|authoriz|tcpa|permission|i understand|accept", re.I)
OPTIONAL_CB_RE = re.compile(r"subscribe|newsletter|sign me up", re.I)


def _choose_option(f: dict) -> str | None:
    opts = [o for o in f["options"] if not o["disabled"] and o["value"].strip()
            and not re.search(r"^(select|choose|--|please)", o["text"], re.I)]
    if not opts:
        return None
    blob = (f["name"] + f["id"] + f["label"]).lower()
    if re.search(r"contact|method|prefer", blob):
        for o in opts:
            if "email" in o["text"].lower():
                return o["value"]
    if re.search(r"state|province", blob):
        for o in opts:
            if o["value"].upper() in ("IL", "ILLINOIS") or o["text"].lower() == "illinois":
                return o["value"]
    if re.search(r"time|when", blob):
        for o in opts:
            if re.search(r"any|morning|asap", o["text"], re.I):
                return o["value"]
    return opts[0]["value"]


def _fill_text(loc, value: str) -> None:
    loc.click(timeout=3000)
    loc.fill(value, timeout=3000)
    got = loc.input_value(timeout=2000)
    digits = lambda s: re.sub(r"\D", "", s)
    if got != value and digits(got) != digits(value):
        # masked inputs (phone) often need real keystrokes
        loc.fill("", timeout=2000)
        loc.press_sequentially(value, delay=40, timeout=8000)


def fill_form(form: FormRef, contact: Contact, log) -> list:
    fr = form.frame
    fields = fr.evaluate(js.DESCRIBE_FIELDS, form.id)
    filled = []
    radios_done = set()
    for f in fields:
        kind = _classify(f)
        loc = fr.locator(f'[data-dlb-field="{f["key"]}"]').first
        val = None
        try:
            if kind == "first":
                val = contact.first
            elif kind == "last":
                val = contact.last
            elif kind == "fullname":
                val = contact.full
            elif kind == "email":
                val = contact.email
            elif kind == "phone":
                val = contact.phone
            elif kind == "zip":
                val = contact.zip
            elif kind == "message":
                val = contact.message
            elif kind == "other":
                if f["required"] and not f["value"]:
                    val = "Test"
            elif kind == "datetext":
                from datetime import date, timedelta
                d = date.today() + timedelta(days=3)
                if d.weekday() == 6:
                    d += timedelta(days=1)
                val = d.strftime("%m/%d/%Y")
            elif kind == "timetext":
                val = "10:00 AM"
            elif kind == "date":
                if f["required"] and not f["value"]:
                    from datetime import date, timedelta
                    d = date.today() + timedelta(days=3)
                    val = d.isoformat() if f["type"] == "date" else None
            if val is not None:
                if f["value"] and kind not in ("message",) and f["value"] == val:
                    continue
                _fill_text(loc, val)
                filled.append((kind, f["name"] or f["id"] or f["placeholder"], val))
            elif kind == "select":
                if f["value"] and not f["required"]:
                    continue
                opt = _choose_option(f)
                if opt and opt != f["value"]:
                    loc.select_option(opt, timeout=3000)
                    filled.append(("select", f["name"] or f["id"], opt))
            elif kind == "checkbox":
                text = f["label"] + " " + f["name"] + " " + f["id"]
                want = f["required"] or (CONSENT_RE.search(text) and not OPTIONAL_CB_RE.search(text))
                if want and not f["checked"]:
                    try:
                        loc.check(timeout=3000)
                    except Exception:
                        loc.check(timeout=3000, force=True)
                    filled.append(("checkbox", f["name"] or f["id"] or text[:40], True))
            elif kind == "radio":
                grp = f["name"] or f["key"]
                if grp in radios_done:
                    continue
                same = [g for g in fields if g["type"] == "radio" and (g["name"] or g["key"]) == grp]
                if any(g["checked"] for g in same):
                    radios_done.add(grp)
                    continue
                pick = next((g for g in same if "email" in (g["label"] + g["value"]).lower()), same[0])
                rl = fr.locator(f'[data-dlb-field="{pick["key"]}"]').first
                try:
                    rl.check(timeout=3000)
                except Exception:
                    rl.check(timeout=3000, force=True)
                radios_done.add(grp)
                filled.append(("radio", grp, pick["value"]))
        except Exception as e:
            log(f"could not fill {kind} {f['name'] or f['id']}: {str(e).splitlines()[0][:100]}")
    try:
        fr.evaluate(js.MARK_DONE, form.id)
    except Exception:
        pass
    return filled


# ------------------------------------------------------------ submit/confirm

def _texts(page) -> list[str]:
    out = []
    for fr in page.frames:
        try:
            out.append(fr.evaluate(js.BODY_TEXT))
        except Exception:
            out.append("")
    return out


def _new_confirmation(before: list[str], page) -> str | None:
    before_all = "\n".join(before)
    before_hits = len(CONFIRM_RE.findall(before_all))
    for t in _texts(page):
        for m in CONFIRM_RE.finditer(t):
            pass
    after_all = "\n".join(_texts(page))
    hits = list(CONFIRM_RE.finditer(after_all))
    if len(hits) > before_hits:
        # report the sentence around the newest-looking match
        for m in hits:
            s = max(0, after_all.rfind("\n", 0, m.start()) + 1)
            e = after_all.find("\n", m.end())
            line = after_all[s:e if e != -1 else None].strip()
            if line and line not in before_all:
                return line[:220]
        m = hits[-1]
        return after_all[max(0, m.start() - 60): m.end() + 100].replace("\n", " ").strip()
    return None


def captcha_blocking(page) -> bool:
    for fr in page.frames:
        try:
            if fr.evaluate(js.CAPTCHA_PRESENT, None):
                return True
        except Exception:
            pass
    return False


def submit_and_confirm(page, form: FormRef, log, wait_s: float = 25, contact_ref: Contact | None = None) -> SubmitResult:
    fr = form.frame
    btn_text = fr.evaluate(js.FIND_SUBMIT, form.id)
    posts: list = []

    def on_resp(resp):
        try:
            if resp.request.method in ("POST", "PUT") and resp.request.resource_type in ("xhr", "fetch", "document"):
                posts.append(f"{resp.status} {resp.request.method} {resp.url[:120]}")
        except Exception:
            pass

    page.on("response", on_resp)
    before = _texts(page)
    for f in page.frames:
        try:
            f.evaluate(js.INSTALL_WATCHER)
        except Exception:
            pass
    start_url = page.url
    def click_submit(form_id: str, btn: str | None) -> str | None:
        if btn is not None:
            log(f"clicking submit '{btn}'")
            b = fr.locator(f'[data-dlb-submit="{form_id}"]').first
            b.scroll_into_view_if_needed(timeout=3000)
            try:
                b.click(timeout=8000)
            except Exception:
                b.click(timeout=4000, force=True)
        else:
            log("no submit button found; pressing Enter in the email field")
            fr.locator(f'[data-dlb-form="{form_id}"] input[type=email], [data-dlb-form="{form_id}"] input[name*=email i]').first.press("Enter")
        return None

    try:
        click_submit(form.id, btn_text)
    except Exception as e:
        page.remove_listener("response", on_resp)
        return SubmitResult("FAILED", f"submit click failed: {str(e).splitlines()[0][:150]}")

    deadline = time.time() + wait_s
    errors: list = []
    gone_since = None
    steps = 1
    last_step_at = time.time()
    while time.time() < deadline:
        page.wait_for_timeout(800)
        try:
            conf = _new_confirmation(before, page) or _added_confirmation(page)
        except Exception:
            conf = None
        if conf:
            page.remove_listener("response", on_resp)
            return SubmitResult("CONFIRMED", f'confirmation text: "{conf}"', post_requests=posts)
        if page.url != start_url and re.search(r"thank|confirm|success|submitted", page.url, re.I):
            page.remove_listener("response", on_resp)
            return SubmitResult("CONFIRMED", f"redirected to {page.url}", post_requests=posts)
        # Multi-step forms ("Continue" -> more fields -> "Submit"): if new empty
        # fields appeared after a step, fill them and continue (max 4 steps).
        if steps < 4 and time.time() - last_step_at > 2.5 and contact_ref is not None:
            nxt = _next_step(page, form, contact_ref, log)
            if nxt is not None:
                form, fr = nxt, nxt.frame
                btn2 = fr.evaluate(js.FIND_SUBMIT, form.id)
                try:
                    click_submit(form.id, btn2)
                    steps += 1
                    last_step_at = time.time()
                    deadline = max(deadline, time.time() + wait_s)
                    gone_since = None
                    continue
                except Exception as e:
                    log(f"next-step click failed: {str(e).splitlines()[0][:100]}")
        try:
            st = fr.evaluate(js.FORM_ERRORS, form.id)
        except Exception:
            st = {"exists": False, "visible": False, "errors": []}
        errors = st["errors"]
        if captcha_blocking(page):
            page.remove_listener("response", on_resp)
            return SubmitResult("FAILED", "CAPTCHA challenge appeared after submit (not solved by design)",
                                errors=errors, post_requests=posts)
        if not st["visible"]:
            gone_since = gone_since or time.time()
            if time.time() - gone_since > 6:
                break
    page.remove_listener("response", on_resp)
    ok_posts = [p for p in posts if p.startswith("2")]
    if gone_since and ok_posts:
        return SubmitResult("UNCONFIRMED", "form disappeared and a POST returned 2xx, but no confirmation message was found",
                            errors=errors, post_requests=posts)
    if errors:
        return SubmitResult("FAILED", "validation errors after submit", errors=errors, post_requests=posts)
    return SubmitResult("UNCONFIRMED", "no confirmation message detected", errors=errors, post_requests=posts)


def _next_step(page, form: FormRef, contact: Contact, log) -> FormRef | None:
    """Return a form ref if a further step with empty fillable fields is showing."""
    candidates = []
    try:
        if form.frame.evaluate(js.FORM_ERRORS, form.id)["visible"]:
            candidates.append(form)
    except Exception:
        pass
    candidates += scan_forms_any(page)
    for cand in candidates:
        try:
            fields = cand.frame.evaluate(js.DESCRIBE_FIELDS, cand.id)
        except Exception:
            continue
        empty = [f for f in fields if f["type"] not in ("checkbox", "radio") and not f["value"] and not f["done"]
                 and _classify(f) not in ("skip",) and (f["required"] or _classify(f) in ("message", "first", "last", "fullname", "email", "phone", "zip"))]
        if empty:
            log(f"multi-step form: filling {len(empty)} new field(s)")
            fill_form(cand, contact, log)
            return cand
    return None


def scan_forms_any(page) -> list[FormRef]:
    """Like scan_forms but also accepts follow-up steps that have no email field
    (e.g. a step with only a comments box and a Submit button)."""
    refs = scan_forms(page)
    for i, fr in enumerate(page.frames):
        try:
            metas = fr.evaluate(js.SCAN_STEP_FORMS, f"dlbs{i}_")
        except Exception:
            continue
        for m in metas:
            refs.append(FormRef(fr, m["id"], m, 1.0))
    return refs


def _added_confirmation(page) -> str | None:
    """Confirmation text that appeared after submit, even if it has since vanished."""
    for f in page.frames:
        try:
            t = f.evaluate(js.ADDED_TEXT)
        except Exception:
            continue
        for line in t.split("\n"):
            if CONFIRM_RE.search(line) and len(line) < 300:
                return line.strip()[:220]
    return None
