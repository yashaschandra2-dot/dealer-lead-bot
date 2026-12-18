"""JavaScript snippets evaluated inside pages/frames."""

VISIBLE_FN = r"""
const __vis = (el) => {
  if (!el) return false;
  const r = el.getBoundingClientRect();
  const s = getComputedStyle(el);
  return r.width > 1 && r.height > 1 && s.visibility !== 'hidden' &&
         s.display !== 'none' && parseFloat(s.opacity || '1') > 0.05;
};
"""

COLLECT_LINKS = VISIBLE_FN + r"""
() => Array.from(document.querySelectorAll('a[href]')).map(a => {
  let ctx = '';
  const card = a.closest('article, li, [class*="vehicle" i], [class*="card" i], [class*="result" i], [class*="item" i]');
  if (card) ctx = (card.innerText || '').replace(/\s+/g, ' ').slice(0, 300);
  return {
    href: a.href,
    text: (a.innerText || a.textContent || '').trim().replace(/\s+/g, ' ').slice(0, 200),
    aria: a.getAttribute('aria-label') || '',
    title: a.getAttribute('title') || '',
    visible: __vis(a),
    ctx: ctx,
  };
})
"""

# Finds candidate lead forms (real <form>s or form-like containers) that hold a
# visible email input. Tags each with data-dlb-form so Python can address it.
SCAN_FORMS = VISIBLE_FN + r"""
(prefix) => {
  document.querySelectorAll('[data-dlb-form]').forEach(e => e.removeAttribute('data-dlb-form'));
  const emailSel = 'input[type=email], input[name*=email i], input[id*=email i], ' +
                   'input[placeholder*=email i], input[autocomplete=email], input[aria-label*=email i]';
  const emails = Array.from(document.querySelectorAll(emailSel)).filter(__vis);
  const out = []; const seen = new Set();
  for (const em of emails) {
    let c = em.closest('form');
    if (!c) {
      c = em.parentElement;
      while (c && c !== document.body) {
        const ins = Array.from(c.querySelectorAll('input, textarea, select')).filter(__vis);
        const btn = c.querySelector('button, input[type=submit], [role=button]');
        if (ins.length >= 3 && btn) break;
        c = c.parentElement;
      }
    }
    if (!c || c === document.body || seen.has(c)) continue;
    seen.add(c);
    const id = prefix + out.length;
    c.setAttribute('data-dlb-form', id);
    const fields = Array.from(c.querySelectorAll('input, textarea, select'))
      .filter(f => __vis(f) && !['hidden', 'submit', 'button', 'image', 'reset'].includes((f.type || '').toLowerCase()));
    const q = (s) => !!c.querySelector(s);
    out.push({
      id,
      nFields: fields.length,
      text: (c.innerText || '').replace(/\s+/g, ' ').slice(0, 600),
      hasTextarea: q('textarea'),
      hasPhone: q('input[type=tel], input[name*=phone i], input[id*=phone i], input[placeholder*=phone i]'),
      hasName: q('input[name*=name i], input[id*=name i], input[placeholder*=name i], input[autocomplete*=name], input[aria-label*=name i]'),
      hasPassword: q('input[type=password]'),
      action: c.getAttribute('action') || '',
      cls: (c.className && c.className.toString ? c.className.toString() : '') + ' ' + (c.id || ''),
    });
  }
  return out;
}
"""

# Describes every fillable field inside a tagged container.
DESCRIBE_FIELDS = VISIBLE_FN + r"""
(formId) => {
  const c = document.querySelector(`[data-dlb-form="${formId}"]`);
  if (!c) return [];
  const labelFor = (f) => {
    let t = '';
    if (f.id) { const l = document.querySelector(`label[for="${CSS.escape(f.id)}"]`); if (l) t += ' ' + l.innerText; }
    const pl = f.closest('label'); if (pl) t += ' ' + pl.innerText;
    const lb = f.getAttribute('aria-labelledby');
    if (lb) lb.split(/\s+/).forEach(i => { const e = document.getElementById(i); if (e) t += ' ' + e.innerText; });
    if (!t.trim()) {
      const ok = (e) => e && c.contains(e) && e.innerText && e.innerText.length < 80 &&
                        !e.querySelector('input, select, textarea');
      const p = f.previousElementSibling;
      if (ok(p)) t += ' ' + p.innerText;
      else if (f.parentElement && f.parentElement !== c) {
        const pp = f.parentElement.previousElementSibling;
        if (ok(pp)) t += ' ' + pp.innerText;
      }
    }
    return t.replace(/\s+/g, ' ').trim().slice(0, 200);
  };
  const fields = Array.from(c.querySelectorAll('input, textarea, select'));
  const out = [];
  fields.forEach((f, i) => {
    const type = (f.type || f.tagName).toLowerCase();
    if (['hidden', 'submit', 'button', 'image', 'reset', 'file', 'password'].includes(type)) return;
    if (f.disabled || f.readOnly) return;
    const visible = __vis(f) || ((type === 'checkbox' || type === 'radio') && __vis(f.closest('label') || f.parentElement));
    if (!visible) return;
    f.setAttribute('data-dlb-field', formId + '-' + i);
    out.push({
      key: formId + '-' + i,
      tag: f.tagName.toLowerCase(),
      type,
      name: f.name || '',
      id: f.id || '',
      placeholder: f.placeholder || '',
      aria: f.getAttribute('aria-label') || '',
      autocomplete: f.getAttribute('autocomplete') || '',
      label: labelFor(f),
      required: f.required || f.getAttribute('aria-required') === 'true' || /\*/.test(labelFor(f)),
      value: f.value || '',
      checked: !!f.checked,
      options: f.tagName === 'SELECT' ? Array.from(f.options).map(o => ({value: o.value, text: o.text.trim(), disabled: o.disabled})) : [],
    });
  });
  return out;
}
"""

