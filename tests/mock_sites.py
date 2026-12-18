"""Local mock dealership sites that imitate common dealer-platform patterns.

Each site runs on its own port. They are deliberately varied: JS-rendered
listings, hidden mega-menus, promo pop-ups, cookie banners, modal forms,
iframe forms, div-based (form-less) React-style forms, masked phone inputs,
required consent boxes/selects, decoy newsletter and trade-in forms, and a
homepage with no inventory link at all.

Run standalone to click around:  python tests/mock_sites.py
"""
from __future__ import annotations

import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

SUBMISSIONS: list[dict] = []

BASE_CSS = """<style>body{font-family:sans-serif;margin:0}nav a{margin:8px}
.overlay{position:fixed;inset:0;background:rgba(0,0,0,.5);z-index:999;display:flex;align-items:center;justify-content:center}
.overlay .box{background:#fff;padding:30px}.cookie{position:fixed;bottom:0;left:0;right:0;background:#333;color:#fff;padding:12px;z-index:50}
.card{border:1px solid #ccc;margin:10px;padding:10px;display:inline-block;width:280px}
.modal{display:none;position:fixed;top:5%;left:25%;width:50%;background:#fff;border:2px solid #000;z-index:1000;padding:20px}
.mega{display:none}.has-mega:hover .mega{display:block}footer{margin-top:900px}</style>"""


def page(title: str, body: str) -> str:
    return f"<!doctype html><html><head><title>{title}</title>{BASE_CSS}</head><body>{body}</body></html>"


NEWSLETTER = """<footer><form class="newsletter" action="/subscribe" method="post">
<label>Sign up for our newsletter</label><input type="email" name="email" placeholder="Email"><button>Subscribe</button></form></footer>"""

# ------------------------------------------------------------------ site A
# Dealer.com-like: JS-rendered listings, inline VDP form, fetch() submit.
A = {
    "/": page("Springfield Toyota", """
<nav><a href="/">Home</a><a href="/new-inventory/index.htm">New Inventory</a>
<a href="/used-inventory/index.htm">Used Inventory</a><a href="/specials/new.htm">New Specials</a>
<a href="/service.htm">Service</a></nav>
<h1>Welcome to Springfield Toyota</h1>
<div class="cookie">We use cookies. <button onclick="this.parentElement.remove()">Accept</button></div>""" + NEWSLETTER),
    "/used-inventory/index.htm": page("Used", '<a href="/used/Honda/2019-Honda-Accord-1HGCV1F30KA012345.htm">2019 Honda Accord</a>'),
    "/new-inventory/index.htm": page("New Inventory", """
<h1>New Inventory</h1><div id="list">Loading...</div>
<script>setTimeout(()=>{document.getElementById('list').innerHTML=
['4T1C11AK5SU123456','4T1C11AK5SU654321','4T1C11AK5SU111111'].map(v=>
`<div class="card vehicle-card"><a href="/new/Toyota/2025-Toyota-Camry-LE-${v}.htm">2025 Toyota Camry LE</a>
<div>MSRP $29,495</div><div>VIN ${v}</div></div>`).join('')},1500)</script>"""),
    "/new/Toyota/*": page("2025 Toyota Camry LE", """
<h1>2025 Toyota Camry LE</h1><p>MSRP $29,495</p><button>Value Your Trade</button>
<form id="lead" class="contact-form"><h3>Check Availability</h3>
<label for="fn">First Name*</label><input id="fn" name="firstName" required>
<label for="ln">Last Name*</label><input id="ln" name="lastName" required>
<label for="em">Email*</label><input id="em" type="email" name="email" required>
<label for="ph">Phone</label><input id="ph" type="tel" name="phone">
<label for="cm">Comments</label><textarea id="cm" name="comments"></textarea>
<button type="submit">Send</button></form>
<script>document.getElementById('lead').addEventListener('submit',async e=>{e.preventDefault();
const fd=Object.fromEntries(new FormData(e.target));const r=await fetch('/lead',{method:'POST',body:JSON.stringify(fd)});
if(r.ok){e.target.outerHTML='<div class="success">Thank you! Your request has been received.</div>'}})</script>""" + NEWSLETTER),
}

