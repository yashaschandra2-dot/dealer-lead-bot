"""End-to-end tests against local mock dealer sites (see mock_sites.py)."""
import json
import sys
from pathlib import Path

import pytest
from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).parent))
import mock_sites  # noqa: E402
from dealer_lead.cli import run_one  # noqa: E402
from dealer_lead.forms import Contact, _classify  # noqa: E402

URLS = mock_sites.start_all(base_port=8801)


@pytest.fixture(scope="module")
def browser():
    with sync_playwright() as p:
        b = p.chromium.launch(channel="chromium")
        yield b
        b.close()


@pytest.mark.parametrize("site", [k for k in mock_sites.SITES if k != "I"])
def test_site_end_to_end(browser, site, tmp_path):
    before = len(mock_sites.SUBMISSIONS)
    r = run_one(browser, URLS[site], Contact(), tmp_path, submit=True, max_vdps=3, verbose=False)
    assert r.status == "CONFIRMED", "\n".join(r.log)
    new = [s for s in mock_sites.SUBMISSIONS[before:] if s["site"] == site]
    assert len(new) == 1, "exactly one lead must be submitted"
    body = new[0]["body"]
    assert "testlead" in body and ("Test Lead" in body or ("Test" in body and "Lead" in body))
    assert "newsletter" not in new[0]["path"] and "subscribe" not in new[0]["path"]


def test_used_vehicle_never_chosen_and_contact_page_avoided(browser, tmp_path):
    before = len(mock_sites.SUBMISSIONS)
    r = run_one(browser, URLS["H"], Contact(), tmp_path, submit=True, max_vdps=3, verbose=False)
    assert r.status == "CONFIRMED", "\n".join(r.log)
    assert "/viewdetails/new/" in r.vehicle_url
    new = mock_sites.SUBMISSIONS[before:]
    assert len(new) == 1 and new[0]["path"] == "/lead"


def test_block_on_inner_page_is_reported(browser, tmp_path):
    r = run_one(browser, URLS["I"], Contact(), tmp_path, submit=True, max_vdps=3, verbose=False)
    assert r.status == "FAILED"
    assert r.evidence.startswith("blocked by bot protection on inventory page"), r.evidence


def test_dry_run_does_not_submit(browser, tmp_path):
    before = len(mock_sites.SUBMISSIONS)
    r = run_one(browser, URLS["A"], Contact(), tmp_path, submit=False, max_vdps=3, verbose=False)
    assert r.status == "FILLED_NOT_SUBMITTED"
    assert len(mock_sites.SUBMISSIONS) == before


@pytest.mark.parametrize("attrs,kind", [
    ({"name": "full_name", "placeholder": "Your Name"}, "fullname"),
    ({"name": "fname"}, "first"),
    ({"name": "lname"}, "last"),
    ({"name": "contact[name]"}, "fullname"),
    ({"name": "email_address"}, "email"),
    ({"type": "tel"}, "phone"),
    ({"name": "postal_code"}, "zip"),
    ({"tag": "textarea", "name": "q"}, "message"),
])
def test_field_classifier(attrs, kind):
    f = {"tag": "input", "type": "text", "name": "", "id": "", "placeholder": "", "aria": "",
         "autocomplete": "", "label": ""}
    f.update(attrs)
    assert _classify(f) == kind
