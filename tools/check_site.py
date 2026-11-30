"""Static checks of the public website (no browser, no internet, Python standard library only).

    python tools/check_site.py                 checks 05_Website (on the HONEY computer) or the repository root
    python tools/check_site.py <site folder>   checks another copy
    python tools/check_site.py --require-node  JavaScript syntax must be checked (used by GitHub Actions)

It runs on the HONEY computer before «نشر أونلاين» and on GitHub after every change
(.github/workflows/site-checks.yml). Exit code 1 = at least one error; warnings never fail.

Checked:
  1. JSON: site-data.json and site-data.js are valid and identical; every JSON-LD block is valid
  2. JavaScript: syntax of assets/js/*.js and of the inline script (node --check), and the inline script is
     allowed by the page's Content-Security-Policy (otherwise the browser would block it)
  3. local files: every href / src / srcset / CSS url() that points inside the site exists
  4. internal links: #anchors exist, products.html?cat=… names a real section, no javascript: links
  5. HTML: no duplicate id="…", every <img> has alt, lang="ar" dir="rtl", one <h1> at most
  6. sitemap.xml and robots.txt: every product page is listed, every listed address exists
  7. data: unique product ids, known sections, correct counts, photos and catalogs exist, valid phone numbers
  8. the pages are the same as a fresh build from site-data.json (tools/build_pages.py --check)
"""
import os, sys, re, json, glob, html.parser, hashlib, base64, subprocess, shutil, tempfile, urllib.parse
sys.dont_write_bytecode = True     # never leave __pycache__ in the site folder that gets uploaded

HERE = os.path.dirname(os.path.abspath(__file__))
args = [a for a in sys.argv[1:] if not a.startswith("--")]
REQUIRE_NODE = "--require-node" in sys.argv
if args:
    SITE = os.path.abspath(args[0])
elif os.environ.get("HONEY_SITE"):
    SITE = os.path.abspath(os.environ["HONEY_SITE"])
elif os.path.isdir(os.path.join(HERE, "..", "05_Website")):
    SITE = os.path.abspath(os.path.join(HERE, "..", "05_Website"))      # project folder on the HONEY computer
else:
    SITE = os.path.abspath(os.path.join(HERE, ".."))                    # GitHub repository: the site is the root

errors, warnings = [], []
err = lambda m: errors.append(m)
warn = lambda m: warnings.append(m)
rel = lambda p: os.path.relpath(p, SITE).replace("\\", "/")
SKIP_DIRS = {".git", ".github", "tools", "node_modules"}


def site_files(pattern):
    return sorted(f for f in glob.glob(os.path.join(SITE, pattern)) if os.path.isfile(f))


# ---------------------------------------------------------------- HTML parsing
class Page(html.parser.HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.ids, self.refs, self.imgs, self.h1, self.scripts, self.meta, self.html_attrs = [], [], [], 0, [], {}, {}
        self._script = None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "html":
            self.html_attrs = a
        if "id" in a:
            self.ids.append(a["id"])
        for k in ("href", "src", "poster"):
            if a.get(k) is not None and not (tag == "link" and a.get("rel") in ("canonical",)) and not (tag == "a" and k == "href" and a.get(k, "").startswith("https://")):
                self.refs.append((tag, k, a[k]))
        if tag == "link" and a.get("rel") == "canonical":
            self.meta["canonical"] = a.get("href", "")
        for k in ("srcset",):
            if a.get(k):
                for part in a[k].split(","):
                    u = part.strip().split(" ")[0]
                    if u:
                        self.refs.append((tag, k, u))
        if tag == "img":
            self.imgs.append(a)
        if tag == "h1":
            self.h1 += 1
        if tag == "meta":
            if a.get("http-equiv", "").lower() == "content-security-policy":
                self.meta["csp"] = a.get("content", "")
            if a.get("property") == "og:url":
                self.meta["og:url"] = a.get("content", "")
        if tag == "script":
            self._script = {"type": a.get("type"), "src": a.get("src"), "text": ""}

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)

    def handle_data(self, data):
        if self._script is not None:
            self._script["text"] += data

    def handle_endtag(self, tag):
        if tag == "script" and self._script is not None:
            self.scripts.append(self._script)
            self._script = None