# ------------------------------------------------------------------ site B
# DealerInspire-like: hidden mega-menu link, promo popup, modal form with
# full-name field, masked phone, required consent + required select.
B = {
    "/": page("Shelbyville Honda", """
<div class="overlay" id="promo"><div class="box"><h2>Holiday Sale!</h2><button onclick="promo.remove()">No Thanks</button></div></div>
<nav><span class="has-mega">Shop<div class="mega"><a href="/new-vehicles/">Shop New</a>
<a href="/used-vehicles/">Shop Pre-Owned</a><a href="/new-vehicles/civic/">Civic</a></div></span>
<a href="/finance/">Finance</a></nav><h1>Shelbyville Honda</h1>"""),
    "/new-vehicles/": page("New Vehicles", "<h1>New Hondas</h1>" + "".join(
        f'<div class="result-wrap"><a href="/inventory/new-2025-honda-civic-sedan-lx-2hgfe2f52sh5{i:05d}/">'
        f'<img alt="">2025 Honda Civic Sedan LX</a><span>$25,045</span></div>' for i in range(4))
        + '<a href="/new-vehicles/?page=2">Next</a>'),
    "/inventory/*": page("2025 Honda Civic", """
<h1>2025 Honda Civic Sedan LX</h1><button class="btn" onclick="document.getElementById('m').style.display='block'">Confirm Availability</button>
<a href="/finance/apply/">Apply for Financing</a>
<div class="modal" id="m"><form id="f"><h3>Confirm Availability</h3>
<input name="full_name" placeholder="Your Name" required>
<input name="email_address" placeholder="Email Address" required>
<input name="phone" id="phone" placeholder="(___) ___-____" required>
<select name="contact_pref" required><option value="">Preferred Contact</option><option value="phone">Phone</option><option value="email">Email</option></select>
<label><input type="checkbox" name="tcpa" required> I consent to be contacted</label>
<button type="submit">Submit</button><button type="button" onclick="m.style.display='none'">Close</button></form>
<div id="ok" style="display:none">Thanks! A member of our team will be in touch shortly.</div></div>
<script>
const ph=document.getElementById('phone');ph.addEventListener('input',()=>{let d=ph.value.replace(/\\D/g,'').slice(0,10);
let o=d;if(d.length>6)o=`(${d.slice(0,3)}) ${d.slice(3,6)}-${d.slice(6)}`;else if(d.length>3)o=`(${d.slice(0,3)}) ${d.slice(3)}`;ph.value=o});
f.addEventListener('submit',async e=>{e.preventDefault();if(!/^[^@]+@[^@]+\\.[a-z]+$/.test(f.email_address.value))return;
await fetch('/lead',{method:'POST',body:JSON.stringify(Object.fromEntries(new FormData(f)))});f.style.display='none';ok.style.display='block'})
</script>"""),
}

# ------------------------------------------------------------------ site C
# DealerOn-like: /searchnew.aspx, VDP URLs without VIN, "Get ePrice" opens an
# iframe; classic form POST that redirects to a thank-you page.
C = {
    "/": page("Capital City Ford", """<nav><a href="/searchused.aspx">Search Used</a>
<a href="/searchnew.aspx">Search New Inventory</a><a href="/service">Service</a></nav><h1>Capital City Ford</h1>"""),
    "/searchnew.aspx": page("Search New", "".join(
        f'<li class="vehicle-card"><a href="/new-Springfield/2025-Ford-F-150-XLT-id{12345670 + i}">2025 Ford F-150 XLT</a> Stock #F{i}</li>'
        for i in range(3))),
    "/new-Springfield/*": page("2025 Ford F-150", """<h1>2025 Ford F-150 XLT</h1>
<button onclick="document.getElementById('fr').innerHTML='<iframe src=/eprice-frame width=600 height=500></iframe>'">Get ePrice</button>
<div id="fr"></div>"""),
    "/eprice-frame": page("ePrice", """<form method="post" action="/eprice-submit" class="eprice">
<h3>Get Your ePrice</h3><input name="fname" placeholder="First Name" required><input name="lname" placeholder="Last Name" required>
<input name="email" type="email" placeholder="Email" required><input name="zip" placeholder="ZIP Code" required>
<input type="submit" value="Get ePrice"></form>"""),
    "/thank-you": page("Thank You", "<h1>Your inquiry has been submitted.</h1>"),
}