FIND_SUBMIT = VISIBLE_FN + r"""
(formId) => {
  const c = document.querySelector(`[data-dlb-form="${formId}"]`);
  if (!c) return null;
  const cands = Array.from(c.querySelectorAll('button, input[type=submit], input[type=button], [role=button], a.btn, a[class*=submit i]')).filter(__vis);
  const txt = (b) => ((b.innerText || b.value || b.getAttribute('aria-label') || '') + '').trim().toLowerCase();
  const bad = /close|cancel|back|previous|reset|clear|dismiss|×|✕/;
  let best = null, bestScore = -1;
  cands.forEach(b => {
    const t = txt(b);
    if (bad.test(t)) return;
    let s = 0;
    if ((b.type || '').toLowerCase() === 'submit') s += 5;
    if (/submit|send|request|get|check|confirm|contact|inquire|continue|unlock|reserve|go/.test(t)) s += 4;
    if (b.tagName === 'BUTTON') s += 1;
    if (s >= bestScore) { bestScore = s; best = b; }
  });
  if (!best) return null;
  best.setAttribute('data-dlb-submit', formId);
  return txt(best).slice(0, 60);
}
"""

FORM_ERRORS = VISIBLE_FN + r"""
(formId) => {
  const c = document.querySelector(`[data-dlb-form="${formId}"]`);
  if (!c) return {exists: false, visible: false, errors: []};
  const errs = new Set();
  c.querySelectorAll('[aria-invalid=true], :invalid').forEach(f => {
    if (__vis(f) && f.tagName !== 'FORM' && f.tagName !== 'FIELDSET') errs.add('invalid: ' + (f.name || f.id || f.placeholder || f.type));
  });
  c.querySelectorAll('[class*=error i], [class*=invalid i], [role=alert]').forEach(e => {
    const t = (e.innerText || '').trim();
    if (__vis(e) && t && t.length < 160) errs.add(t);
  });
  return {exists: true, visible: __vis(c), errors: Array.from(errs).slice(0, 10)};
}
"""

# Clicks close/decline buttons on fixed overlays (modals, cookie banners, promos).
DISMISS_OVERLAYS = VISIBLE_FN + r"""
() => {
  let clicked = 0;
  const overlays = Array.from(document.querySelectorAll('body *')).filter(e => {
    const s = getComputedStyle(e);
    return (s.position === 'fixed' || s.position === 'sticky') && __vis(e) && parseInt(s.zIndex || '0') >= 10;
  }).slice(0, 60);
  const prefer = [/^(no,? thanks|no thank you|not now|maybe later|decline( all)?|reject( all)?|deny|dismiss|close|skip)\b/i,
                  /^(×|✕|x|✖)$/i,
                  /^(accept|allow( all)?( cookies)?|got it|i understand|ok|okay|agree|continue)\b/i];
  for (const ov of overlays) {
    // never dismiss an overlay that contains our lead form
    if (ov.querySelector('[data-dlb-form]')) continue;
    const btns = Array.from(ov.querySelectorAll('button, a, [role=button], [aria-label]')).filter(__vis);
    let done = false;
    for (const re of prefer) {
      for (const b of btns) {
        const t = ((b.innerText || '').trim() || b.getAttribute('aria-label') || b.getAttribute('title') || '').trim();
        const al = (b.getAttribute('aria-label') || '').toLowerCase();
        if (re.test(t) || (re === prefer[1] && /^(close|dismiss)/.test(al))) {
          try { b.click(); clicked++; done = true; } catch (e) {}
          break;
        }
      }
      if (done) break;
    }
  }
  return clicked;
}
"""

