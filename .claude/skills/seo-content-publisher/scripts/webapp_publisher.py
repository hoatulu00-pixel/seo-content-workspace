"""Publish article to Hoa Xuan Fashion web app."""
from __future__ import annotations

from pathlib import Path

import requests

from .auth_webapp import auth_headers, login
from .markdown_to_html import to_html
from .utils import load_settings, log, retry


def upload_image(local_path: str | Path) -> str | None:
    if not local_path:
        return None
    fp = Path(local_path)
    if not fp.exists():
        log.warning("Cover image %s not found, skipping", fp)
        return None
    token, base = login()
    with fp.open("rb") as f:
        files = {"file": (fp.name, f, "image/jpeg")}
        r = requests.post(f"{base}/upload", files=files, headers=auth_headers(token), timeout=60)
    r.raise_for_status()
    url = r.json()["url"]
    log.info("Uploaded cover image: %s", url)
    return url


def publish_post(meta: dict, body_md: str, category_id: int) -> dict:
    settings = load_settings()
    blog_url_prefix = settings["blog_url_prefix"].rstrip("/")
    token, base = login()

    cover_url = meta.get("cover_image") or ""
    if cover_url and not cover_url.startswith("http"):
        cover_url = upload_image(cover_url) or ""

    html = to_html(body_md)
    payload = {
        "title": meta["title"],
        "content": html,
        "excerpt": meta.get("excerpt", "")[:500],
        "cover_image_url": cover_url or None,
        "category_id": category_id,
        "is_published": settings.get("defaults", {}).get("is_published_on_create", True),
    }

    log.info("POST /posts (category_id=%s, title=%s)", category_id, meta["title"][:50])

    def _post():
        r = requests.post(f"{base}/posts", json=payload, headers=auth_headers(token), timeout=60)
        if r.status_code == 401:
            new_token, _ = login(force_refresh=True)
            r = requests.post(f"{base}/posts", json=payload, headers=auth_headers(new_token), timeout=60)
        r.raise_for_status()
        return r.json()

    post = retry(_post, label="posts.create")
    web_url = f"{blog_url_prefix}/{post['slug']}"
    log.info("Published: %s", web_url)
    return {"post_id": post["id"], "slug": post["slug"], "web_url": web_url, "raw": post}