# ------------------------------------------------------------------ site D
# No inventory link on the homepage (fallback path guess), generic VDP
# path, div-based React-style form, decoy trade-in form above it.
D = {
    "/": page("Metro Chevrolet", '<nav><button>Inventory</button><a href="/about">About Us</a></nav><h1>Metro Chevrolet</h1>'),
    "/new-inventory/": page("New Inventory", "".join(
        f'<article><a href="/vehicle-details/2026-chevrolet-equinox-lt-3GNAXKEG1TL12345{i}">View Details</a>'
        f'<p>2026 Chevrolet Equinox LT  MSRP $31,000</p></article>' for i in range(3))),
    "/vehicle-details/*": page("2026 Equinox", """<h1>2026 Chevrolet Equinox LT</h1>
<form class="trade-form"><h3>Value Your Trade</h3><input name="name" placeholder="Name"><input type="email" name="email" placeholder="Email">
<input name="vin" placeholder="Trade VIN"><button>Get Trade-In Value</button></form>
<div class="lead-widget"><h3>Ask a question about this vehicle</h3>
<div><span>Name</span><input id="nm"></div><div><span>Email</span><input id="em" type="email"></div>
<div><span>Phone</span><input id="ph" type="tel"></div><div><span>Your question</span><textarea id="q"></textarea></div>
<div role="button" class="submit-btn" id="go">Send Message</div><p id="msg"></p></div>
<script>go.onclick=async()=>{if(!nm.value||!em.value){msg.textContent='Please complete required fields';return}
await fetch('/lead',{method:'POST',body:JSON.stringify({name:nm.value,email:em.value,phone:ph.value,q:q.value})});
document.querySelector('.lead-widget').innerHTML='<p>Your message was sent successfully. We will contact you soon.</p>'}</script>"""),
}

# ------------------------------------------------------------------ site E
# Server-side validation: phone must be 10 digits, zip required, terms radio.
E = {
    "/": page("Lakeside Nissan", '<nav><a href="/inventory/new">New Cars</a><a href="/inventory/used">Used Cars</a></nav>'),
    "/inventory/new": page("New", "".join(
        f'<div class="srp-item"><a href="/inventory/new/2025-nissan-rogue-sv-JN8BT3BB{i}SW123456">2025 Nissan Rogue SV</a></div>'
        for i in range(3))),
    "/inventory/new/*": page("Rogue", """<h1>2025 Nissan Rogue SV</h1>
<form id="f"><h3>Request More Info</h3><input name="first_name" placeholder="First name*" required>
<input name="last_name" placeholder="Last name*" required><input name="email" placeholder="Email*" required>
<input name="phone" placeholder="Phone*" required><input name="postal_code" placeholder="Zip*" required>
<p>Best time to call</p><label><input type="radio" name="when" value="morning">Morning</label><label><input type="radio" name="when" value="evening">Evening</label>
<button type="submit">Request Info</button><div class="error" id="err"></div></form>
<script>f.onsubmit=async e=>{e.preventDefault();const r=await fetch('/lead-validate',{method:'POST',body:JSON.stringify(Object.fromEntries(new FormData(f)))});
if(r.ok){f.innerHTML='<h2>Success! Your request was submitted.</h2>'}else{err.textContent=await r.text()}}</script>"""),
}


