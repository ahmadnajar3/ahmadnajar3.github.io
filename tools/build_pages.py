"""Writes the HTML pages of 05_Website from one shared layout (header, site index, search, footer, mobile bar, share sheet),
so a change to the menu or the contact details is made once. Run after tools/build_site.py:
    python tools/build_pages.py
Contact details, section names and catalog links are taken from 04_Product_Data (via site-data.json), so the
pages also show them without JavaScript. Product grids, search, filters and sharing are done by assets/js/app.js.

The output depends only on site-data.json and the site's asset files, so it can be repeated anywhere:
    python tools/build_pages.py --check       rebuild in memory and list pages that differ from the files (exit 1)
    HONEY_SITE=<folder> python tools/build_pages.py [--check]   use another copy of the site (e.g. the GitHub repository)
"""
import os, sys, json, html, re, glob, datetime, hashlib, base64
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import P, load_json

SITE = P["website"]
E = html.escape

I = {  # 24px line icons (stroke = currentColor), decorative -> aria-hidden
    "search": '<circle cx="11" cy="11" r="6.5"/><path d="M20 20l-4.2-4.2"/>',
    "phone": '<path d="M6.6 3.5h2.6l1.5 4-2 1.3a11 11 0 006.5 6.5l1.3-2 4 1.5v2.6a2 2 0 01-2.2 2A16.5 16.5 0 014.6 5.7a2 2 0 012-2.2z"/>',
    "download": '<path d="M12 4v11m0 0l-4.5-4.5M12 15l4.5-4.5M5 19.5h14"/>',
    "share": '<circle cx="17.5" cy="5.5" r="2.5"/><circle cx="6.5" cy="12" r="2.5"/><circle cx="17.5" cy="18.5" r="2.5"/><path d="M8.7 10.8l6.6-4M8.7 13.2l6.6 4"/>',
    "view": '<path d="M2.5 12S6 5.5 12 5.5 21.5 12 21.5 12 18 18.5 12 18.5 2.5 12 2.5 12z"/><circle cx="12" cy="12" r="3"/>',
    "go": '<path d="M15 6l-6 6 6 6"/>',
    "back": '<path d="M9 6l6 6-6 6"/>',
    "copy": '<rect x="8.5" y="8.5" width="11" height="11" rx="2"/><path d="M15.5 8.5V6a1.5 1.5 0 00-1.5-1.5H6A1.5 1.5 0 004.5 6v8A1.5 1.5 0 006 15.5h2.5"/>',
    "chat": '<path d="M4.5 19.5l1.2-3.6A7.5 7.5 0 1112 19.5a7.6 7.6 0 01-3.9-1.1z"/>',
    "close": '<path d="M6 6l12 12M18 6L6 18"/>',
    "pin": '<path d="M12 21s-6.5-5.6-6.5-11a6.5 6.5 0 0113 0c0 5.4-6.5 11-6.5 11z"/><circle cx="12" cy="10" r="2.3"/>',
    "book": '<path d="M4.5 5.5A2 2 0 016.5 3.5h12v15h-12a2 2 0 00-2 2zM4.5 20.5v-15M8.5 7.5h6"/>',
    "link": '<path d="M10 14a4 4 0 005.7 0l3-3a4 4 0 00-5.7-5.7l-1 1M14 10a4 4 0 00-5.7 0l-3 3a4 4 0 005.7 5.7l1-1"/>',
    "check": '<path d="M5 12.5l4.2 4.2L19 7"/>',
    "prev": '<path d="M9 6l6 6-6 6"/>',
    "next": '<path d="M15 6l-6 6 6 6"/>',
    "up": '<path d="M12 19V5m0 0l-6 6m6-6l6 6"/>',
    "arrow": '<path d="M19 12H5m0 0l6-6m-6 6l6 6"/>',
    "down": '<path d="M12 5v14m0 0l-6-6m6 6l6-6"/>',
}


def icon(n, cls="icon"):
    return f'<svg class="{cls}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">{I[n]}</svg>'


MENU = [("index.html", "الرئيسية", "home"), ("products.html", "المنتجات", "products"), ("catalogs.html", "الكتالوجات", "catalogs"),
        ("about.html", "عن HONEY", "about"), ("contact.html", "تواصل معنا", "contact")]


CONTENT_DEFAULTS = {
    "hero_line1": "حلاوة تُقدَّم", "hero_em": "بدفء", "hero_line2": "وتُختار بعناية",
    "hero_lead": "شوكولا ومعجنات وحلو عربي من HONEY، معروضة بصورها الحقيقية مع رقم مرجعي لكل صنف ليسهل الطلب.",
    "hero_products": ["ARAB-001", "PAST-002", "CHOC-011"],
    "contact_lead": "اتصل بنا مباشرة، أو زر المحل في إدلب. عند الطلب اذكر الرقم المرجعي للصنف كما يظهر في الموقع والكتالوج.",
    "catalogs_lead": "اعرض الكتالوج أو نزّله أو أرسله مباشرة إلى عملائك عبر واتساب وفيسبوك.",
}


def C(D, key):
    """Editable page text (admin panel -> المحتوى), falling back to the default wording."""
    v = (D["settings"].get("content") or {}).get(key)
    return v if v not in (None, "", []) else CONTENT_DEFAULTS[key]


# ---------- safe values for attributes ----------
# Data comes from the admin panel, but a wrong value must never become a working javascript: link or a broken page.
# (/media/… = photos shown through the admin server in the page preview)
FILE_RE = re.compile(r"^(?:/media/)?[A-Za-z0-9_][A-Za-z0-9_.\-/]*(?:\?v=[A-Za-z0-9_-]+)?$")


def asset(u):
    """A file inside the site (relative path or /media/…, plain characters, no ..), escaped for an attribute; "" otherwise."""
    u = str(u or "")
    return E(u) if FILE_RE.match(u) and ".." not in u.split("/") else ""


def tel(t):
    """tel: number: + and digits only."""
    t = str(t or "")
    return t if re.fullmatch(r"\+?[0-9]{5,16}", t) else ""


def ext_url(u):
    """An outside link from the settings (map, Facebook): https only."""
    u = str(u or "").strip()
    return E(u) if re.match(r"^https://[^\s\"'<>]+$", u) else ""


def srcset(img, fmt):
    """640 / 1200 (when made) / 1600 px versions of one photo in one format, or "" if a version is missing."""
    t, w, m = (asset((img.get(k) or {}).get(fmt)) for k in ("thumb", "web", "mid"))
    return f"{t} 640w, {m + ' 1200w, ' if m else ''}{w} 1600w" if t and w else ""


def sources(img, sizes):
    return "".join(f'<source type="image/{f}" srcset="{ss}" sizes="{sizes}">' for f in ("avif", "webp") if (ss := srcset(img, f)))


def font_preload():
    """The heading font starts loading at once (WOFF2 when it exists, as the CSS prefers it)."""
    w2 = os.path.exists(os.path.join(SITE, "assets", "fonts", "amiri-700.woff2"))
    f, t = ("amiri-700.woff2", "font/woff2") if w2 else ("amiri-700.woff", "font/woff")
    return f'<link rel="preload" href="assets/fonts/{f}" as="font" type="{t}" crossorigin>'


def av(rel_path):
    """Fingerprint of a site file, added as ?v=… so browsers load the new version right after an update."""
    p = os.path.join(SITE, rel_path)
    if not os.path.exists(p):
        return "0"
    data = open(p, "rb").read()
    if rel_path.endswith((".css", ".js", ".json", ".html", ".svg")):
        # Windows line endings do not change the fingerprint: Git for Windows stores text files with \n, and the
        # same pages must give the same result on the HONEY computer and in the GitHub checks
        data = data.replace(b"\r\n", b"\n")
    return hashlib.sha1(data).hexdigest()[:8]


def words(text, start=0):
    """Wraps each word in <span class="w"> so the hero title can arrive word by word (Arabic letters stay joined
    because a word is never split). Returns (html, next_index)."""
    out = []
    for w in str(text).split():
        out.append(f'<span class="w" style="--i:{start}">{E(w)}</span>')
        start += 1
    return " ".join(out), start


