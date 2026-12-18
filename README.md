# dealer-lead-bot

A command-line tool that takes **any car dealership's homepage URL** and, with no manual steps:

1. finds and opens the **new-vehicle inventory** page,
2. picks a vehicle and opens its **vehicle details page (VDP)**,
3. fills and submits an **inquiry form** on that VDP with test contact details (customer name **Test Lead**),
4. reports whether the **site confirmed the submission**.

No URLs, platforms or selectors are hard-coded per dealer. Everything is found with heuristics that work across the common dealer website platforms (Dealer.com, DealerInspire, DealerOn, Dealer eProcess, Toyota SmartPath-style single-page apps, and custom sites).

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

# watch it work / use your installed Chrome (helps on bot-protected sites)
python -m dealer_lead --headed --channel chrome https://www.somedealer.com
```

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

`results/<timestamp>/results.json` has, per site: the inventory URL, the vehicle URL, every field filled, POST requests observed after submit, validation errors, and the full step log. Screenshots for each step (`01_home`, `02_inventory`, `03_vehicle`, `04_filled`, `05_after_submit`) are saved per site.

## How it works

**1. New inventory.** It collects every link on the homepage (including ones in hidden mega-menus) and scores them: URL patterns (`/new-inventory`, `/new-vehicles`, `searchnew.aspx`, `/inventory/new`, `?type=new`, …), link text ("New Inventory", "Shop New", "461 New Cars", …), with penalties for used/certified/specials/service/finance. It visits the best candidates in order. If nothing on the homepage scores, it tries the standard inventory paths of the major platforms.

**2. Picking a vehicle.** On the inventory page it polls (scrolling, since most listings render with JavaScript) for VDP links: a 17-character VIN in the URL, known VDP URL shapes per platform, link text like "2025 Toyota Camry LE", and a price or VIN nearby. Single-page-app sites whose vehicle cards have no `href` are handled by clicking a card and waiting for the URL to change. Sites that open on a "pick a model" page get one click into a model first.

**3. Finding the form.** On the VDP it scrolls through the page (lazy-loaded forms), then looks in every frame, including iframes, for containers holding a visible email field. Both `<form>` elements and form-less React-style widgets count. Each candidate is scored up for name, phone and comment fields and words like availability, price, question or contact. It is scored down for newsletter, trade-in value, credit application, login and search forms. If there's no good inline form, it clicks calls-to-action in priority order ("Confirm Availability" → "Get ePrice / Get Today's Price" → "Request Info / Contact Us" → "Test Drive") and looks for a modal, iframe or new form.

**4. Filling.** Each field is classified from its name, id, placeholder, aria-label, autocomplete attribute and `<label>`, then filled:

| Field type | Value |
|---|---|
| First / last / full name | `Test`, `Lead`, `Test Lead` |
| Email, phone, ZIP | Test values (phone masks are handled by typing keys when `fill` doesn't stick) |
| Comments | A note that this is an automated test lead, please disregard |
| Required selects | First real option; "Email" for contact-method fields |
| Required radio groups | Email if offered, else the first option |
| Checkboxes | Only required ones or consent/terms boxes (never newsletter opt-ins) |

**5. Submit and confirm.** It clicks the form's submit button (waiting for it to become enabled) and then, for up to 25 seconds, compares the text of every frame against the text from before the submit. New confirmation wording counts as confirmed, and so does a redirect to a thank-you/confirmation URL. It also records POST/XHR responses and validation errors as evidence. It never submits twice on the same site: it only moves to another vehicle if no request went out.

Pop-ups (promo modals, cookie banners, chat invites) are closed by preferring "No thanks / Deny / Decline / Close" buttons.

## What I tested

**Automated tests (`pytest`, 15 tests, all passing):**

```bash
python -m pytest -q tests
```

`tests/mock_sites.py` runs six local mock dealer sites, each built to copy a different real-world pattern:

| Site | Pattern it copies |
|---|---|
| A (Dealer.com-like) | Listings rendered by JS after a delay, inline form, `fetch()` submit, cookie banner, decoy newsletter form |
| B (DealerInspire-like) | Inventory link only inside a hover mega-menu, promo pop-up, modal form, full-name field, masked phone, required consent checkbox and required select |
| C (DealerOn-like) | `searchnew.aspx`, VDP URLs without a VIN, "Get ePrice" form inside an iframe, classic POST with redirect to `/thank-you` |
| D (custom) | No inventory link on the homepage (path-guess fallback), form-less `div` widget, decoy "Value Your Trade" form above it |
| E (custom) | Server-side validation (10-digit phone, ZIP), radio group |
| F (Toyota SmartPath-like SPA) | "461 New Cars" link, model-picker page, model tiles and vehicle cards with no `href` (pushState routing), dialog form whose Submit stays disabled until the form is valid |

Each end-to-end test asserts `CONFIRMED`, that **exactly one** lead was received, that it carries the test name/email, and that it didn't go to the newsletter form. There's also a dry-run test (no submission) and unit tests for the field classifier.

**Real-site check:** I walked through a live Toyota SmartPath dealer site (homepage → new inventory → model → vehicle → "Confirm Availability" dialog) by hand, without submitting. That walkthrough is what drove the SPA click-navigation, model drill-down and "Deny cookies" handling, and mock site F copies that flow.

*Before submitting: add your own results from real dealer sites here (run `--dry-run` first, then real runs).*

## Known limitations

- **CAPTCHAs and bot protection** (reCAPTCHA challenges, Cloudflare/Akamai interstitials) are detected and reported, never bypassed. `--headed --channel chrome` helps on sites that block headless browsers.
- **Shadow DOM** forms aren't searched (rare on dealer sites).
- A CTA that opens the form **in a new browser tab** isn't followed yet.
- Confirmation detection is text-based (English). A site that confirms only with an icon, or silently, shows as `UNCONFIRMED`, with the POST status as evidence.
- Multi-step forms (Next → Next → Submit) work only if every step shares one container.
- Real leads land in the dealer's CRM. The comment field marks them as tests, but use `--dry-run` while experimenting.
