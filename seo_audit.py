#!/usr/bin/env python3
"""SEO audit for Field-Tested IT Guides hub: canonical, unique meta, JSON-LD, alt/dimensions, internal links, sitemap/robots/llms."""
import glob, json, os, re, sys
root = os.path.dirname(os.path.abspath(__file__))
pages = sorted(glob.glob(os.path.join(root, "**", "index.html"), recursive=True))
errors, titles, descs = [], {}, {}
for path in pages:
    rel = os.path.relpath(path, root)
    if rel in ("ab650/index.html", "m365/index.html"):
        continue  # printed-address redirects
    s = open(path, encoding="utf-8").read()
    title = re.search(r"<title>([^<]+)</title>", s)
    desc = re.search(r'name="description" content="([^"]+)"', s)
    canon = re.search(r'rel="canonical" href="([^"]+)"', s)
    if not title: errors.append(f"{rel}: missing title")
    elif title.group(1) in titles: errors.append(f"{rel}: duplicate title with {titles[title.group(1)]}")
    else: titles[title.group(1)] = rel
    if not desc: errors.append(f"{rel}: missing meta description")
    elif desc.group(1) in descs: errors.append(f"{rel}: duplicate meta description")
    else: descs[desc.group(1)] = rel
    if not canon: errors.append(f"{rel}: missing canonical")
    if len(re.findall(r"<h1[ >]", s)) != 1: errors.append(f"{rel}: H1 count != 1")
    for block in re.findall(r'application/ld\+json">(.*?)</script>', s, re.S):
        try: json.loads(block)
        except Exception as e: errors.append(f"{rel}: invalid JSON-LD {e}")
    if "ld+json" not in s: errors.append(f"{rel}: missing JSON-LD")
    for img in re.findall(r"<img[^>]*>", s):
        if "alt=" not in img or 'alt=""' in img: errors.append(f"{rel}: img without alt")
        if "width=" not in img or "height=" not in img: errors.append(f"{rel}: img without dimensions")
    for href in re.findall(r'href="(/[^"#]*)"', s):
        target = os.path.join(root, href.strip("/"), "index.html") if href != "/" else os.path.join(root, "index.html")
        if href.endswith((".xml", ".txt", ".svg", ".png", ".ico")): target = os.path.join(root, href.strip("/"))
        if not os.path.exists(target): errors.append(f"{rel}: broken internal link {href}")
for name in ("sitemap.xml", "robots.txt", "llms.txt"):
    if not os.path.exists(os.path.join(root, name)): errors.append(f"missing {name}")
sm=open(os.path.join(root,"sitemap.xml"),encoding="utf-8").read()
for r in ("/m365/","/ab650/"):
    if f"github.io{r}<" in sm: errors.append(f"sitemap: redirect entries {r} present")
print(f"{len(pages)} pages, {len(titles)} unique titles, {len(descs)} unique descriptions")
print("\n".join(errors) if errors else "SEO audit: PASS, zero error")
sys.exit(1 if errors else 0)