# Finds call-to-action buttons/links on a VDP that typically open a lead form.
FIND_CTAS = VISIBLE_FN + r"""
(prefix) => {
  document.querySelectorAll('[data-dlb-cta]').forEach(e => e.removeAttribute('data-dlb-cta'));
  const tiers = [
    /(check|confirm|request|verify) (vehicle )?availability|is (it|this) (still )?available|availability/i,
    /e-?price|get (today'?s |our best |your |the best |a )?price|unlock|request (a )?(quote|price)|get (a )?quote|best price|price alert/i,
    /request (more )?info|more info|get info|ask (a )?question|i'?m interested|contact us|contact dealer|email (us|dealer)|inquire|send (a )?message|get details/i,
    /schedule (a )?test drive|test drive/i,
  ];
  const bad = /trade|finance|credit|apply|pre-?qual|payment|calculat|chat|text us|call|directions|share|print|save|compare|window sticker|carfax|login|sign in|value your/i;
  const els = Array.from(document.querySelectorAll('a, button, [role=button], input[type=button]')).filter(__vis);
  const out = [];
  els.forEach((e) => {
    const t = ((e.innerText || e.value || e.getAttribute('aria-label') || e.getAttribute('title') || '') + '').replace(/\s+/g, ' ').trim();
    if (!t || t.length > 60 || bad.test(t)) return;
    const tier = tiers.findIndex(re => re.test(t));
    if (tier < 0) return;
    const id = prefix + out.length;
    e.setAttribute('data-dlb-cta', id);
    out.push({id, text: t, tier});
  });
  out.sort((a, b) => a.tier - b.tier);
  return out.slice(0, 8);
}
"""

CAPTCHA_PRESENT = VISIBLE_FN + r"""
() => Array.from(document.querySelectorAll('iframe')).some(f =>
  /recaptcha\/api2\/bframe|hcaptcha.com.*challenge|challenges.cloudflare/.test(f.src || '') && __vis(f))
"""

BODY_TEXT = "() => (document.body ? document.body.innerText : '')"


def _wrap(snippet: str) -> str:
    """Turn 'VISIBLE_FN + <arrow fn>' into one arrow function Playwright can evaluate."""
    body = snippet[len(VISIBLE_FN):] if snippet.startswith(VISIBLE_FN) else snippet
    return "(arg) => {" + VISIBLE_FN + " return (" + body.strip() + ")(arg); }"


COLLECT_LINKS = _wrap(COLLECT_LINKS)
SCAN_FORMS = _wrap(SCAN_FORMS)
DESCRIBE_FIELDS = _wrap(DESCRIBE_FIELDS)
FIND_SUBMIT = _wrap(FIND_SUBMIT)
FORM_ERRORS = _wrap(FORM_ERRORS)
DISMISS_OVERLAYS = _wrap(DISMISS_OVERLAYS)
FIND_CTAS = _wrap(FIND_CTAS)
CAPTCHA_PRESENT = _wrap(CAPTCHA_PRESENT)


# Clickable vehicle cards / model tiles that are not <a href> (SPA platforms).
FIND_CLICK_TARGETS = _wrap(VISIBLE_FN + r"""
(mode) => {
  document.querySelectorAll('[data-dlb-click]').forEach(e => e.removeAttribute('data-dlb-click'));
  const YEAR = /\b(19[89]\d|20[0-3]\d)\b/;
  const VIN = /\b[A-HJ-NPR-Z0-9]{17}\b/;
  const sel = '[role=link], [role=button], [onclick], a:not([href]), a[href^="javascript"], a[href="#"], button, div, article, li, h2, h3, h4';
  const bad = /used|pre-?owned|certified|trade|financ|credit|compare|save|share|print|filter|sort|clear|close|login|sign in|chat|call|directions|lease|payment|disclosure|accessor|learn (about|more)/i;
  const out = [];
  const seen = new Set();
  for (const e of document.querySelectorAll(sel)) {
    if (!__vis(e)) continue;
    const style = getComputedStyle(e);
    const clickable = e.matches('[role=link], [role=button], [onclick], a, button') || style.cursor === 'pointer';
    if (!clickable) continue;
    const t = (e.innerText || e.getAttribute('aria-label') || '').replace(/\s+/g, ' ').trim();
    if (!t || t.length > 400) continue;
    let score = 0;
    if (mode === 'vehicle') {
      if (YEAR.test(t) && /[a-z]{2,}/i.test(t)) score += 2;
      if (VIN.test(t)) score += 3;
      if (/vehicle detai|view detai|see detai|more detai/i.test(t)) score += 2;
      if (/\$\s?\d|msrp|price/i.test(t)) score += 1;
      if (score < 3 || /^(used|pre-?owned|certified)/i.test(t)) continue;
    } else {
      if (/vehicles? available|in stock|view inventory|see inventory|shop (now|inventory)|view (all|vehicles)|\(\d+\)/i.test(t)) score += 3;
      if (/\$\s?\d|starting|msrp/i.test(t)) score += 1;
      if (t.length > 200) score -= 2;
      if (score < 3 || bad.test(t.slice(0, 60))) continue;
    }
    // prefer the innermost clickable element carrying the text
    let skip = false;
    for (const s of seen) { if (e.contains(s)) { skip = true; break; } }
    if (skip) continue;
    seen.add(e);
    const id = mode + out.length;
    e.setAttribute('data-dlb-click', id);
    out.push({id, text: t.slice(0, 120), score});
  }
  out.sort((a, b) => b.score - a.score);
  return out.slice(0, 6);
}
""")