def hero_title(D):
    a, i = words(C(D, "hero_line1"))
    b, i = words(C(D, "hero_em"), i)
    c, _ = words(C(D, "hero_line2"), i)
    return f'{a} <em>{b}</em><br>{c}'


def hero_ids(D, n=3):
    """The photos chosen for the home page (admin panel), with public products filling any gap."""
    have = {p["id"] for p in D["products"]}
    ids = [i for i in C(D, "hero_products") if i in have]
    for c in D["categories"]:
        if c.get("cover") and c["cover"] not in ids:
            ids.append(c["cover"])
    ids += [p["id"] for p in D["products"] if p["id"] not in ids]
    return (ids + [None] * n)[:n]


# ---------- search engines (Google): addresses, page metadata, structured data ----------
PRODUCT_PAGE = re.compile(r"^product-([A-Za-z0-9-]{1,30})\.html$")


def base_url(D):
    u = ((D["settings"].get("website") or {}).get("base_url") or "").strip()
    return u if u.endswith("/") or not u else u + "/"


def product_page(pid):
    """Each product has its own fixed page (product-ARAB-004.html) so Google can list it on its own."""
    return f"product-{pid}.html"


def absu(D, rel=""):
    b = base_url(D)
    return (b + rel) if b else rel


def verification_code(D):
    """Google Search Console «HTML tag» code; the whole <meta …> tag may be pasted, only the code is kept."""
    v = ((D["settings"].get("website") or {}).get("google_verification") or "").strip()
    m = re.search(r'content="([^"]+)"', v)
    v = m.group(1) if m else v
    return v if re.fullmatch(r"[A-Za-z0-9_-]{10,100}", v or "") else ""


def jsonld(obj):
    return '<script type="application/ld+json">' + json.dumps(obj, ensure_ascii=False).replace("</", "<\\/") + "</script>"


def business_ld(D):
    s = D["settings"]; b = s["business"]; c = s["contact"]; base = base_url(D)
    shop = (c.get("locations") or [{}])[0]
    ids = [i for i in hero_ids(D) if i]
    imgs = [absu(D, p["img"]["web"]["jpg"]) for p in D["products"] if p["id"] in ids]
    org = {"@context": "https://schema.org", "@type": "Bakery", "@id": base + "#business", "name": b["display_name"],
           "alternateName": ["HONEY", "Honey Sweets", "حلويات هني"], "description": f'{b.get("activity_ar") or ""} في {b.get("city") or ""}'.strip(),
           "url": base, "logo": absu(D, "assets/img/brand/favicon-512.png"), "image": imgs or [absu(D, "assets/img/brand/favicon-512.png")],
           "servesCuisine": ["حلويات عربية", "شوكولا", "معجنات"], "areaServed": b.get("city")}
    if c.get("phone_tel"):
        org["telephone"] = c["phone_tel"]
    if shop.get("address_ar"):
        org["address"] = {"@type": "PostalAddress", "streetAddress": shop["address_ar"], "addressLocality": b.get("city"), "addressCountry": "SY"}
    same = [v for v in ((s.get("social") or {}).get(k) for k in ("facebook", "instagram", "tiktok")) if v]
    if same:
        org["sameAs"] = same
    site = {"@context": "https://schema.org", "@type": "WebSite", "name": b["display_name"], "alternateName": ["HONEY", "حلويات هني"],
            "url": base, "inLanguage": "ar", "publisher": {"@id": base + "#business"}}
    return jsonld(org) + "\n" + jsonld(site)


def seo_head(D, path, image=None, robots=None, extra=""):
    """Canonical address, social preview picture, Search Console tag and structured data for one page."""
    out = []
    if base_url(D) and path is not None:
        url = absu(D, "" if path == "index.html" else path)
        out.append(f'<link rel="canonical" href="{E(url)}">')
        out.append(f'<meta property="og:url" content="{E(url)}">')
    img = image or next((p["img"]["web"]["jpg"] for p in D["products"] if p["id"] == hero_ids(D)[0]), None)
    if img and base_url(D):
        out.append(f'<meta property="og:image" content="{E(absu(D, img))}">')
        out.append('<meta name="twitter:card" content="summary_large_image">')
    out.append(f'<meta property="og:site_name" content="{E(D["settings"]["business"]["display_name"])}">')
    if robots:
        out.append(f'<meta name="robots" content="{robots}">')
    code = verification_code(D)
    if code:
        out.append(f'<meta name="google-site-verification" content="{E(code)}">')
    if extra:
        out.append(extra)
    return "\n".join(out)


# First page of a visit: the intro (assets/js/intro.js) is loaded and played; every other page does not even download it.
# Skipped with reduced motion; if the file has not arrived after 3.5 s the page is shown without it.
def head_script():
    return ('<script>(function(d){d.classList.add("js");try{if(!sessionStorage.getItem("honey:intro")&&'
            '!matchMedia("(prefers-reduced-motion: reduce)").matches){d.classList.add("intro");'
            'sessionStorage.setItem("honey:intro","1");var s=document.createElement("script");'
            f's.src="assets/js/intro.js?v={av("assets/js/intro.js")}";document.head.appendChild(s);'
            'setTimeout(function(){if(!window.HoneyIntro)d.classList.remove("intro")},3500)}}catch(e){}})(document.documentElement)</script>')


# Content-Security-Policy as a <meta> tag (GitHub Pages cannot send HTTP security headers). Everything the site
# uses comes from its own address; the only inline script is head_script(), allowed by its hash. Inline style=""
# attributes are used by the layout, so styles keep 'unsafe-inline' (styles cannot run code).
# file: lets the pages still work when 05_Website/index.html is opened directly from the folder.
def csp():
    h = base64.b64encode(hashlib.sha256(re.sub(r"^<script>|</script>$", "", head_script()).encode()).digest()).decode()
    return ("default-src 'self' file:; script-src 'self' file: 'sha256-" + h + "'; style-src 'self' file: 'unsafe-inline'; "
            "img-src 'self' file: data: blob:; font-src 'self' file:; connect-src 'self'; media-src 'self'; "
            "object-src 'none'; frame-src 'none'; worker-src 'none'; base-uri 'self'; form-action 'self'")


