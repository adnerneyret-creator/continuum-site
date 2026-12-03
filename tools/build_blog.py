"""Met à jour le blog du site à partir des articles publiés dans le back-office.

Les articles sont écrits dans Flow (back-office Ncare) et exposés par
l'API publique /api/v2/public/blog-posts. Ce script :
  1. lit l'API ;
  2. refait la page de chaque article à partir d'un article existant
     (même design, même en-tête, même pied de page) ;
  3. refait la liste du blog, le flux RSS et le sitemap ;
  4. supprime les pages des articles qui ne sont plus publiés.

Sécurité : si l'API ne répond pas ou renvoie une liste vide, on ne touche
à rien, pour ne jamais vider le blog par accident.

Usage : python tools/build_blog.py docs [fichier_json_de_test]
"""
import html
import json
import math
import os
import re
import shutil
import sys
import urllib.request
from datetime import datetime, timezone

API = "https://api.sylvanacare.ch/api/v2/public/blog-posts"
SITE = "https://continuum-medical.ch"
ROOT = sys.argv[1] if len(sys.argv) > 1 else "docs"

# Article modèle par langue : sert de gabarit pour toutes les pages.
TEMPLATES = {
    "fr": "templates/article-fr.html",
    "en": "templates/article-en.html",
}
LIST_PAGES = {"fr": "blog/index.html", "en": "en/blog/index.html"}
PREFIX = {"fr": "/blog/", "en": "/en/blog/"}
MONTHS = {
    "fr": ["janvier", "février", "mars", "avril", "mai", "juin", "juillet",
           "août", "septembre", "octobre", "novembre", "décembre"],
    "en": ["January", "February", "March", "April", "May", "June", "July",
           "August", "September", "October", "November", "December"],
}
WORDS = {
    "fr": {"published": "Publié le", "updated": "Mis à jour le", "read": "min de lecture",
           "by": "Par", "more": "Lire l&#39;article →"},
    "en": {"published": "Published on", "updated": "Updated on", "read": "min read",
           "by": "By", "more": "Read the article →"},
}


def esc(text):
    return html.escape(text or "", quote=True).replace("&#x27;", "&#39;")


def parse_date(value):
    if not value:
        return None
    return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(timezone.utc)


def human_date(d, lang):
    return f"{d.day} {MONTHS[lang][d.month - 1]} {d.year}"


def iso(d):
    return d.strftime("%Y-%m-%dT%H:%M:%S.000Z")


def read_minutes(body):
    words = len(re.sub(r"<[^>]+>", " ", body).split())
    return max(1, math.ceil(words / 230))


def url_of(post):
    return PREFIX[post["locale"]] + post["slug"]


def load_posts():
    if len(sys.argv) > 2:
        with open(sys.argv[2], encoding="utf-8") as fh:
            payload = json.load(fh)
    else:
        req = urllib.request.Request(API, headers={"Accept": "application/json",
                                                   "User-Agent": "continuum-site"})
        with urllib.request.urlopen(req, timeout=30) as r:
            payload = json.load(r)
    posts = [p for p in payload.get("data", []) if p.get("slug") and p.get("title")
             and p.get("locale") in TEMPLATES]
    for p in posts:
        p["pub"] = parse_date(p.get("published_at")) or datetime.now(timezone.utc)
        p["upd"] = parse_date(p.get("updated_at"))
        p["tags"] = p.get("tags") or []
        p["body"] = p.get("body") or ""
    posts.sort(key=lambda p: p["pub"], reverse=True)
    return posts


def card(post, featured=False, attr_id="data-astro-cid-73h5nvzy"):
    lang, a = post["locale"], attr_id
    cover = ""
    if post.get("cover"):
        cover = (f'<div class="cover" {a}><img src="{esc(post["cover"])}" alt="{esc(post.get("cover_alt"))}"'
                 f' loading="lazy" {a}></div>')
    tags = ""
    if post["tags"]:
        tags = f'<ul class="tags" {a}> <li {a}>{esc(" · ".join(post["tags"]))}</li> </ul>'
    cls = "post-card featured" if featured else "post-card"
    return (
        f'<article class="{cls}" {a}> <a href="{url_of(post)}" class="post-link" {a}> {cover} '
        f'<div class="body" {a}> <div class="meta" {a}> <time datetime="{iso(post["pub"])}" {a}> '
        f'{human_date(post["pub"], lang)} </time> <span aria-hidden="true" {a}>·</span> '
        f'<span {a}>{read_minutes(post["body"])} {WORDS[lang]["read"]}</span> </div> '
        f'<h3 {a}>{esc(post["title"])}</h3> <p {a}>{esc(post.get("description"))}</p> {tags} '
        f'<span class="more" {a}>{WORDS[lang]["more"]}</span> </div> </a> </article>'
    )


def replace_between(text, start, end, new, include=False):
    i = text.find(start)
    if i < 0:
        raise ValueError(f"repère introuvable : {start[:60]}")
    j = text.find(end, i + len(start))
    if j < 0:
        raise ValueError(f"fin introuvable : {end[:60]}")
    if include:
        return text[:i] + new + text[j + len(end):]
    return text[:i + len(start)] + new + text[j:]