# ------------------------------------------------------------------ site F
# SPA like Toyota SmartPath: homepage link "461 New Cars" goes to a model
# picker; model tiles and vehicle cards are clickable divs with NO href
# (pushState routing); VDP opens a dialog whose Submit stays disabled until
# required fields are valid; cookie banner offers "Deny targeting cookies".
SPA = page("SmartPath", """
<div class="cookie" id="ck">Your Privacy &amp; Cookies <button onclick="ck.remove()">Deny targeting cookies</button>
<button onclick="ck.remove()">Allow all cookies</button></div>
<div id="app"></div>
<script>
const go=(u)=>{history.pushState({},'',u);render()};
function render(){const p=location.pathname, q=new URLSearchParams(location.search);
 if(p==='/inventory'){app.innerHTML='<h1>Available New Models</h1>'+['Corolla Cross','RAV4'].map((m,i)=>
   `<div role="link" class="tile" style="cursor:pointer" data-m="${m}"><h3>${m}</h3><p>$28,652 as shown</p><p>${12+i} Vehicles available</p></div>`).join('');
   document.querySelectorAll('.tile').forEach(t=>t.onclick=()=>setTimeout(()=>go('/inventory/search?series='+t.dataset.m),300));}
 else if(p==='/inventory/search'){app.innerHTML='<a href="/inventory">View All Models</a><p>Loading...</p>';
   setTimeout(()=>{app.innerHTML='<h2>67 Vehicles</h2>'+['4T36CRAV9VU035879','4T36CRAV8VU034125'].map(v=>
   `<div role="link" class="vcard" style="cursor:pointer" data-v="${v}"><b>2027 TOYOTA RAV4 XLE Premium</b><span>VIN ${v}</span><span>$42,024</span></div>`).join('');
   document.querySelectorAll('.vcard').forEach(c=>c.onclick=()=>go('/inventory/details?vin='+c.dataset.v))},1200);}
 else if(p==='/inventory/details'){app.innerHTML=`<h1>2027 RAV4 XLE Premium</h1><p>VIN ${q.get('vin')}</p>
   <button id="ca">Confirm Availability</button><button>Get a Trade-in Value</button>`;
   ca.onclick=()=>{const d=document.createElement('div');d.setAttribute('role','dialog');d.className='modal';d.style.display='block';
   d.innerHTML=`<h2>Confirm Availability</h2><p>*Required</p>
   <div><label>First Name *</label><input aria-label="enter First Name"></div><div><label>Last Name *</label><input aria-label="enter Last Name"></div>
   <div><label>Email *</label><input aria-label="enter Email"></div><div><label>ZIP *</label><input type="number" aria-label="enter ZIP"></div>
   <div><label>Phone</label><input aria-label="enter Phone"></div><textarea aria-label="How can we help?"></textarea>
   <label><input type="checkbox" checked> Email</label><button id="sb" disabled>Submit</button>`;
   document.body.appendChild(d);const ins=[...d.querySelectorAll('input:not([type=checkbox])')];
   const chk=()=>{sb.disabled=!(ins[0].value&&ins[1].value&&/@/.test(ins[2].value)&&ins[3].value.length===5)};
   ins.forEach(i=>i.addEventListener('input',chk));
   sb.onclick=async()=>{await fetch('/lead',{method:'POST',body:JSON.stringify(ins.map(i=>i.value))});
     d.innerHTML='<h2>Request Sent</h2><p>Thank you, your dealer will reach out with next steps.</p>'}}}
 else app.innerHTML='<h1>404 not found</h1>';}
window.onpopstate=render;render();
</script>""")
F = {
    "/": page("Naperville Toyota", """<h1>Welcome</h1><a href="/inventory?type=new">461 New Cars</a>
<a href="/used-vehicles/">193 Pre-Owned Cars</a><a href="/specials/new-vehicle/">New Car Specials</a>"""),
    "/inventory": SPA, "/inventory/search": SPA, "/inventory/details": SPA,
}

SITES = {"A": A, "B": B, "C": C, "D": D, "E": E, "F": F}


def _lookup(site: dict, path: str) -> str | None:
    if path in site:
        return site[path]
    for k, v in site.items():
        if k.endswith("*") and path.startswith(k[:-1]) and len(path) > len(k) - 1:
            return v
    return None


def make_handler(name: str):
    site = SITES[name]

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _send(self, code, body, ctype="text/html", headers=None):
            b = body.encode()
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(b)))
            for k, v in (headers or {}).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(b)

        def do_GET(self):
            path = self.path.split("?")[0]
            html = _lookup(site, path)
            if html is None:
                return self._send(404, page("404 Not Found", "<h1>Page not found</h1>"))
            self._send(200, html)

        def do_POST(self):
            n = int(self.headers.get("Content-Length") or 0)
            body = self.rfile.read(n).decode(errors="replace")
            path = self.path.split("?")[0]
            if path == "/lead-validate":
                import json
                d = json.loads(body or "{}")
                digits = "".join(c for c in d.get("phone", "") if c.isdigit())
                if len(digits) != 10 or not d.get("postal_code") or "@" not in d.get("email", ""):
                    return self._send(400, "Please enter a valid phone, email and zip.", "text/plain")
            SUBMISSIONS.append({"site": name, "path": path, "body": body})
            if path == "/eprice-submit":
                return self._send(303, "", headers={"Location": "/thank-you"})
            self._send(200, '{"ok":true}', "application/json")

    return H


def start_all(base_port: int = 8701) -> dict[str, str]:
    urls = {}
    for i, name in enumerate(SITES):
        srv = ThreadingHTTPServer(("127.0.0.1", base_port + i), make_handler(name))
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        urls[name] = f"http://127.0.0.1:{base_port + i}/"
    return urls


if __name__ == "__main__":
    import time
    for k, v in start_all().items():
        print(k, v)
    while True:
        time.sleep(3600)
