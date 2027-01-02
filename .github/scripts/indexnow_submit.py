#!/usr/bin/env python3
"""Submit changed page URLs to IndexNow (Bing endpoint) after a push to main.

Architecture (ChatGPT proposal, implemented 2027-01-01):
  publish/update -> GitHub commit -> GitHub Actions -> validate HTML/sitemap
  (seo_audit.py, separate workflow step) -> GitHub Pages deploy ->
  this script submits changed URLs through IndexNow -> Bing and other
  participating search engines.

Behaviour:
- Discovers the IndexNow key from the <32-hex>.txt file at the repo root
  (the key is public by design: search engines fetch that file to verify
  ownership). No secret is involved.
- Changed files come from `git diff --name-status BEFORE AFTER`
  (env BEFORE_SHA / AFTER_SHA, set by the workflow), or from the
  CHANGED_FILES env var (newline-separated paths, for local testing).
- Only content pages are submitted: `index.html` -> `/`,
  `<dir>/index.html` -> `/<dir>/`. The printed-address redirects
  (ab650/, m365/) are excluded, as are non-HTML files. Deleted or
  renamed pages are submitted too (IndexNow accepts deletion notices).
- If BEFORE_SHA is missing/zero (first push, force push), falls back to
  submitting every URL in sitemap.xml (bounded, currently 11).
- Waits until the key file is live on GitHub Pages before submitting,
  so Bing can verify ownership on first contact.
- INDEXNOW_DRY_RUN=1 prints the payload without sending anything.
- INDEXNOW_URLS="https://... https://..." submits exactly those URLs
  (manual one-off test / workflow_dispatch).
"""
import glob
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request

HOST = "mikaelmeyer1-commits.github.io"
BASE = f"https://{HOST}"
ENDPOINT = "https://www.bing.com/indexnow"
REDIRECT_DIRS = {"ab650", "m365"}  # printed-address redirects, not content
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def find_key():
    for path in sorted(glob.glob(os.path.join(ROOT, "*.txt"))):
        name = os.path.splitext(os.path.basename(path))[0]
        if re.fullmatch(r"[0-9a-f]{32}", name):
            content = open(path, encoding="utf-8").read().strip()
            if content == name:
                return name
    sys.exit("IndexNow: no valid <32-hex>.txt key file at repo root")


def changed_paths():
    override = os.environ.get("CHANGED_FILES", "").strip()
    if override:
        return [p.strip() for p in override.splitlines() if p.strip()]
    before = os.environ.get("BEFORE_SHA", "").strip()
    after = os.environ.get("AFTER_SHA", "").strip() or "HEAD"
    if not before or set(before) == {"0"}:
        return None  # signal: fall back to sitemap
    out = subprocess.run(
        ["git", "-C", ROOT, "diff", "--name-status", "-M", before, after],
        capture_output=True, text=True)
    if out.returncode != 0:
        print(f"git diff failed ({out.stderr.strip()}); falling back to sitemap")
        return None
    paths = []
    for line in out.stdout.splitlines():
        parts = line.split("\t")
        paths.extend(parts[1:])  # renames: old and new path both notified
    return paths


def paths_to_urls(paths):
    urls = []
    for p in paths:
        p = p.strip().lstrip("./")
        if p == "index.html":
            url = BASE + "/"
        elif p.endswith("/index.html"):
            directory = p[: -len("/index.html")]
            if directory.split("/")[0] in REDIRECT_DIRS:
                continue
            url = f"{BASE}/{directory}/"
        else:
            continue  # only content pages are submitted
        if url not in urls:
            urls.append(url)
    return urls


def sitemap_urls():
    sitemap = open(os.path.join(ROOT, "sitemap.xml"), encoding="utf-8").read()
    return re.findall(r"<loc>([^<]+)</loc>", sitemap)


def wait_for_key_file(key, timeout=300):
    url = f"{BASE}/{key}.txt"
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=15) as resp:
                if resp.status == 200 and resp.read().decode().strip() == key:
                    print(f"Key file live: {url}")
                    return True
        except Exception:
            pass
        print("Key file not live yet (Pages deploy in progress), waiting 15s...")
        time.sleep(15)
    print(f"WARNING: key file not confirmed live after {timeout}s; submitting anyway")
    return False


def submit(key, urls):
    payload = {
        "host": HOST,
        "key": key,
        "keyLocation": f"{BASE}/{key}.txt",
        "urlList": urls,
    }
    if os.environ.get("INDEXNOW_DRY_RUN") == "1":
        print("DRY RUN, would POST to", ENDPOINT)
        print(json.dumps(payload, indent=2))
        return 0
    wait_for_key_file(key)
    data = json.dumps(payload).encode()
    for attempt in range(1, 4):
        req = urllib.request.Request(
            ENDPOINT, data=data,
            headers={"Content-Type": "application/json; charset=utf-8"})
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                print(f"IndexNow accepted: HTTP {resp.status} "
                      f"({len(urls)} URL(s) submitted to Bing, shared with "
                      f"participating engines)")
                return 0
        except urllib.error.HTTPError as e:
            body = e.read().decode(errors="replace").strip()
            print(f"IndexNow HTTP {e.code} (attempt {attempt}/3): {body}")
            if e.code in (400, 422):
                return 1  # malformed request / URLs not matching host: no retry
            time.sleep(20 * attempt)  # 403 key not yet verified, 429, 5xx: retry
        except Exception as e:
            print(f"IndexNow request failed (attempt {attempt}/3): {e}")
            time.sleep(20 * attempt)
    print("IndexNow submission failed after 3 attempts (non-blocking for Pages)")
    return 1


def main():
    key = find_key()
    manual = os.environ.get("INDEXNOW_URLS", "").strip()
    if manual:
        urls = [u for u in re.split(r"[\s,]+", manual) if u]
    else:
        paths = changed_paths()
        urls = sitemap_urls() if paths is None else paths_to_urls(paths)
    if not urls:
        print("IndexNow: no content page changed in this push; nothing to submit.")
        return 0
    print("IndexNow URLs to submit:")
    for u in urls:
        print(" -", u)
    return submit(key, urls)


if __name__ == "__main__":
    sys.exit(main())