def build_article(post, posts, template):
    lang, w = post["locale"], WORDS[post["locale"]]
    page_url = SITE + url_of(post) + "/"
    title_full = f'{post["title"]} — Continuum'
    desc = post.get("description") or ""
    twin = next((p for p in posts if p["translation_key"] == post["translation_key"]
                 and p["locale"] != lang), None)
    fr_url = page_url if lang == "fr" else (SITE + url_of(twin) + "/" if twin else None)
    en_url = page_url if lang == "en" else (SITE + url_of(twin) + "/" if twin else None)
    image = post.get("cover") or SITE + "/og-image.png"

    h = template
    h = re.sub(r"<title>.*?</title>", f"<title>{esc(title_full)}</title>", h, count=1, flags=re.S)
    h = re.sub(r'<meta name="description" content="[^"]*">', f'<meta name="description" content="{esc(desc)}">', h, count=1)
    h = re.sub(r'<link rel="canonical" href="[^"]*">', f'<link rel="canonical" href="{page_url}">', h, count=1)
    alternates = ""
    if fr_url:
        alternates += f'<link rel="alternate" hreflang="fr-CH" href="{fr_url}"><link rel="alternate" hreflang="fr" href="{fr_url}">'
    if en_url:
        alternates += f'<link rel="alternate" hreflang="en" href="{en_url}">'
    alternates += f'<link rel="alternate" hreflang="x-default" href="{fr_url or en_url}">'
    h = re.sub(r'(<link rel="alternate" hreflang="[^"]*" href="[^"]*">)+', alternates, h, count=1)
    for prop in ("og:title", "twitter:title"):
        h = re.sub(rf'(<meta (?:property|name)="{prop}" content=")[^"]*', r"\g<1>" + esc(title_full).replace("\\", "\\\\"), h, count=1)
    for prop in ("og:description", "twitter:description"):
        h = re.sub(rf'(<meta (?:property|name)="{prop}" content=")[^"]*', r"\g<1>" + esc(desc).replace("\\", "\\\\"), h, count=1)
    h = re.sub(r'(<meta property="og:url" content=")[^"]*', r"\g<1>" + page_url, h, count=1)
    # Bouton de langue : vers la traduction si elle existe, sinon vers la liste du blog.
    other = "en" if lang == "fr" else "fr"
    switch = url_of(twin) if twin else PREFIX[other].rstrip("/")
    h = re.sub(rf'href="{re.escape(PREFIX[other])}[^"]*" hreflang="{other}"', f'href="{switch}" hreflang="{other}"', h)
    for prop in ("og:image", "twitter:image"):
        h = re.sub(rf'(<meta (?:property|name)="{prop}" content=")[^"]*', r"\g<1>" + esc(image), h, count=1)

    # Données structurées (Google)
    m = re.search(r'<script type="application/ld\+json">(.*?)</script>', h, flags=re.S)
    if m:
        data = json.loads(m.group(1))
        for node in data.get("@graph", []):
            t = node.get("@type")
            if t == "WebPage":
                node.update({"@id": page_url + "#webpage", "url": page_url, "name": title_full,
                             "description": desc, "primaryImageOfPage": image})
            elif t == "BreadcrumbList":
                node["@id"] = page_url + "#breadcrumb"
                node["itemListElement"][-1].update({"name": post["title"], "item": SITE + url_of(post)})
            elif t == "BlogPosting":
                node.update({"@id": page_url + "#article", "headline": post["title"], "description": desc,
                             "datePublished": iso(post["pub"]),
                             "dateModified": iso(post["upd"] or post["pub"]),
                             "keywords": ", ".join(post["tags"]), "mainEntityOfPage": page_url})
            elif isinstance(t, list) and "MedicalClinic" in t:
                node["description"] = desc
        new_json = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
        h = h[:m.start(1)] + new_json + h[m.end(1):]

    a = "data-astro-cid-eoajaqk6"
    meta = (f' <div class="meta enter-1" data-enter {a}> <time datetime="{iso(post["pub"])}" {a}> '
            f'{w["published"]} {human_date(post["pub"], lang)} </time> <span aria-hidden="true" {a}>·</span> '
            f'<span {a}>{read_minutes(post["body"])} {w["read"]}</span> <span aria-hidden="true" {a}>·</span> '
            f'<span {a}>{w["by"]} {esc(post.get("author") or "Dr Adner Neyret")}</span> </div> '
            f'<h1 class="enter-2" data-enter {a}>{esc(post["title"])}</h1> '
            f'<p class="standfirst enter-3" data-enter {a}>{esc(desc)}</p> ')
    if post["upd"] and post["upd"].date() > post["pub"].date():
        meta += f'<p class="updated" {a}> {w["updated"]} {human_date(post["upd"], lang)} </p> '
    h = replace_between(h, f'<header class="article-head" {a}>', "</header>", meta)

    body = post["body"]
    if post.get("cover"):
        body = (f'<figure class="cover"><img src="{esc(post["cover"])}" alt="{esc(post.get("cover_alt"))}"></figure>\n'
                + body)
    h = replace_between(h, f'<div class="prose" {a}>', f'</div> <ul class="tags" {a}>', f"  {body}  ")
    tags = "".join(f"<li {a}>{esc(t)}</li>" for t in post["tags"])
    h = replace_between(h, f'<ul class="tags" {a}>', "</ul>", f" {tags} ")

    others = [p for p in posts if p["locale"] == lang and p is not post][:3]
    related = " ".join(card(p) for p in others)
    if others:
        h = replace_between(h, f'<div class="related-grid" data-stagger {a}>', "</div> </div> </aside>",
                            f" {related} ")
    else:
        h = re.sub(r'<aside class="related".*?</aside>', "", h, count=1, flags=re.S)
    return h