def layout(D, page, title, desc, body, current=None, js_rendered=False, seo="", body_attrs=""):
    s = D["settings"]; c = s["contact"]
    cur = current or page
    menu = "".join(f'<li style="--i:{n}"><a href="{h}"{" aria-current=\"page\"" if k == cur else ""}><span class="n" aria-hidden="true">{n + 1:02d}</span>{t}</a></li>'
                   for n, (h, t, k) in enumerate(MENU))
    sections = "".join(f'<li><a href="products.html?cat={E(x["id"])}">{E(x["name_ar"])}</a></li>' for x in D["categories"])
    index_secs = "".join(f'<li><a href="products.html?cat={E(x["id"])}">{E(x["name_ar"])}<small>{x["count"]}</small></a></li>' for x in D["categories"])
    locs = "".join(f'<li><b>{E(l["label_ar"])}</b><span>{E(l["address_ar"])}</span></li>' for l in c["locations"])
    tel_ = c.get("phone_tel"); phone = c.get("phone_display")
    phone_li = f'<li><b>هاتف المحل</b><a href="tel:{tel(tel_)}" class="ltr">{E(phone)}</a></li>' if phone and tel(tel_) else ""
    phone_li += "".join(f'<li><b>{E(x["name_ar"])}</b><a href="tel:{tel(x["phone_tel"])}" class="ltr">{E(x["phone_display"])}</a></li>'
                        for x in people(D))
    index_phone = f'<a class="index-phone" href="tel:{tel(tel_)}">{icon("phone")}<span class="ltr">{E(phone)}</span></a>' if phone and tel(tel_) else ""
    bar = (f'<nav class="actionbar glass" aria-label="إجراءات سريعة"><a class="btn btn-primary" href="tel:{tel(tel_)}" data-call>{icon("phone")} اتصل الآن</a>'
           f'<a class="btn btn-ghost" href="catalogs.html">{icon("book")} الكتالوج</a></nav>' if tel(tel_) else "")
    pages_li = "".join(f'<li><a href="{h}">{t}</a></li>' for h, t, k in MENU if k != "home")
    # pages whose content is drawn by app.js wait (briefly) for the scripts, so the photo can travel from the
    # product card to the product page during a page transition (Chrome/Edge; other browsers ignore this)
    expect = '\n<link rel="expect" href="#scripts-ready" blocking="render">' if js_rendered else ""
    return f"""<!doctype html>
<html lang="ar" dir="rtl">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<meta http-equiv="Content-Security-Policy" content="{csp()}">
<meta name="referrer" content="strict-origin-when-cross-origin">
<title>{E(title)}</title>
<meta name="description" content="{E(desc)}">
<meta name="theme-color" content="#3B2218">
<meta name="color-scheme" content="light">
<meta property="og:title" content="{E(title)}">
<meta property="og:description" content="{E(desc)}">
<meta property="og:type" content="website">
<meta property="og:locale" content="ar_SY">
{seo}
<link rel="icon" type="image/png" sizes="32x32" href="assets/img/brand/favicon-32.png">
<link rel="apple-touch-icon" href="assets/img/brand/favicon-180.png">
{font_preload()}
<link rel="stylesheet" href="assets/css/tokens.css?v={av("assets/css/tokens.css")}">
<link rel="stylesheet" href="assets/css/motion.css?v={av("assets/css/motion.css")}">
<link rel="stylesheet" href="assets/css/site.css?v={av("assets/css/site.css")}">{expect}
{head_script()}
</head>
<body data-page="{page}"{body_attrs}>
<a class="skip" href="#main">تخطَّ إلى المحتوى</a>
<header class="site-header">
  <span class="nav-glass" aria-hidden="true"></span>
  <span class="progress" aria-hidden="true"></span>
  <div class="wrap nav">
    <a class="brand" href="index.html" aria-label="HONEY — الصفحة الرئيسية">
      <img class="logo-dark" src="assets/img/brand/honey-logo-horizontal.svg" alt="HONEY" width="250" height="78">
      <img class="logo-light" src="assets/img/brand/honey-logo-horizontal-reversed.svg" alt="" width="250" height="78" aria-hidden="true">
    </a>
    <nav class="site-index" id="site-index" aria-label="القائمة الرئيسية">
      <ul class="menu" id="menu">{menu}</ul>
      <div class="index-extra">
        <p class="index-label">الأقسام</p>
        <ul class="index-secs">{index_secs}</ul>
        {index_phone}
      </div>
    </nav>
    <div class="nav-actions">
      <button class="icon-btn" type="button" data-search-open aria-label="بحث عن منتج" aria-controls="search-layer" aria-expanded="false">{icon("search")}</button>
      <button class="icon-btn menu-btn" type="button" aria-expanded="false" aria-controls="site-index" aria-label="القائمة"><span></span></button>
    </div>
  </div>
</header>
<div class="search-layer" id="search-layer" hidden>
  <div class="search-backdrop" data-search-close></div>
  <div class="search-panel" role="dialog" aria-modal="true" aria-label="بحث في المنتجات">
    <div class="wrap">
      <p class="search-kicker">ابحث في مجموعات HONEY</p>
      <form class="search-row" action="products.html" role="search">
        <label class="search-field"><span class="sr-only">اسم الصنف أو رقمه المرجعي</span>{icon("search")}
          <input id="sq" name="q" type="search" autocomplete="off" enterkeyhint="search" placeholder="اسم الصنف أو رقمه، مثل: معمول أو ARAB-004"></label>
        <button class="icon-btn" type="button" data-search-close aria-label="إغلاق البحث">{icon("close")}</button>
      </form>
      <ul class="search-results" id="search-results" aria-live="polite"></ul>
      <p class="search-hint" id="search-hint">اكتب اسم صنف أو رقمه المرجعي. اضغط Enter لعرض كل النتائج.</p>
    </div>
  </div>
</div>
<main id="main">
{body}
</main>
<footer class="site-footer" data-tone="dark">
  <div class="wrap ft-hero">
    <p class="ft-line">{E(s["website"]["tagline_ar"])}.</p>
    <img class="logo" src="assets/img/brand/honey-logo-reversed.svg" alt="HONEY" width="150" height="85" loading="lazy">
  </div>
  <div class="wrap top">
    <div><h2 class="ft-h">الأقسام</h2><ul>{sections}</ul></div>
    <div><h2 class="ft-h">الموقع</h2><ul>{pages_li}</ul></div>
    <div class="ft-contact-col"><h2 class="ft-h">تواصل معنا</h2><ul class="ft-contact">{phone_li}{locs}</ul></div>
  </div>
  <div class="wrap bottom"><span>© <span data-year>2026</span> {E(s["business"]["display_name"])}. جميع الحقوق محفوظة.</span>
    <nav class="legal" aria-label="الصفحات القانونية"><a href="privacy.html">سياسة الخصوصية</a><a href="terms.html">شروط الاستخدام</a></nav>
    <span class="latin">Chocolate · Pastries · Arabic Sweets</span></div>
</footer>
<button class="to-top glass" type="button" aria-label="العودة إلى أعلى الصفحة" hidden>{icon("up")}</button>
{bar}
<div class="sheet" id="share-sheet" aria-hidden="true">
  <div class="backdrop" data-sheet-close></div>
  <div class="panel" role="dialog" aria-modal="true" aria-labelledby="share-title">
    <span class="grab" aria-hidden="true"></span>
    <button class="icon-btn close" type="button" data-sheet-close aria-label="إغلاق">{icon("close")}</button>
    <h2 id="share-title">مشاركة</h2>
    <label><span class="sr-only">نص الرسالة</span><textarea class="msg" id="share-msg" rows="4"></textarea></label>
    <div class="opts">
      <button class="btn btn-primary" type="button" data-share-native>{icon("share")} مشاركة</button>
      <a class="btn btn-ghost" id="share-wa" href="#" target="_blank" rel="noopener">{icon("chat")} إرسال عبر واتساب</a>
      <button class="btn btn-ghost" type="button" data-share-copy>{icon("copy")} نسخ الرسالة</button>
    </div>
    <p class="note" id="share-note" hidden></p>
  </div>
</div>
<div class="toast" id="toast" role="status" aria-live="polite"></div>
<noscript><div class="noscript">البحث وعرض المنتجات يحتاجان إلى تفعيل JavaScript في المتصفح. الكتالوجات متاحة من صفحة «الكتالوجات».</div></noscript>
<script src="assets/data/site-data.js?v={av("assets/data/site-data.js")}"></script>
<script src="assets/js/motion.js?v={av("assets/js/motion.js")}"></script>
<script src="assets/js/app.js?v={av("assets/js/app.js")}"></script>
<span id="scripts-ready" hidden></span>
</body>
</html>
"""


def people(D):
    """Extra contact numbers (contact.people in site_settings.json): name, optional role, phone."""
    return [x for x in (D["settings"]["contact"].get("people") or []) if x.get("name_ar") and x.get("phone_tel") and x.get("phone_display")]


def people_cards(D):
    return "".join(f"""<article class="place" data-reveal><span class="tag">{E(x.get("role_ar") or "رقم تواصل")}</span><h3>{E(x["name_ar"])}</h3>
      <a class="phone-big dark-ink" href="tel:{tel(x["phone_tel"])}">{E(x["phone_display"])}</a>
      <div class="actions"><a class="btn btn-primary btn-sm" href="tel:{tel(x["phone_tel"])}">{icon("phone")} اتصال</a>
      <button class="btn btn-ghost btn-sm" type="button" data-copy="{E(x["phone_display"])}">{icon("copy")} نسخ الرقم</button></div></article>""" for x in people(D))


