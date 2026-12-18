# dealer-lead-bot

A command-line tool that takes **any car dealership's homepage URL** and, with no manual steps:

1. finds and opens the **new-vehicle inventory** page,
2. picks a vehicle and opens its **vehicle details page (VDP)**,
3. fills and submits an **inquiry form** on that VDP with test contact details (customer name **Test Lead**),
4. reports whether the **site confirmed the submission**.

No URLs, platforms or selectors are hard-coded per dealer. Everything is found with heuristics that work across the common dealer website platforms (Dealer.com, DealerInspire, DealerOn, Dealer eProcess, Toyota SmartPath-style single-page apps, and custom sites).

## How I built it

I built this with an AI coding assistant (Claude), which the assignment allows. I set the requirements, ran every real-site test from my own machine, reviewed the failure logs to decide what to fix next, and checked each fix against the mock-site test suite. I can walk through every module and design choice.

## Setup

Requires Python 3.10+.

```bash
git clone <this repo> && cd dealer-lead-bot
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python -m playwright install chromium
```

## Run

```bash
# one site
python -m dealer_lead https://www.somedealer.com

# many sites (one URL per line)
python -m dealer_lead --file urls.txt

# find and fill the form but DON'T submit (safe for trying new sites)
python -m dealer_lead --dry-run https://www.somedealer.com

# watch it work in a visible window
python -m dealer_lead --headed https://www.somedealer.com
```

**Browser:** it uses Playwright's own bundled Chromium (installed by the setup step above), so it doesn't matter which browser is installed on your machine. It runs the full Chromium in headless mode. If a site's bot protection refuses the headless browser on any page (homepage, inventory or vehicle page), the tool **automatically retries that site once in a visible window** (no manual steps; turn this off with `--no-retry-headed`). Optionally, `--channel chrome` or `--channel msedge` uses an installed Chrome or Edge instead.

Options: `--first/--last/--email/--phone/--zip/--message` change the test contact (defaults: `Test` / `Lead` / `testlead@example.com` / `3125550142` / `60601`), `--max-vehicles N` sets how many VDPs to try per site (default 3), `--out DIR` sets where results go, `-q` hides the step log.

### Output

For each site it prints a step log and a one-line verdict, then a summary table:

```
STATUS                SITE                                    EVIDENCE
CONFIRMED             www.dealer-one.com                      confirmation text: "Thank you! Your request has been received."
UNCONFIRMED           www.dealer-two.com                      form disappeared and a POST returned 2xx, but no confirmation message was found
FAILED                www.dealer-three.com                    visible CAPTCHA on form (not solved by design)

Confirmed 1/3. Details: results/20261219-101500/results.json
```

| Status | Meaning |
|---|---|
| `CONFIRMED` | The site showed a confirmation (new "thank you / received / we'll be in touch" text, or a redirect to a thank-you URL). |
| `UNCONFIRMED` | Submitted, but no confirmation message was detected. Evidence says what *was* seen (e.g. a 2xx POST). |
| `FAILED` | Couldn't get there (no inventory, no form, validation errors, CAPTCHA, bot block). `stage` says where. |
| `FILLED_NOT_SUBMITTED` | `--dry-run` result. |

`results/<timestamp>/summary.md` is the same table in Markdown. `results/<timestamp>/results.json` has, per site: the inventory URL, the vehicle URL, every field filled, POST requests observed after submit, validation errors, and the full step log. Screenshots for each step (`01_home`, `02_inventory`, `03_vehicle`, `04_filled`, `05_after_submit`) are saved per site.

## How it works

**1. New inventory.** It collects every link on the homepage (including ones in hidden mega-menus) and scores them: URL patterns (`/new-inventory`, `/new-vehicles`, `searchnew.aspx`, `/inventory/new`, `?type=new`, …), link text ("New Inventory", "Shop New", "461 New Cars", …), with penalties for used/certified/specials/service/finance. It visits the best candidates in order. If nothing on the homepage scores, it tries the standard inventory paths of the major platforms.

**2. Picking a vehicle.** Used, pre-owned and certified vehicles are never chosen. On the inventory page it polls (scrolling, since most listings render with JavaScript) for VDP links: a 17-character VIN in the URL, known VDP URL shapes per platform, link text like "2025 Toyota Camry LE", and a price or VIN nearby. Single-page-app sites whose vehicle cards have no `href` are handled by clicking a card and waiting for the URL to change. Sites that open on a "pick a model" page get one click (or link) into a model first.

