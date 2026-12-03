"""Copie statique de https://continuum-medical.ch dans le dépôt.

Lancé par le workflow « Importer le site ». Parcourt toutes les pages et
ressources du même domaine et les enregistre avec la même arborescence.
"""
import os
import re
import sys
import urllib.parse
import urllib.request

ORIGIN = "https://continuum-medical.ch"
OUT = sys.argv[1] if len(sys.argv) > 1 else "."
START = [
    "/", "/en/", "/404.html", "/sitemap-index.xml", "/sitemap.xml", "/sitemap-0.xml",
    "/robots.txt", "/rss.xml", "/en/rss.xml", "/site.webmanifest", "/favicon.ico",
    "/favicon.svg", "/.well-known/apple-app-site-association",
    "/apple-app-site-association", "/.well-known/assetlinks.json",
]
PATTERNS = [
    r'(?:href|src|content|poster|data-src)=["\']([^"\']+)["\']',
    r'srcset=["\']([^"\']+)["\']',
    r'url\(\s*["\']?([^"\')]+)["\']?\s*\)',
    r'<loc>([^<]+)</loc>',
    r'["\'](/[^"\'\s]+\.(?:webp|png|jpe?g|svg|gif|mp4|webm|woff2?|ttf|css|js|ico|json|pdf|xml|txt))["\']',
    r'import\(["\']([^"\']+)["\']\)',
    r'from\s*["\']([^"\']+)["\']',
]
TEXT_TYPES = ("html", "css", "xml", "javascript", "json", "manifest", "text/plain")


def norm(url, base):
    try:
        u = urllib.parse.urljoin(base, url.strip())
    except ValueError:
        return None
    p = urllib.parse.urlparse(u)
    if p.scheme not in ("http", "https") or p.netloc != "continuum-medical.ch":
        return None
    return p.path or "/"


def local_path(path, ctype):
    if "text/html" in ctype:
        if path.endswith("/"):
            path += "index.html"
        elif not re.search(r"\.[A-Za-z0-9]+$", path):
            path += "/index.html"
    return os.path.join(OUT, urllib.parse.unquote(path).lstrip("/"))


def main():
    queue, seen, saved = list(START), set(), 0
    while queue:
        path = queue.pop(0)
        if path in seen:
            continue
        seen.add(path)
        req = urllib.request.Request(ORIGIN + path, headers={"User-Agent": "continuum-import"})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                final = urllib.parse.urlparse(r.geturl())
                if final.netloc != "continuum-medical.ch":
                    continue
                ctype = r.headers.get("Content-Type", "")
                data = r.read()
        except Exception as exc:  # 404, etc.
            print("skip", path, exc)
            continue
        dest = local_path(final.path or "/", ctype)
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        with open(dest, "wb") as fh:
            fh.write(data)
        saved += 1
        print("ok", path, len(data))
        if any(t in ctype for t in TEXT_TYPES) or path.endswith(".webmanifest"):
            text = data.decode("utf-8", "replace")
            base = ORIGIN + (final.path or "/")
            for pat in PATTERNS:
                for m in re.finditer(pat, text):
                    vals = [v.strip().split()[0] for v in m.group(1).split(",") if v.strip()] \
                        if pat.startswith("srcset") else [m.group(1)]
                    for v in vals:
                        if v.startswith(("data:", "mailto:", "tel:", "#")):
                            continue
                        n = norm(v, base)
                        if n and n not in seen:
                            queue.append(n)
    open(os.path.join(OUT, ".nojekyll"), "w").close()
    print("fichiers enregistrés :", saved)


if __name__ == "__main__":
    main()