def places(D, with_phone=True):
    c = D["settings"]["contact"]; out = []
    for n, l in enumerate(c["locations"]):
        btn = (f'<div class="actions"><a class="btn btn-ghost btn-sm" href="{ext_url(l["map_url"])}" target="_blank" rel="noopener">{icon("pin")} الاتجاهات</a></div>'
               if ext_url(l.get("map_url")) else "")
        out.append(f'<article class="place" data-reveal><span class="tag"><span class="latin">{n + 1:02d}</span> {E(l["label_ar"])}</span>'
                   f'<h3>{E(l["name_ar"])}</h3><p>{icon("pin")}<span>{E(l["address_ar"])}</span></p>{btn}</article>')
    if with_phone and c.get("phone_tel"):
        out.append(f"""<article class="place dark" data-tone="dark" data-reveal><span class="tag">هاتف المحل</span><h3>للطلبات والاستفسار</h3>
      <a class="phone-big" href="tel:{tel(c["phone_tel"])}">{E(c["phone_display"])}</a>
      <div class="actions"><a class="btn btn-gold btn-sm" href="tel:{tel(c["phone_tel"])}">{icon("phone")} اتصل الآن</a>
      <button class="btn btn-ghost btn-sm" type="button" data-copy="{E(c["phone_display"])}">{icon("copy")} نسخ الرقم</button></div></article>""")
    return "".join(out)


def vurl(k, key="href"):
    """Catalog file address with its fingerprint (escaped; "" when the path is not a plain site file)."""
    return asset(k[key] + (f"?v={k['v']}" if k.get("v") else "")) if k.get(key) else ""


def cover_img(k, attrs):
    if k.get("cover"):
        return f'<span class="book"><img src="{vurl(k, "cover")}" alt="غلاف {E(k["title"])}" width="440" height="830" {attrs}></span>'
    return (f'<span class="book book-empty"><img src="assets/img/brand/honey-logo-reversed.svg" alt="{E(k["title"])}" width="150" height="85"></span>')


def catalog_buttons(k, share_label="مشاركة"):
    u = vurl(k)     # ?v=… makes phones and GitHub show the new file at once instead of a cached old one
    return (f'<a class="btn btn-primary" href="{u}" target="_blank" rel="noopener">{icon("view")} عرض</a>'
            f'<a class="btn btn-ghost" href="{u}" download="{E(k["file_name"])}">{icon("download")} تنزيل PDF</a>'
            f'<button class="btn btn-ghost" type="button" data-share-catalog="{E(k["id"])}">{icon("share")} {share_label}</button>')


def pic(D, pid, sizes="100vw", eager=False, size="web"):
    p = next((x for x in D["products"] if x["id"] == pid), None)
    if not p:
        return ""
    t, w = p["img"]["thumb"], p["img"]["web"]
    load = 'fetchpriority="high"' if eager else 'loading="lazy"'
    src = asset(w["jpg"] if size == "web" else t["jpg"])
    return (f'<picture>{sources(p["img"], sizes)}'
            f'<img src="{src}" alt="{E(p["name"])}" width="1600" height="1200" {load} decoding="async"></picture>')


def page_head(over, title, lead="", extra="", tid="", lid="", cls=""):
    """Dark editorial page opening shared by the inner pages."""
    t_id = f' id="{tid}"' if tid else ""
    l_id = f' id="{lid}"' if lid else ""
    lead_html = f'<p class="lead"{l_id}>{lead}</p>' if (lead or lid) else ""
    return f"""<section class="page-head {cls}" data-tone="dark"><span class="ph-glow" aria-hidden="true"></span>
<div class="wrap ph-grid"><div class="ph-copy"><span class="overline">{over}</span><h1 class="h-page"{t_id}>{title}</h1>{lead_html}</div>{extra}</div></section>"""


def marquee(D):
    words_ = [c["name_ar"] for c in D["categories"]] + ["HONEY"]
    latin = [c["name_en"] for c in D["categories"] if c.get("name_en")]
    row = "".join(f'<span>{E(w)}</span><i aria-hidden="true">✦</i>' for w in words_)
    row += "".join(f'<span class="latin">{E(w)}</span><i aria-hidden="true">✦</i>' for w in latin)
    return f'<div class="marquee" aria-hidden="true"><div class="track">{row * 3}</div></div>'


def home(D):
    s = D["settings"]; n = len(D["products"]); main_cat = next((k for k in D["catalogs"] if k["main"]), None)
    ids = hero_ids(D)
    cats = "".join(f"""<a class="cat" href="products.html?cat={E(c["id"])}" data-reveal>
      <div class="cat-media">{pic(D, c["cover"], "(max-width: 900px) 100vw, 58vw")}</div>
      <div class="body"><span class="idx"><span class="latin">{i + 1:02d}</span>{f' · <span class="latin">{E(c["name_en"])}</span>' if c.get("name_en") else ""}</span>
      <h3>{E(c["name_ar"])}</h3><p>{E(c["description"])}</p>
      <span class="go"><b>{c["count"]}</b> صنفاً <span class="go-line" aria-hidden="true"></span> تصفّح القسم {icon("arrow", "icon go")}</span></div></a>""" for i, c in enumerate(D["categories"]))
    band = ""
    if main_cat:
        band = f"""<section class="band-wrap" data-tone="dark"><div class="wrap"><div class="band" data-reveal>
      <div class="cv">{cover_img(main_cat, 'loading="lazy"')}</div>
      <div class="band-copy"><span class="overline">الكتالوج الإلكتروني</span><h2 class="h-section">كل مجموعات HONEY في ملف واحد</h2>
      <p>{main_cat["pages"]} صفحة بتصميم يناسب شاشة الهاتف، مع رقم مرجعي لكل صنف، جاهز للإرسال عبر واتساب وفيسبوك.</p>
      <div class="actions">{catalog_buttons(main_cat).replace("btn btn-primary", "btn btn-gold")}</div></div></div></div></section>"""
    cat_names = "، ".join(c["name_ar"] for c in D["categories"])
    body = f"""<section class="hero" data-tone="dark">
  <div class="hero-bg" aria-hidden="true"><span class="glow"></span><span class="glow g2"></span><span class="grain"></span></div>
  <div class="wrap hero-grid">
    <div class="hero-copy">
      <span class="overline">{E(s["business"]["display_name"])} · {E(s["business"]["city"])}</span>
      <h1 class="h-display">{hero_title(D)}</h1>
      <p class="lead">{E(C(D, "hero_lead"))}</p>
      <div class="actions">
        <a class="btn btn-gold" href="products.html">استكشف المنتجات {icon("go", "icon go")}</a>
        <a class="btn btn-ghost" href="catalogs.html">{icon("book")} الكتالوج الإلكتروني</a>
      </div>
    </div>
    <div class="hero-art" aria-hidden="true">
      <span class="ring"></span><span class="ring r2"></span>
      <figure class="a"><span class="frame">{pic(D, ids[0], "(max-width: 900px) 86vw, 44vw", eager=True)}</span></figure>
      <figure class="b"><span class="frame">{pic(D, ids[1], "(max-width: 900px) 40vw, 20vw", size="thumb")}</span></figure>
      <figure class="c"><span class="frame">{pic(D, ids[2], "(max-width: 900px) 32vw, 15vw", size="thumb")}</span></figure>
    </div>
  </div>
  <a class="scroll-cue" href="#collections"><span>اكتشف المجموعات</span><span class="cue-line" aria-hidden="true"></span></a>
</section>
{marquee(D)}
<section class="section collections" id="collections"><div class="wrap">
  <header class="chapter-head"><span class="overline"><span class="latin">01</span> الأقسام</span>
    <h2 class="h-section" data-reveal="mask">مجموعات HONEY</h2>
    <p class="chapter-lead" data-reveal>{len(D["categories"])} مجموعات تُعرض كل منها بصورها الحقيقية: {E(cat_names)}.</p></header>
  <div class="cats">{cats}</div>
</div></section>
<section class="manifesto" aria-label="أرقام سريعة"><div class="wrap">
  <p class="statement" data-reveal>كل صنف يُعرض بصورته الحقيقية، <em>ورقم مرجعي ثابت</em> يجعل الطلب واضحاً من أول مرة.</p>
  <ul class="facts">
    <li data-reveal><b data-count="{n}">{n}</b><span>صنفاً معروضاً</span></li>
    <li data-reveal><b data-count="{len(D["categories"])}">{len(D["categories"])}</b><span>أقسام: {E(cat_names)}</span></li>
    <li data-reveal><b data-count="{len(D["catalogs"])}">{len(D["catalogs"])}</b><span>كتالوجات PDF للمشاركة</span></li>
  </ul>
</div></section>
<section class="section lookbook"><div class="wrap">
  <header class="chapter-head row"><div><span class="overline"><span class="latin">02</span> من كل قسم</span><h2 class="h-section" data-reveal="mask">مختارات HONEY</h2></div>
    <div class="strip-ctrl"><button class="icon-btn" type="button" data-strip="prev" aria-label="الأصناف السابقة">{icon("back")}</button>
      <button class="icon-btn" type="button" data-strip="next" aria-label="الأصناف التالية">{icon("go")}</button>
      <a class="link-more" href="products.html">كل المنتجات</a></div></header>
</div>
  <div class="strip" id="featured" data-reveal tabindex="0" aria-label="مختارات من كل قسم"></div>
  <div class="wrap"><span class="strip-progress" aria-hidden="true"><span></span></span></div>
</section>
{band}
<section class="section visit-sec"><div class="wrap">
  <header class="chapter-head row"><div><span class="overline"><span class="latin">03</span> زورونا</span><h2 class="h-section" data-reveal="mask">المحل والمعمل</h2></div><a class="link-more" href="contact.html">كل بيانات التواصل</a></header>
  <div class="visit">{places(D)}</div>
</div></section>"""
    return layout(D, "home", f"حلويات HONEY في {s['business']['city']} — شوكولا ومعجنات وحلو عربي",
                  f"حلويات HONEY في {s['business']['city']}: {n} صنفاً من الشوكولا والمعجنات والحلو العربي بصورها الحقيقية، مع كتالوج PDF للمشاركة وهاتف للطلب.",
                  body, seo=seo_head(D, "index.html", extra=business_ld(D)))