**3. Finding the form.** On the VDP it scrolls through the page (lazy-loaded forms), then looks in every frame, including iframes and open shadow DOM widgets (many third-party lead tools render there), for containers holding a visible email field. An email field is recognised by its attributes or by its visible label. Both `<form>` elements and form-less React-style widgets count. Each candidate is scored up for name, phone and comment fields and words like availability, price, question or contact. It is scored down for newsletter, trade-in value, credit application, login and search forms. If there's no good inline form, it clicks calls-to-action in priority order ("Confirm Availability" → "Get ePrice / Get Today's Price" → "Ask a Question / Request Info" → "Test Drive" → generic "Contact Us") and looks for a modal, iframe or widget. A CTA that navigates to a page that no longer identifies the vehicle (such as a generic /contact page) is rejected, so the inquiry is always about the chosen vehicle.

**4. Filling.** Each field is classified from its name, id, placeholder, aria-label, autocomplete attribute and `<label>`, then filled:

| Field type | Value |
|---|---|
| First / last / full name | `Test`, `Lead`, `Test Lead` |
| Email, phone, ZIP | Test values (phone masks are handled by typing keys when `fill` doesn't stick) |
| Comments | A note that this is an automated test lead, please disregard |
| Required selects | First real option; "Email" for contact-method fields |
| Required radio groups | Email if offered, else the first option |
| Checkboxes | Required ones and consent/authorization boxes (never newsletter opt-ins) |

**5. Submit and confirm.** It clicks the form's submit button (waiting for it to become enabled). Multi-step forms ("Agree & Continue" → question → "Submit") are followed for up to 4 steps. Every filled field is marked, so a step is only advanced when brand-new empty fields appear; that prevents double submission. Then, for up to 25 seconds, it compares the text of every frame against the text from before the submit. New confirmation wording counts as confirmed (a page watcher also catches messages that appear only briefly, like toasts), and so does a redirect to a thank-you/confirmation URL. It also records POST/XHR responses and validation errors as evidence. It never submits twice on the same site: it only moves to another vehicle if no request went out.

Pop-ups (promo modals, cookie banners, chat invites) are closed by preferring "No thanks / Deny / Decline / Close" buttons.

## What I tested

**Automated tests (`pytest`, 20 tests, all passing):**

```bash
python -m pytest -q tests
```

`tests/mock_sites.py` runs ten local mock dealer sites, each built to copy a different real-world pattern:

| Site | Pattern it copies |
|---|---|
| A (Dealer.com-like) | Listings rendered by JS after a delay, inline form, `fetch()` submit, cookie banner, decoy newsletter form |
| B (DealerInspire-like) | Inventory link only inside a hover mega-menu, promo pop-up, modal form, full-name field, masked phone, required consent checkbox and required select |
| C (DealerOn-like) | `searchnew.aspx`, VDP URLs without a VIN, "Get ePrice" form inside an iframe, classic POST with redirect to `/thank-you` |
| D (custom) | No inventory link on the homepage (path-guess fallback), form-less `div` widget, decoy "Value Your Trade" form above it |
| E (custom) | Server-side validation (10-digit phone, ZIP), radio group |
| F (Toyota SmartPath-like SPA) | "461 New Cars" link, model-picker page, model tiles and vehicle cards with no `href` (pushState routing), dialog form whose Submit stays disabled until the form is valid |
| G (space.auto-like) | Fields identified only by visible labels, no `<form>` tag, consent box mentioning marketing, two-step "Agree & Continue" → question → Submit |
| H (custom) | Inventory page is a model grid; a used car listed first; lead widget inside an open shadow root; a generic "Contact Us" link that must not be used |
| I (custom) | Homepage fine, but the inventory page shows "Access Denied" to headless browsers |
| J (DealerOn-like) | "Request Pricing Details" CTA; the only confirmation is a toast that disappears after 0.6 s |

Each end-to-end test asserts `CONFIRMED`, that **exactly one** lead was received, that it carries the test name/email, and that it didn't go to the newsletter form. Extra tests check that a used car is never chosen, that a generic contact page isn't used, that a block on an inner page is reported, that a dry run submits nothing, and that the field classifier labels fields correctly.

**Real dealer sites (development):** During development, live dealer sites were inspected in a browser without submitting (a Toyota SmartPath site and a space.auto site) to see how their inventory pages and lead forms are built, and I ran the tool in `--dry-run` mode against Chicago-area dealer sites. Each failure was traced through the step log and fixed generically, with no site-specific code. Mock sites F–J each reproduce a pattern found this way.

### Real-site results (real submissions)

**Batch 1: 10 downtown Chicago dealers (earlier version of the tool)**

| Site | Result | Evidence |
|---|---|---|
| dthondachicago.com | FAILED | Blocked by bot protection on homepage ("Access Denied") |
| napletondowntownhyundai.com | UNCONFIRMED | Multi-step form submitted; no confirmation message detected |
| napletondowntown.com | UNCONFIRMED | Multi-step form submitted; no confirmation message detected |
| mcgrathacuraofdowntownchicago.com | FAILED | Blocked by bot protection on inventory page ("Just a moment...") |
| genesisofdowntownchicago.com | UNCONFIRMED | Form closed and the POST returned 2xx; no confirmation message found |
| dttoyotachicago.com | UNCONFIRMED | Form closed and the POST returned 2xx; no confirmation message found |
| marinochevrolet.com | CONFIRMED | "Thank You For Your Interest" page |
| subaruchicago.com | FAILED | Blocked by bot protection on homepage ("Access Denied") |
| oakbrooktoyota.com | FAILED | Only "Schedule Test Drive" was recognised; it needs a date/time, so validation failed |
| toyotaofnaperville.com | FAILED | Inventory runs on a separate Toyota SmartPath site whose pages were read as error pages |

1 confirmed, 4 submitted but confirmation not detected, 3 blocked, 2 other failures. These led to fixes: broader confirmation wording, a watcher for messages that appear only briefly, multi-step forms, shadow-DOM widgets, the "Request Pricing" button, date/time fields, and never choosing used cars. These dealers were not re-run, to avoid sending them duplicate test leads.

**Batch 2: 12 suburban dealers (final version)**

| Site | Result | Evidence |
|---|---|---|
| bobrohrmanschaumburgford.com | CONFIRMED | "Thank You!" |
| hopkinsfordelgin.com | CONFIRMED | "We have received your information and a representative will contact you" |
| fordhuntley.com | UNCONFIRMED | Submitted; no confirmation message detected |
| rodbakerford.com | CONFIRMED | "Thank you for your submission. Someone from our dealership will be in touch" |
| manningford.com | CONFIRMED | "Thank You!" |
| worldkiajoliet.com | UNCONFIRMED* | First run: site rejected the 555 test phone number. Re-run with real contact details: submitted, no confirmation message detected |
| geraldnissannorthaurora.com | FAILED | Blocked by bot protection on inventory page ("Just a moment...") |
| geraldsubarunorthaurora.com | FAILED | Blocked by bot protection on inventory page ("Just a moment...") |
| westphalchevy.com | FAILED* | Site rejected the @example.com test email; still failed validation when re-run with real contact details |
| schaumburghondaautos.com | CONFIRMED | "Thank you for your entry!" |
| kunesmercedes.com | FAILED | No usable inquiry form found on the vehicle pages tried |
| kuneschryslersycamore.com | FAILED | Blocked by bot protection on homepage ("Forbidden") |

\* Re-run with `--email` / `--phone` set to real contact details I control.

5 confirmed, 2 submitted without a detected confirmation, 3 blocked, 2 other failures. On the 9 sites that allow automated browsers: 5 confirmed.

**What this shows:** the main real-world obstacle is bot protection (6 of 22 sites), which the tool reports rather than bypasses. The next most common gap is confirmation detection on sites that confirm without clear text.

## Known limitations

- **CAPTCHAs and bot protection** (reCAPTCHA challenges, Cloudflare/Akamai interstitials) are detected and reported, never solved or bypassed. Sites that only refuse *headless* browsers are retried automatically in a visible window; sites that demand a human check will still fail.
- **Closed** shadow roots can't be read by page scripts (open ones are handled).
- A CTA that opens the form **in a new browser tab** isn't followed yet.
- Confirmation detection is text-based (English). A site that confirms only with an icon, or silently, shows as `UNCONFIRMED`, with the POST status as evidence.
- Multi-step forms (Next → Next → Submit) work only if every step shares one container.
- Some sites reject reserved test values (555 phone numbers, `@example.com` emails). Use `--email` and `--phone` with contact details you control for those sites.
- Real leads land in the dealer's CRM. The comment field marks them as tests, but use `--dry-run` while experimenting.
