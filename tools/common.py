"""Shared paths and helpers for the HONEY system. All paths are relative to the project root,
so the whole folder can be moved anywhere (Desktop, USB drive, server)."""
import json, os, hashlib, shutil, datetime, pathlib, time

# HONEY_ROOT lets the tests (and a server install) point the tools at another copy of the project
ROOT = os.environ.get("HONEY_ROOT") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
P = {
    "brand": os.path.join(ROOT, "01_Brand_Identity"),
    "tokens": os.path.join(ROOT, "01_Brand_Identity", "brand_tokens.json"),
    "originals": os.path.join(ROOT, "02_Original_Images"),
    "processed": os.path.join(ROOT, "03_Processed_Images"),
    "data": os.path.join(ROOT, "04_Product_Data"),
    "products": os.path.join(ROOT, "04_Product_Data", "products.json"),
    "categories": os.path.join(ROOT, "04_Product_Data", "categories.json"),
    # HONEY_SITE: build/check the pages of another site folder (the GitHub repository checks use the repository root)
    "website": os.environ.get("HONEY_SITE") or os.path.join(ROOT, "05_Website"),
    "catalog_src": os.path.join(ROOT, "06_Catalog_Source"),
    "digital": os.path.join(ROOT, "07_Digital_Catalogs"),
    "previews": os.path.join(ROOT, "09_Previews"),
    "docs": os.path.join(ROOT, "10_Documentation"),
    "backups": os.path.join(ROOT, "04_Product_Data", "_backups"),
}
IMAGE_EXT = {".jpg", ".jpeg", ".png", ".webp", ".tif", ".tiff", ".heic"}


def rel(path):
    return os.path.relpath(path, ROOT).replace("\\", "/")


def absp(relpath):
    return os.path.join(ROOT, *relpath.split("/"))


def load_json(path, default=None):
    if not os.path.exists(path):
        return default
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def now():
    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M")


def stamp():
    return datetime.datetime.now().strftime("%Y%m%d-%H%M%S")


def save_json(path, data, backup=True):
    """Write JSON; the previous version is copied to 04_Product_Data/_backups first."""
    if backup and os.path.exists(path):
        os.makedirs(P["backups"], exist_ok=True)
        base = os.path.splitext(os.path.basename(path))[0]
        shutil.copy2(path, os.path.join(P["backups"], f"{base}_{stamp()}.json"))
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    for left in range(9, -1, -1):
        try:
            os.replace(tmp, path); return
        except PermissionError:       # Windows: another program (antivirus, backup) has the file open for a moment
            if not left:
                raise
            time.sleep(.1)


def sha1(path):
    h = hashlib.sha1()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def tokens():
    return load_json(P["tokens"])


def categories():
    return [c for c in load_json(P["categories"])["categories"]]


def uri(path):
    """file:// URI that works on Windows (C:/...) and Linux/macOS alike."""
    return pathlib.Path(path).resolve().as_uri()


# ---- publication rules shared by the website, the catalog, the admin server and the checks ----
def status_of(p):
    """published | hidden | draft. Old records only have visible_on_site."""
    return p.get("status") or ("published" if p.get("visible_on_site", True) else "hidden")


def has_image(p):
    img = p.get("image") or {}
    return (p.get("processing") or {}).get("status") == "done" and bool(img.get("print")) and bool(img.get("web"))


def is_public(p):
    return status_of(p) == "published" and has_image(p)


def in_catalog(p):
    return is_public(p) and p.get("include_in_catalog", True)


def cat_visible(c):
    return c.get("active", True) and c.get("visible", True)


def launch_chromium(pw, **kw):
    """Headless Chromium for PDFs and tests. If Playwright's small 'headless shell' download is missing
    (it sometimes fails on slow connections), the full Chromium that Playwright installed is used instead."""
    try:
        return pw.chromium.launch(**kw)
    except Exception as e:
        if "Executable doesn't exist" in str(e) or "headless_shell" in str(e):
            return pw.chromium.launch(channel="chromium", **kw)
        raise