def products(D):
    n = len(D["products"])
    extra = f'<div class="ph-stat"><b class="latin" id="list-n">{n}</b><span>صنفاً في {len(D["categories"])} أقسام</span></div>'
    body = page_head("المنتجات", "جميع منتجات HONEY", "ابحث باسم الصنف أو برقمه المرجعي، واختر القسم الذي تريده.",
                     extra, tid="list-title", lid="list-lead") + f"""
<section class="listing"><div class="wrap">
  <div class="toolbar">
    <label class="search" role="search"><span class="sr-only">ابحث عن منتج</span>{icon("search")}
      <input id="q" type="search" autocomplete="off" enterkeyhint="search" placeholder="ابحث باسم الصنف أو رقمه">
      <button class="clear" type="button" aria-label="مسح البحث">{icon("close")}</button></label>
    <label class="sort"><span class="sr-only">الترتيب</span>
      <select id="sort"><option value="default">الترتيب الافتراضي</option><option value="az">أبجدياً (أ ← ي)</option><option value="za">أبجدياً (ي ← أ)</option></select></label>
    <div class="chips" id="chips" role="group" aria-label="الأقسام"></div>
  </div>
  <div class="result-line"><span id="count" aria-live="polite"></span><span id="cat-actions"></span></div>
  <div class="grid products" id="grid"></div>
  <div class="empty" id="empty" hidden><span class="empty-mark latin" aria-hidden="true">—</span><h3>لا توجد نتائج مطابقة</h3><p class="muted">جرّب كلمة أخرى أو اعرض جميع الأقسام.</p>
    <button class="btn btn-primary" id="reset" type="button">عرض كل المنتجات</button></div>
</div></section>"""
    return layout(D, "products", "المنتجات — حلويات HONEY", "منتجات HONEY: شوكولا ومعجنات وحلو عربي، مع البحث والتصفية حسب القسم.", body,
                  js_rendered=True, seo=seo_head(D, "products.html") + "\n" + product_list_ld(D))


def product_list_ld(D):
    """The products page as an ordered list of the product pages (helps Google find all of them)."""
    items = [{"@type": "ListItem", "position": n + 1, "url": absu(D, product_page(p["id"])), "name": p["name"]}
             for n, p in enumerate(D["products"])]
    return jsonld({"@context": "https://schema.org", "@type": "ItemList", "name": "منتجات حلويات HONEY", "itemListElement": items}) if base_url(D) else ""


def product_prerender(D, p):
    """Readable HTML of one product, written into its fixed page for search engines and visitors without
    JavaScript. app.js draws the full interactive version over it before the first paint."""
    cat = next((c for c in D["categories"] if c["id"] == p["category"]), {"name_ar": "", "id": p["category"]})
    F = p.get("fields") or {}
    desc = "".join(f"<p>{E(x)}</p>" for x in (F.get("description_ar") or "").split("\n") if x.strip())
    details = "".join(f"<p>{E(x)}</p>" for x in (F.get("details_ar") or "").split("\n") if x.strip())
    w = p["img"]["web"]
    tel_ = tel(D["settings"]["contact"].get("phone_tel"))
    return f"""<nav class="crumbs" aria-label="مسار التنقل"><a href="index.html">الرئيسية</a><span class="sep" aria-hidden="true">/</span>
<a href="products.html?cat={E(cat["id"])}">{E(cat["name_ar"])}</a><span class="sep" aria-hidden="true">/</span><span aria-current="page">{E(p["name"])}</span></nav>
<div class="detail"><div class="media"><div class="zoom"><picture>{sources(p["img"], "(max-width: 900px) 100vw, 58vw")}
<img src="{asset(w["jpg"])}" alt="{E(p["name"])} — حلويات HONEY" width="1600" height="1200" fetchpriority="high"></picture></div></div>
<div class="info"><span class="overline">{E(cat["name_ar"])}</span><h1>{E(p["name"])}</h1>
<div class="refbox">الرقم المرجعي <b>{E(p["id"])}</b></div>{f'<div class="desc lead">{desc}</div>' if desc else ""}{f'<div class="desc">{details}</div>' if details else ""}
<dl class="specs"><div><dt>القسم</dt><dd><a href="products.html?cat={E(cat["id"])}">{E(cat["name_ar"])}</a></dd></div><div><dt>الرقم المرجعي</dt><dd>{E(p["id"])}</dd></div></dl>
{f'<div class="actions"><a class="btn btn-primary" href="tel:{tel_}">{icon("phone")} اتصل للطلب</a></div>' if tel_ else ""}</div></div>"""


def product(D, p=None):
    """product.html (any product by ?id=…, kept for old shared links) or, with p, the fixed page of one product."""
    inner = product_prerender(D, p) if p else '<div class="empty" style="margin:3rem 0"><h3>جارٍ تحميل المنتج…</h3></div>'
    body = f"""<section class="stage" data-tone="dark"><span class="ph-glow" aria-hidden="true"></span><div class="wrap" id="product">{inner}</div></section>
<section class="section tight" id="related-wrap"><div class="wrap">
  <header class="chapter-head row"><div><span class="overline">من القسم نفسه</span><h2 class="h-section" data-reveal="mask">أصناف قريبة</h2></div><a class="link-more" id="related-more" href="products.html">كل الأصناف</a></header>
  <div class="grid related" id="related"></div>
</div></section>
<div class="lightbox" id="lightbox" role="dialog" aria-modal="true" aria-label="الصورة مكبّرة">
  <button class="lb-close glass-dark" type="button" aria-label="إغلاق">{icon("close")}</button>
  <button class="lb-prev glass-dark" type="button" aria-label="الصورة السابقة" hidden>{icon("prev")}</button>
  <button class="lb-next glass-dark" type="button" aria-label="الصورة التالية" hidden>{icon("next")}</button>
  <div class="lb-stage"><img alt=""></div><figcaption></figcaption><p class="lb-tip">اضغط على الصورة للتكبير، واسحب لاستكشاف التفاصيل</p></div>"""
    if not p:
        # the fixed pages are the ones Google should list; this page only serves old ?id= links
        return layout(D, "product", "منتج — حلويات HONEY", "تفاصيل صنف من منتجات HONEY مع رقمه المرجعي.", body, current="products",
                      js_rendered=True, seo=seo_head(D, None, robots="noindex, follow"))
    s = D["settings"]; city = s["business"].get("city") or ""
    cat = next((c for c in D["categories"] if c["id"] == p["category"]), {"name_ar": "", "id": p["category"]})
    F = p.get("fields") or {}
    lead = (F.get("description_ar") or "").replace("\n", " ").strip()
    phone = s["contact"].get("phone_display")
    desc = (lead[:120] + " — " if lead else f"{p['name']} من قسم {cat['name_ar']} في حلويات HONEY في {city}. ") + \
           f"الرقم المرجعي {p['id']}، بصورة حقيقية للمنتج." + (f" للطلب: {phone}" if phone else "")
    crumbs = jsonld({"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
        {"@type": "ListItem", "position": 1, "name": "الرئيسية", "item": absu(D)},
        {"@type": "ListItem", "position": 2, "name": cat["name_ar"], "item": absu(D, f"products.html?cat={cat['id']}")},
        {"@type": "ListItem", "position": 3, "name": p["name"], "item": absu(D, product_page(p["id"]))}]}) if base_url(D) else ""
    return layout(D, "product", f"{p['name']} — {cat['name_ar']} | حلويات HONEY {city}", desc, body, current="products", js_rendered=True,
                  seo=seo_head(D, product_page(p["id"]), image=p["img"]["web"]["jpg"], extra=crumbs),
                  body_attrs=f' data-product="{E(p["id"])}"')