def build_list(path, lang_posts):
    h = open(path, encoding="utf-8").read()
    a = "data-astro-cid-5mmphhnr"
    first, rest = lang_posts[0], lang_posts[1:]
    inner = f' <div data-reveal="up" {a}> {card(first, featured=True)} </div> '
    if rest:
        inner += f'<div class="grid" data-stagger {a}> {" ".join(card(p) for p in rest)} </div> '
    start = f'<div class="posts" {a}>'
    i = h.find(start)
    end = h.find("</main>", i)
    # La liste se termine juste avant la fermeture de .wrap puis de main.
    block_end = h.rfind("</div>", i, h.rfind("</div>", i, end))
    h = h[:i] + start + inner + h[block_end:]
    open(path, "w", encoding="utf-8").write(h)


def build_rss(path, lang_posts, lang):
    h = open(path, encoding="utf-8").read()
    head = h[:h.find("<item>")] if "<item>" in h else h[:h.find("</channel>")]
    items = ""
    for p in lang_posts:
        link = SITE + url_of(p) + "/"
        items += (f"<item><title>{html.escape(p['title'])}</title><link>{link}</link>"
                  f'<guid isPermaLink="true">{link}</guid>'
                  f"<description>{html.escape(p.get('description') or '')}</description>"
                  f"<pubDate>{p['pub'].strftime('%a, %d %b %Y %H:%M:%S GMT')}</pubDate>"
                  + (f"<category>{html.escape(' · '.join(p['tags']))}</category>" if p["tags"] else "")
                  + f"<author>{html.escape(p.get('author') or 'Dr Adner Neyret')}</author></item>")
    open(path, "w", encoding="utf-8").write(head + items + "</channel></rss>")


def build_sitemap(path, posts):
    h = open(path, encoding="utf-8").read()
    # retire les anciennes entrées d'articles (pas les pages de liste)
    h = re.sub(r"<url><loc>https://continuum-medical\.ch(?:/en)?/blog/[^<]+/</loc>.*?</url>",
               lambda m: m.group(0) if re.search(r"/blog/</loc>", m.group(0)) else "", h, flags=re.S)
    entries = "".join(
        f"<url><loc>{SITE}{url_of(p)}/</loc><lastmod>{iso(p['upd'] or p['pub'])}</lastmod>"
        f"<changefreq>weekly</changefreq><priority>0.7</priority></url>" for p in posts)
    h = h.replace("</urlset>", entries + "</urlset>")
    open(path, "w", encoding="utf-8").write(h)


def main():
    try:
        posts = load_posts()
    except Exception as exc:
        print("API injoignable, blog laissé tel quel :", exc)
        return
    if not posts:
        print("Aucun article reçu, blog laissé tel quel.")
        return

    here = os.path.dirname(os.path.abspath(__file__))
    for lang in TEMPLATES:
        lang_posts = [p for p in posts if p["locale"] == lang]
        if not lang_posts:
            continue
        template = open(os.path.join(here, TEMPLATES[lang]), encoding="utf-8").read()
        blog_dir = os.path.join(ROOT, PREFIX[lang].strip("/"))
        keep = {p["slug"] for p in lang_posts}
        for name in os.listdir(blog_dir):
            full = os.path.join(blog_dir, name)
            if os.path.isdir(full) and name not in keep:
                shutil.rmtree(full)
                print("retiré", PREFIX[lang] + name)
        for p in lang_posts:
            out = os.path.join(blog_dir, p["slug"], "index.html")
            os.makedirs(os.path.dirname(out), exist_ok=True)
            with open(out, "w", encoding="utf-8") as fh:
                fh.write(build_article(p, posts, template))
            print("article", url_of(p))
        build_list(os.path.join(ROOT, LIST_PAGES[lang]), lang_posts)
        rss = os.path.join(ROOT, "rss.xml" if lang == "fr" else "en/rss.xml")
        if os.path.exists(rss):
            build_rss(rss, lang_posts, lang)
    sitemap = os.path.join(ROOT, "sitemap-0.xml")
    if os.path.exists(sitemap):
        build_sitemap(sitemap, posts)
    print("blog à jour :", len(posts), "pages d'articles")


if __name__ == "__main__":
    main()