def parse(path):
    p = Page()
    p.feed(open(path, encoding="utf-8").read())
    return p


# ---------------------------------------------------------------- data
def load_data():
    jp, sp = os.path.join(SITE, "assets/data/site-data.json"), os.path.join(SITE, "assets/data/site-data.js")
    try:
        D = json.load(open(jp, encoding="utf-8"))
    except (OSError, ValueError) as e:
        err(f"site-data.json: not valid JSON ({e})")
        return None
    try:
        txt = open(sp, encoding="utf-8").read()
        js = txt.split("window.HONEY = ", 1)[1].rstrip().rstrip(";")
        if json.loads(js) != D:
            err("site-data.js and site-data.json contain different data (rebuild with tools/build_site.py)")
    except (OSError, IndexError, ValueError) as e:
        err(f"site-data.js: not readable as window.HONEY = {{…}} ({e})")
    return D


def exists(u):
    path = urllib.parse.unquote(u.split("#")[0].split("?")[0])
    return os.path.isfile(os.path.join(SITE, path))


def check_data(D):
    prods, cats = D.get("products") or [], D.get("categories") or []
    cat_ids = [c["id"] for c in cats]
    ids = [p.get("id") for p in prods]
    for i in sorted({x for x in ids if ids.count(x) > 1}):
        err(f"data: product id {i} is used more than once")
    for c in sorted({x for x in cat_ids if cat_ids.count(x) > 1}):
        err(f"data: section id {c} is used more than once")
    for p in prods:
        pid = p.get("id") or "?"
        if not re.fullmatch(r"[A-Za-z0-9-]{1,30}", str(pid)):
            err(f"data: product id {pid!r} cannot be used in a page address (letters, digits and - only)")
        if not (p.get("name") or "").strip():
            err(f"data: product {pid} has no name")
        if p.get("category") not in cat_ids:
            err(f"data: product {pid} is in an unknown section {p.get('category')!r}")
        for n, img in enumerate([p.get("img") or {}] + (p.get("gallery") or [])):
            what = f"product {pid}" + (f" gallery photo {n}" if n else "")
            for size in ("thumb", "web"):
                if not (img.get(size) or {}).get("jpg"):
                    err(f"data: {what} has no {size} JPEG")
            for size, fmts in img.items():
                for fmt, u in (fmts or {}).items():
                    if u and not exists(u):
                        err(f"data: {what}: file missing {u}")
    for c in cats:
        n = sum(1 for p in prods if p.get("category") == c["id"])
        if c.get("count") != n:
            err(f"data: section {c['id']} says {c.get('count')} products but has {n}")
        if c.get("cover") and not any(p["id"] == c["cover"] and p["category"] == c["id"] for p in prods):
            err(f"data: section {c['id']} cover {c['cover']} is not one of its products")
        if c.get("catalog") and not any(k["id"] == c["catalog"] for k in D.get("catalogs") or []):
            err(f"data: section {c['id']} points to a missing catalog {c['catalog']}")
    for k in D.get("catalogs") or []:
        for key in ("href", "cover"):
            if k.get(key) and not exists(k[key]):
                err(f"data: catalog {k.get('id')}: file missing {k[key]}")
    s = D.get("settings") or {}
    c = s.get("contact") or {}
    for label, t in [("shop", c.get("phone_tel"))] + [(x.get("name_ar"), x.get("phone_tel")) for x in c.get("people") or []]:
        if t and not re.fullmatch(r"\+?[0-9]{5,16}", str(t)):
            err(f"data: phone number of {label} is not + and digits: {t!r}")
    base = ((s.get("website") or {}).get("base_url") or "").strip()
    if base and not base.startswith("https://"):
        err(f"data: website.base_url should start with https:// ({base})")
    return cat_ids