def catalogs(D):
    main_cat = next((k for k in D["catalogs"] if k["main"]), None)
    main = ""
    if main_cat:
        main = f"""<div class="cat-main" data-reveal>
    <div class="cv">{cover_img(main_cat, 'fetchpriority="high"')}</div>
    <div class="cm-copy"><span class="overline">الكتالوج الشامل</span><h2 class="h-section">{E(main_cat["title"])}</h2>
      <p class="lead">ملف واحد يضم كل الأقسام بصفحات طويلة تناسب شاشة الهاتف، مع فهرس قابل للنقر ورقم مرجعي لكل صنف.</p>
      <ul class="specs-row"><li><b class="latin">{main_cat["pages"]}</b>صفحة</li><li><b class="latin">{main_cat["products"]}</b>صنفاً</li><li><b class="latin">{main_cat["mb"]}</b>ميغابايت</li><li><b class="latin">PDF</b>صيغة</li></ul>
      <div class="actions">{catalog_buttons(main_cat, "مشاركة الكتالوج").replace("btn btn-primary", "btn btn-gold")}</div></div></div>"""
    items = "".join(f"""<article class="cat-item" data-reveal>
      <div class="cv">{cover_img(k, 'loading="lazy"')}</div>
      <div class="bd"><span class="idx latin">{n + 1:02d}</span><h3>{E(k["title"])}</h3><div class="meta">{k["products"]} صنفاً · {k["pages"]} صفحة · {k["mb"]} م.ب</div>
      <div class="actions">{catalog_buttons(k).replace("btn btn-", "btn btn-sm btn-")}</div></div></article>"""
                    for n, k in enumerate(x for x in D["catalogs"] if not x["main"]))
    msg = D["settings"]["share"]["message_ar"]
    body = page_head("الكتالوجات", "كتالوجات HONEY الإلكترونية", E(C(D, "catalogs_lead")), cls="tall") + f"""
<section class="cat-stage" data-tone="dark"><div class="wrap">{main}</div></section>
<section class="section"><div class="wrap">
  <div class="notice" id="local-note" hidden><b>معاينة محلية:</b> روابط المشاركة تعمل لدى العملاء بعد نشر الموقع على الإنترنت فقط. حتى ذلك الحين أرسل ملف PDF نفسه عبر زر «مشاركة» أو من مجلد <span class="ltr">07_Digital_Catalogs</span> في المشروع.</div>
  <header class="chapter-head"><span class="overline">لكل قسم ملفه</span><h2 class="h-section" data-reveal="mask">كتالوج لكل قسم</h2></header>
  <div class="cat-list">{items}</div>
  <div class="ready" data-reveal>
    <div><span class="overline">رسالة جاهزة</span><h2 class="h-sub">انسخها والصقها في واتساب أو فيسبوك</h2>
    <p class="muted">أو اضغط «مشاركة» لإرسالها مع الرابط مباشرة.</p></div>
    <div><label><span class="sr-only">نص الرسالة</span><textarea class="msg" id="ready-msg" rows="3">{E(msg)}</textarea></label>
    <div class="actions">{f'<button class="btn btn-primary btn-sm" type="button" data-share-catalog="{E(main_cat["id"])}">{icon("share")} مشاركة مع الرابط</button>' if main_cat else ""}
      <button class="btn btn-ghost btn-sm" type="button" data-copy-from="ready-msg">{icon("copy")} نسخ الرسالة والرابط</button></div></div>
  </div>
</div></section>"""
    return layout(D, "catalogs", "الكتالوجات — حلويات HONEY", "كتالوج HONEY الإلكتروني بصيغة PDF: الشوكولا والمعجنات والحلو العربي، للعرض والتنزيل والمشاركة.", body,
                  seo=seo_head(D, "catalogs.html"))


def contact(D):
    s = D["settings"]; fb = ext_url(s["social"].get("facebook")); c = s["contact"]
    fb_card = (f'<article class="place" data-reveal><span class="tag">فيسبوك</span><h3>{E(s["social"].get("facebook_page_name") or "صفحة فيسبوك")}</h3>'
               f'<div class="actions"><a class="btn btn-ghost btn-sm" href="{fb}" target="_blank" rel="noopener">{icon("link")} زيارة الصفحة</a></div></article>') if fb else ""
    extra = (f'<a class="ph-phone" href="tel:{tel(c["phone_tel"])}"><span>للطلبات</span><b class="ltr">{E(c["phone_display"])}</b></a>' if c.get("phone_tel") else "")
    body = page_head("تواصل معنا", "للطلبات والاستفسارات", E(C(D, "contact_lead")), extra) + f"""
<section class="section"><div class="wrap">
  <div class="visit">{places(D)}{fb_card}</div>
  {f"""<header class="chapter-head people-head"><span class="overline">أرقام أخرى</span><h2 class="h-sub" data-reveal="mask">للتواصل المباشر</h2></header>
  <div class="visit people">{people_cards(D)}</div>""" if people(D) else ""}
  <p class="foot-note" data-reveal>المعمل في كفر جالس مكان الإنتاج، والمحل في إدلب لاستقبال الزبائن.</p>
</div></section>"""
    return layout(D, "contact", "تواصل معنا — حلويات HONEY", "هاتف حلويات HONEY وعنوان المحل في إدلب والمعمل في كفر جالس.", body,
                  seo=seo_head(D, "contact.html", extra=business_ld(D)))


def about(D):
    s = D["settings"]; n = len(D["products"])
    about_txt = s["business"].get("about_ar") or (f"حلويات HONEY في {s['business']['city']} تقدّم الشوكولا والمعجنات والحلو العربي، "
                                                 "وتعرض أصنافها بصور حقيقية ورقم مرجعي واضح لكل صنف ليسهل الطلب على الزبائن والتجار.")
    side = next((p["id"] for p in D["products"] if p["id"] == "ARAB-004"), hero_ids(D)[0])
    second = hero_ids(D)[1]
    body = page_head("عن HONEY", "الدفء في كل قطعة", cls="tall") + f"""
<section class="section about"><div class="wrap split">
  <div class="about-copy">
    <p class="statement sm" id="about-text" data-reveal>{E(about_txt)}</p>
    <ol class="values">
      <li data-reveal><span class="num latin">01</span><div><b>{len(D["categories"])} أقسام</b><span>{E("، ".join(c["name_ar"] for c in D["categories"]))} — {n} صنفاً معروضاً حتى الآن.</span></div></li>
      <li data-reveal><span class="num latin">02</span><div><b>صور حقيقية</b><span>كل صورة في الموقع والكتالوج هي للمنتج نفسه؛ نحسّن الإضاءة والخلفية فقط دون تغيير شكل المنتج.</span></div></li>
      <li data-reveal><span class="num latin">03</span><div><b>طلب واضح</b><span>رقم مرجعي ثابت لكل صنف يظهر في الموقع والكتالوج.</span></div></li>
    </ol>
    <p class="actions"><a class="btn btn-primary" href="products.html">تصفّح المنتجات {icon("go", "icon go")}</a><a class="btn btn-ghost" href="contact.html">{icon("phone")} تواصل معنا</a></p>
  </div>
  <div class="about-art">
    <figure class="f1" data-reveal="photo">{pic(D, side, "(max-width: 860px) 100vw, 46vw")}</figure>
    <figure class="f2" data-reveal="photo">{pic(D, second, "(max-width: 860px) 50vw, 22vw", size="thumb")}</figure>
  </div>
</div></section>"""
    return layout(D, "about", "عن HONEY — حلويات HONEY", "تعرّف على حلويات HONEY: شوكولا ومعجنات وحلو عربي.", body, seo=seo_head(D, "about.html"))


def notfound(D):
    body = f"""<section class="page-head lost" data-tone="dark"><span class="ph-glow" aria-hidden="true"></span><div class="wrap">
<span class="lost-n latin" aria-hidden="true">404</span><span class="overline">الصفحة غير موجودة</span><h1 class="h-page">ربما تغيّر الرابط</h1>
<p class="lead">يمكنك البحث عن الصنف أو العودة إلى الرئيسية.</p>
<p class="actions"><a class="btn btn-gold" href="index.html">العودة إلى الرئيسية</a><a class="btn btn-ghost" href="products.html">كل المنتجات</a>
<button class="btn btn-ghost" type="button" data-search-open aria-controls="search-layer" aria-expanded="false">{icon("search")} بحث</button></p></div></section>"""
    return layout(D, "404", "الصفحة غير موجودة — حلويات HONEY", "الصفحة غير موجودة.", body, seo=seo_head(D, None, robots="noindex"))


PAGES = {"index.html": home, "products.html": products, "product.html": product, "catalogs.html": catalogs,
         "contact.html": contact, "about.html": about, "404.html": notfound}



# ---------- legal pages (privacy, terms) ----------
# Change the date whenever the text of these pages changes.
LEGAL_UPDATED = "28 تشرين الثاني 2026"


def privacy_contact(D):
    """Who answers privacy questions: the person whose role mentions the website, otherwise the shop phone."""
    c = D["settings"]["contact"]
    x = next((x for x in people(D) if "الموقع" in (x.get("role_ar") or "")), None)
    if x:
        return f'{E(x["name_ar"])} على الرقم <a class="ltr" href="tel:{tel(x["phone_tel"])}">{E(x["phone_display"])}</a>'
    if c.get("phone_tel"):
        return f'هاتف المحل <a class="ltr" href="tel:{tel(c["phone_tel"])}">{E(c["phone_display"])}</a>'
    return "بيانات التواصل في صفحة «تواصل معنا»"


def legal_page(D, page, over, title, lead, sections, desc):
    toc = "".join(f'<li><a href="#{sid}">{E(h)}</a></li>' for sid, h, _ in sections)
    body_html = "".join(f'<section class="legal-sec" id="{sid}"><h2>{E(h)}</h2>{content}</section>' for sid, h, content in sections)
    body = page_head(over, title, lead) + f"""
<section class="section legal-page"><div class="wrap legal-grid">
  <aside class="legal-toc" aria-label="محتويات الصفحة"><p class="legal-date">آخر تحديث: {LEGAL_UPDATED}</p><ol>{toc}</ol></aside>
  <article class="legal-body">{body_html}</article>
</div></section>"""
    return layout(D, page, f"{title} — حلويات HONEY", desc, body, seo=seo_head(D, f"{page}.html"))


def privacy(D):
    contact = privacy_contact(D)
    sections = [
        ("summary", "باختصار", """<p>موقع HONEY كتالوج لعرض منتجاتنا فقط: لا يوجد فيه تسجيل حساب، ولا نماذج لإدخال بياناتك، ولا بيع أو دفع إلكتروني.
<b>نحن لا نجمع أي بيانات شخصية عنك عبر الموقع</b>، ولا نستخدم أدوات تحليل الزوار أو الإعلانات أو التتبّع.</p>"""),
        ("collect", "ما الذي نجمعه", """<ul>
<li><b>لا شيء من خلال الموقع نفسه:</b> لا اسم، ولا رقم هاتف، ولا بريد إلكتروني، ولا موقع جغرافي.</li>
<li><b>لا أدوات خارجية:</b> لا يحمّل الموقع أي مكتبة أو خط أو أداة من خوادم شركات أخرى؛ كل ملفاته (الخطوط والصور والبرمجة) مستضافة مع الموقع نفسه.</li>
<li><b>خانة البحث:</b> ما تكتبه فيها يُستخدم داخل متصفحك فقط لعرض النتائج، ولا يُرسل إلى أي خادم.</li>
</ul>"""),
        ("hosting", "الاستضافة", """<p>الموقع مستضاف على خدمة GitHub Pages التابعة لشركة GitHub. تذكر GitHub أنها تسجّل عنوان IP لكل زائر وتحتفظ به لأغراض الأمان.
هذا يتم من جهة الاستضافة وليس من جهتنا، ولا نطّلع عليه. التفاصيل في
<a href="https://docs.github.com/en/site-policy/privacy-policies/github-general-privacy-statement" target="_blank" rel="noopener">بيان الخصوصية لدى GitHub</a>.</p>"""),
        ("cookies", "الكوكيز والتخزين في المتصفح", """<p><b>لا يستخدم الموقع أي كوكيز (Cookies).</b> لذلك لا نعرض نافذة لطلب الموافقة عليها.</p>
<p>يستخدم الموقع «تخزين الجلسة» في متصفحك (Session Storage) لثلاثة أمور تقنية فقط، ويُمسح تلقائياً عند إغلاق المتصفح، ولا يُرسل إلى أي جهة:</p>
<table class="legal-table"><thead><tr><th>الاسم</th><th>الغرض</th><th>المدة</th></tr></thead><tbody>
<tr><td class="ltr">honey:intro</td><td>تذكّر أن شاشة الشعار ظهرت، حتى لا تتكرر في كل صفحة</td><td>حتى إغلاق المتصفح</td></tr>
<tr><td class="ltr">honey:list</td><td>تذكّر البحث أو القسم الذي كنت تتصفحه لزر «العودة إلى النتائج»</td><td>حتى إغلاق المتصفح</td></tr>
<tr><td class="ltr">honey:vt</td><td>انتقال الصورة بنعومة بين صفحة المنتجات وصفحة المنتج</td><td>بضع ثوانٍ</td></tr>
</tbody></table>
<p>إذا أضفنا مستقبلاً أي أداة تستخدم الكوكيز أو تقيس الزيارات، فسنحدّث هذه الصفحة ونطلب موافقتك قبل تشغيلها.</p>"""),
        ("contact-apps", "عند التواصل معنا", """<p>أزرار الاتصال وواتساب وفيسبوك والمشاركة تفتح تطبيقات جهازك أو تلك المواقع مباشرة. ما ترسله عبرها يخضع لسياسات خصوصية تلك التطبيقات،
ويصلنا كما تصل أي مكالمة أو رسالة عادية. نستخدم رقمك ورسائلك للرد على طلبك فقط، ولا نشاركها مع أي جهة أخرى ولا نرسل لك رسائل تسويقية.</p>"""),
        ("children", "الأطفال", """<p>لا يجمع الموقع بيانات من أي زائر، بمن في ذلك الأطفال. لا يُطلب من الأطفال إدخال أي معلومات، ولذلك لا توجد خطوة موافقة لولي الأمر.</p>"""),
        ("delete", "حذف بياناتك", f"""<p>الموقع لا يحتفظ ببيانات عنك. إذا تواصلت معنا سابقاً بالهاتف أو واتساب وتريد حذف رقمك أو رسائلك من سجلاتنا،
أو لديك أي سؤال عن الخصوصية، تواصل مع {contact} وسنحذفها ونؤكد لك ذلك.</p>
<p>ويمكنك مسح «تخزين الجلسة» في أي وقت بإغلاق المتصفح أو مسح بيانات التصفح.</p>"""),
        ("changes", "تحديث هذه السياسة", f"""<p>إذا تغيّر شيء مما سبق، نحدّث هذه الصفحة ونغيّر تاريخ «آخر تحديث» في أعلاها.</p>"""),
    ]
    return legal_page(D, "privacy", "الخصوصية", "سياسة الخصوصية",
                      "ما الذي يجمعه الموقع عنك، وما الذي لا يجمعه، وكيف تطلب حذف بياناتك.", sections,
                      "سياسة خصوصية موقع حلويات HONEY: لا نجمع بيانات شخصية، ولا نستخدم الكوكيز أو أدوات التتبّع.")