# ---------------------------------------------------------------- pages
def check_pages(D, cat_ids):
    pages = site_files("*.html")
    anchors = {}
    parsed = {}
    for f in pages:
        try:
            parsed[f] = parse(f)
        except Exception as e:    # html.parser is forgiving; this would be a broken file
            err(f"{rel(f)}: cannot be read as HTML ({e})")
    for f, p in parsed.items():
        anchors[os.path.basename(f)] = set(p.ids)
    node = shutil.which("node")
    inline_js = {}
    for f, p in parsed.items():
        name = rel(f)
        for i in sorted({x for x in p.ids if p.ids.count(x) > 1}):
            err(f"{name}: id=\"{i}\" appears more than once")
        if p.html_attrs.get("lang") != "ar" or p.html_attrs.get("dir") != "rtl":
            err(f"{name}: <html> should have lang=\"ar\" dir=\"rtl\"")
        if p.h1 > 1:
            err(f"{name}: {p.h1} <h1> headings (one per page)")
        for img in p.imgs:
            if "alt" not in img:
                err(f"{name}: <img src=\"{img.get('src')}\"> has no alt text")
        for tag, attr, u in p.refs:
            u = u.strip()
            low = u.lower()
            if low.startswith(("javascript:", "vbscript:", "data:text")):
                err(f"{name}: unsafe {attr}=\"{u[:60]}\"")
                continue
            if low.startswith(("http://", "https://", "mailto:", "tel:", "data:", "//", "blob:")):
                if low.startswith("tel:") and not re.fullmatch(r"tel:\+?[0-9]{5,16}", low):
                    err(f"{name}: odd phone link {u}")
                if low.startswith("http://"):
                    warn(f"{name}: insecure http:// link {u}")
                continue
            if u.startswith("#"):
                if len(u) > 1 and u[1:] not in anchors[os.path.basename(f)]:
                    err(f"{name}: link to #{u[1:]} but no element has that id")
                continue
            path, _, rest = u.partition("#")
            path, _, query = path.partition("?")
            if not path:
                continue
            target = os.path.normpath(os.path.join(os.path.dirname(f), urllib.parse.unquote(path)))
            if not target.startswith(SITE) or not os.path.isfile(target):
                err(f"{name}: {tag} {attr}=\"{u}\" -> file not found")
                continue
            if rest and target.endswith(".html") and rest not in anchors.get(os.path.basename(target), set()):
                err(f"{name}: link {u} -> no id=\"{rest}\" in {os.path.basename(target)}")
            if os.path.basename(target) == "products.html" and query:
                q = urllib.parse.parse_qs(query)
                for cid in q.get("cat", []):
                    if cid != "all" and cid not in cat_ids:
                        err(f"{name}: link {u} -> section {cid!r} does not exist")
        csp = p.meta.get("csp", "")
        if not csp:
            warn(f"{name}: no Content-Security-Policy meta tag")
        for sc in p.scripts:
            t = (sc["type"] or "").lower()
            if t == "application/ld+json":
                try:
                    json.loads(sc["text"])
                except ValueError as e:
                    err(f"{name}: JSON-LD block is not valid JSON ({e})")
            elif not sc["src"] and t in ("", "text/javascript", "module"):
                h = "'sha256-" + base64.b64encode(hashlib.sha256(sc["text"].encode()).digest()).decode() + "'"
                if csp and h not in csp:
                    err(f"{name}: inline script is not allowed by the page's Content-Security-Policy ({h})")
                inline_js[sc["text"]] = name
        base = (((D.get("settings") or {}).get("website") or {}).get("base_url") or "").rstrip("/") + "/"
        can = p.meta.get("canonical")
        if can and base != "/" and not can.startswith(base):
            err(f"{name}: canonical address {can} is not on {base}")
    # JavaScript syntax
    js_files = site_files("assets/js/*.js") + site_files("assets/data/*.js")
    if node:
        with tempfile.TemporaryDirectory() as tmp:
            for n, (code, name) in enumerate(inline_js.items()):
                t = os.path.join(tmp, f"inline-{n}.js")
                open(t, "w", encoding="utf-8").write(code)
                js_files.append(t)
            for f in js_files:
                r = subprocess.run([node, "--check", f], capture_output=True, text=True)
                if r.returncode:
                    where = rel(f) if f.startswith(SITE) else "inline script of " + inline_js.get(open(f, encoding="utf-8").read(), "?")
                    lines = r.stderr.strip().splitlines()
                    msg = next((l for l in lines if "Error" in l), lines[0] if lines else "?")
                    where_line = next((l for l in lines if re.search(r":\d+$", l)), "")
                    err(f"{where}: JavaScript syntax error: {msg.strip()} {where_line.split('/')[-1]}")
    elif REQUIRE_NODE:
        err("node is not installed: JavaScript syntax was not checked")
    else:
        warn("node is not installed on this computer: JavaScript syntax was not checked (GitHub checks it)")
    return parsed