def terms(D):
    s = D["settings"]; c = s["contact"]
    tel_link = (f'<a class="ltr" href="tel:{tel(c["phone_tel"])}">{E(c["phone_display"])}</a>' if tel(c.get("phone_tel")) else "هاتف المحل")
    sections = [
        ("about-site", "عن الموقع", f"""<p>هذا الموقع كتالوج إلكتروني يعرّف بمنتجات {E(s["business"]["display_name"])} في {E(s["business"].get("city") or "")}:
الشوكولا والمعجنات والحلو العربي والضيافة، مع رقم مرجعي لكل صنف ليسهل الطلب. استخدامك للموقع يعني موافقتك على هذه الشروط.</p>"""),
        ("products", "المنتجات والصور", """<ul>
<li><b>الصور:</b> كل صورة هي للمنتج نفسه. نحسّن الإضاءة ولون الخلفية فقط، ولا نغيّر شكل المنتج ولا نضيف إليه شيئاً.</li>
<li><b>الأسعار والتوفر:</b> لا تُعرض الأسعار في الموقع. السعر والتوفر يُؤكَّدان عند الطلب مباشرة، والسعر النهائي يُتفق عليه معك قبل تأكيد الطلب؛ الموقع نفسه لا يفرض أي رسوم.</li>
<li><b>الرقم المرجعي:</b> اذكره عند الطلب ليصلك الصنف نفسه الذي اخترته.</li>
</ul>"""),
        ("orders", "الطلبات والاسترجاع", f"""<p>الموقع لا يبيع ولا يستقبل أي دفع إلكتروني. يتم الطلب والدفع والاستلام مباشرة مع المحل، بالاتصال على {tel_link} أو بزيارة المحل.</p>
<p>إذا كانت لديك ملاحظة على طلب استلمته، تواصل معنا على الرقم نفسه في أقرب وقت لنعالجها معك مباشرة.</p>"""),
        ("rights", "الحقوق والتراخيص", """<ul>
<li><b>الاسم والشعار والصور والنصوص:</b> ملك لـ HONEY. لا يجوز استخدامها تجارياً دون إذن مكتوب. مشاركة روابط الموقع والكتالوجات مرحّب بها.</li>
<li><b>الخطوط:</b> الموقع يستخدم خطوط Amiri وIBM Plex Sans Arabic وCormorant Garamond، وكلها مرخّصة برخصة الخطوط المفتوحة SIL Open Font License 1.1، ونصوص الرخص منشورة مع الموقع:
<a class="ltr" href="assets/fonts/licenses/amiri-OFL.txt">Amiri</a> ·
<a class="ltr" href="assets/fonts/licenses/ibmplexsansarabic-OFL.txt">IBM Plex Sans Arabic</a> ·
<a class="ltr" href="assets/fonts/licenses/cormorantgaramond-OFL.txt">Cormorant Garamond</a>.</li>
<li><b>الأيقونات والرسوم:</b> مرسومة خصيصاً لهذا الموقع.</li>
</ul>"""),
        ("links", "الروابط الخارجية", """<p>قد يحتوي الموقع على روابط إلى واتساب أو فيسبوك أو خرائط. هذه المواقع مستقلة عنا، ولها شروطها وسياسات خصوصيتها.</p>"""),
        ("privacy-link", "الخصوصية", """<p>تفاصيل ما يجمعه الموقع (ولا يجمعه) في <a href="privacy.html">سياسة الخصوصية</a>.</p>"""),
        ("terms-changes", "تحديث الشروط", """<p>قد نحدّث هذه الشروط عند الحاجة، ونغيّر تاريخ «آخر تحديث» في أعلى الصفحة.</p>"""),
    ]
    return legal_page(D, "terms", "الشروط", "شروط الاستخدام",
                      "كيف تُعرض المنتجات، وكيف يتم الطلب، ومن يملك محتوى الموقع.", sections,
                      "شروط استخدام موقع حلويات HONEY: عرض المنتجات، الطلب والاستلام، والحقوق والتراخيص.")


PAGES.update({"privacy.html": privacy, "terms.html": terms})


def render(D, name):
    """One page by file name (also used by the admin preview). Unknown names give None."""
    m = PRODUCT_PAGE.match(name)
    if m:
        p = next((x for x in D["products"] if x["id"] == m.group(1)), None)
        return product(D, p) if p else None
    return PAGES[name](D) if name in PAGES else None


def sitemap(D):
    gen = str(D.get("generated") or "")[:10]
    today = gen if re.fullmatch(r"\d{4}-\d{2}-\d{2}", gen) else datetime.date.today().isoformat()
    urls = [("", "1.0"), ("products.html", "0.9"), ("catalogs.html", "0.7"), ("about.html", "0.5"), ("contact.html", "0.7"),
            ("privacy.html", "0.2"), ("terms.html", "0.2")]
    urls += [(product_page(p["id"]), "0.8") for p in D["products"]]
    rows = "".join(f"<url><loc>{E(absu(D, u))}</loc><lastmod>{today}</lastmod><priority>{pr}</priority></url>\n" for u, pr in urls)
    return f'<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n{rows}</urlset>\n'


def robots(D):
    lines = ["User-agent: *", "Allow: /", "Disallow: /admin", "Disallow: /preview", "Disallow: /api/"]
    if base_url(D):
        lines += ["", f"Sitemap: {absu(D, 'sitemap.xml')}"]
    return "\n".join(lines) + "\n"


def outputs(D):
    """Every generated file: {file name: content}. Nothing is written here."""
    out = {name: fn(D) for name, fn in PAGES.items()}
    for p in D["products"]:
        if not re.fullmatch(r"[A-Za-z0-9-]{1,30}", p["id"]):
            print(f"warning: product id {p['id']!r} has characters a page name cannot use; no page made", file=sys.stderr)
            continue
        out[product_page(p["id"])] = product(D, p)
    if base_url(D):
        out["sitemap.xml"] = sitemap(D)
    out["robots.txt"] = robots(D)
    return out


def check(D=None):
    """Rebuild in memory and compare with the files in the site folder. Returns the list of problems."""
    D = D or load_json(os.path.join(SITE, "assets", "data", "site-data.json"))
    out, problems = outputs(D), []
    for name, txt in out.items():
        f = os.path.join(SITE, name)
        if not os.path.exists(f):
            problems.append(f"missing: {name}")
        elif open(f, encoding="utf-8", newline="").read().replace("\r\n", "\n") != txt:
            problems.append(f"differs from a fresh build: {name}")
    for old in glob.glob(os.path.join(SITE, "product-*.html")):
        if os.path.basename(old) not in out:
            problems.append(f"page of a product that is not in the data: {os.path.basename(old)}")
    return problems


def main(D=None):
    D = D or load_json(os.path.join(SITE, "assets", "data", "site-data.json"))
    out = outputs(D)
    for name, txt in out.items():
        open(os.path.join(SITE, name), "w", encoding="utf-8", newline="\n").write(txt)
    # pages of removed products are deleted
    for old in glob.glob(os.path.join(SITE, "product-*.html")):
        if os.path.basename(old) not in out:
            os.remove(old)
    n = sum(1 for k in out if k.startswith("product-"))
    print(f"pages: {len(PAGES)} written + {n} product pages + sitemap.xml + robots.txt")


if __name__ == "__main__":
    if "--check" in sys.argv:
        bad = check()
        print("\n".join(bad) if bad else "pages: identical to a fresh build from site-data.json")
        sys.exit(1 if bad else 0)
    main()