def check_css():
    for f in site_files("assets/css/*.css"):
        txt = open(f, encoding="utf-8").read()
        if txt.count("{") != txt.count("}"):
            err(f"{rel(f)}: unbalanced {{ }}")
        for u in re.findall(r"url\(\s*['\"]?([^'\")]+)['\"]?\s*\)", txt):
            if u.startswith(("data:", "#", "%23", "http")):
                continue
            target = os.path.normpath(os.path.join(os.path.dirname(f), u.split("?")[0].split("#")[0]))
            if not os.path.isfile(target):
                err(f"{rel(f)}: url({u}) -> file not found")


def check_sitemap(D):
    prods = [p["id"] for p in D.get("products") or [] if re.fullmatch(r"[A-Za-z0-9-]{1,30}", str(p.get("id")))]
    base = (((D.get("settings") or {}).get("website") or {}).get("base_url") or "").strip()
    base = base if base.endswith("/") else base + "/"
    page_files = {os.path.basename(f) for f in site_files("product-*.html")}
    for pid in prods:
        if f"product-{pid}.html" not in page_files:
            err(f"product {pid}: page product-{pid}.html is missing")
    for f in sorted(page_files - {f"product-{pid}.html" for pid in prods}):
        err(f"{f}: page of a product that is not in the data (old page left behind)")
    sm = os.path.join(SITE, "sitemap.xml")
    if not os.path.exists(sm):
        if base != "/":
            err("sitemap.xml is missing")
        return
    txt = open(sm, encoding="utf-8").read()
    locs = re.findall(r"<loc>([^<]+)</loc>", txt)
    if len(locs) != len(set(locs)):
        err("sitemap.xml lists an address twice")
    for loc in locs:
        loc = loc.replace("&amp;", "&")
        if base != "/" and not loc.startswith(base):
            err(f"sitemap.xml: {loc} is not on {base}")
            continue
        path = loc[len(base):] or "index.html"
        if not os.path.isfile(os.path.join(SITE, path.split("?")[0])):
            err(f"sitemap.xml: {loc} -> page not found")
    for pid in prods:
        if f"{base}product-{pid}.html" not in locs:
            err(f"sitemap.xml: product page product-{pid}.html is not listed")
    rb = os.path.join(SITE, "robots.txt")
    if not os.path.exists(rb) or f"Sitemap: {base}sitemap.xml" not in open(rb, encoding="utf-8").read():
        err("robots.txt does not point to the sitemap")


def check_sizes():
    for d, dirs, files in os.walk(SITE):
        dirs[:] = [x for x in dirs if x not in SKIP_DIRS]
        for f in files:
            p = os.path.join(d, f)
            mb = os.path.getsize(p) / 1048576
            if mb > 50:
                err(f"{rel(p)}: {mb:.0f} MB — GitHub refuses files over 100 MB and warns from 50 MB")
            elif "/img/" in p.replace("\\", "/") and mb > 0.6:
                warn(f"{rel(p)}: {mb:.1f} MB photo (heavy on mobile)")


def check_build():
    os.environ["HONEY_SITE"] = SITE
    sys.path.insert(0, HERE)
    try:
        import build_pages
    except Exception as e:
        err(f"tools/build_pages.py cannot be loaded ({type(e).__name__}: {e})")
        return
    try:
        for m in build_pages.check():
            err(f"build: {m} (run tools/build_pages.py)")
    except Exception as e:
        err(f"build: tools/build_pages.py failed ({type(e).__name__}: {e})")


def main():
    print(f"checking {SITE}")
    D = load_data()
    if D is not None:
        cat_ids = check_data(D)
        check_pages(D, cat_ids)
        check_sitemap(D)
        check_build()
    check_css()
    check_sizes()
    for w in warnings:
        print("warning:", w)
    for e in errors:
        print("ERROR:", e)
    print(f"{len(errors)} errors, {len(warnings)} warnings")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
