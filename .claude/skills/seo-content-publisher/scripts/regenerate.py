"""Regenerate images + republish every tracker row in place.

For each tracker row:
  1. Extract keyword + slug + old doc_id from the row
  2. Fetch existing post by slug (to get post_id + category_id)
  3. Re-run research → outline → write → fetch deduped images → design thumb
  4. Sanitize typography (em-dash → hyphen), normalize capitalization
  5. Create NEW Google Doc (with cover + body images), delete old Doc
  6. PUT the existing post with new content + cover URL (post_id unchanged → slug + URL preserved)
  7. Update the tracker row with new doc_link
"""
from __future__ import annotations

import json
import re
import time
import traceback
from datetime import datetime
from pathlib import Path

from . import (
    auth_google,
    category_classifier,
    content_writer,
    google_doc_writer,
    image_fetcher,
    image_processor,
    intent_analyzer,
    keyword_research,
    sheet_tracker,
    webapp_publisher,
)
from .text_normalizer import normalize_capitalization, sanitize_typography
from .utils import log, make_run_dir, rebuild_md, slugify


DOC_ID_RE = re.compile(r"/document/d/([a-zA-Z0-9_-]+)")
SLUG_RE = re.compile(r"/blog/([a-zA-Z0-9-]+)")


def _extract_doc_id(url: str) -> str | None:
    m = DOC_ID_RE.search(str(url))
    return m.group(1) if m else None


def _extract_slug(url: str) -> str | None:
    m = SLUG_RE.search(str(url))
    return m.group(1) if m else None


def regenerate_one(row: dict, g) -> dict:
    stt = row["stt"]
    keyword = (row.get("keyword") or "").strip()
    web_url = row.get("web_link") or ""
    old_doc_url = row.get("doc_link") or ""

    if not keyword:
        return {"stt": stt, "status": "skip", "reason": "empty keyword"}

    slug = _extract_slug(web_url)
    existing = webapp_publisher.get_post_by_slug(slug) if slug else None
    if not existing:
        return {"stt": stt, "status": "skip", "reason": f"post not found for slug={slug}"}

    post_id = existing["id"]
    category_id = (existing.get("category") or {}).get("id") or existing.get("category_id")
    if not category_id:
        return {"stt": stt, "status": "skip", "reason": "no category_id"}

    research = keyword_research.research(keyword)
    ip = intent_analyzer.analyze(keyword, research["secondary_keywords"], research["questions"])
    ctype = category_classifier.classify_content_type(keyword, research["secondary_keywords"])

    brief = {
        "primary_keyword": research["primary_keyword"],
        "secondary_keywords": research["secondary_keywords"],
        "questions": research["questions"],
        "intent": ip["intent"],
        "persona": ip["persona"],
        "target_word_count": 1200 if ctype != "behind_scenes" else 800,
    }
    run_dir = make_run_dir(f"regen_{slugify(brief['primary_keyword'])}")

    article_md = content_writer.fallback_article(brief, "", ctype)
    meta, body, _errors = content_writer.validate(article_md)

    meta, body = image_processor.process(meta, body, run_dir, brief)

    body = sanitize_typography(normalize_capitalization(body))
    meta["title"] = sanitize_typography(meta.get("title", ""))
    meta["excerpt"] = sanitize_typography(meta.get("excerpt", ""))

    article_md = rebuild_md(meta, body)
    (run_dir / "article.md").write_text(article_md, encoding="utf-8")

    new_doc_id, new_doc_link = google_doc_writer.create_doc(
        g, meta["title"], body, cover_image_url=meta.get("cover_image") or None,
    )

    old_doc_id = _extract_doc_id(old_doc_url)
    if old_doc_id and old_doc_id != new_doc_id:
        google_doc_writer.delete_doc(g, old_doc_id)

    pub = webapp_publisher.update_post(post_id, meta, body, category_id)

    sheet_tracker.update_row(
        stt,
        title=meta["title"],
        doc_link=new_doc_link,
        content_status="Done",
        web_status="Published",
        web_link=pub["web_url"],
        notes=f"Regenerated {datetime.now().strftime('%Y-%m-%d')}",
    )
    return {"stt": stt, "post_id": post_id, "doc": new_doc_link, "web": pub["web_url"], "status": "ok"}


def main(delay_sec: float = 3.0) -> list[dict]:
    image_fetcher.reset_used()
    g = auth_google.get_clients()

    rows = sheet_tracker.read_all_rows()
    log.info("Found %d tracker rows to regenerate", len(rows))
    results: list[dict] = []
    for i, row in enumerate(rows, start=1):
        log.info("\n========== [%d/%d] STT=%s keyword=%r ==========",
                 i, len(rows), row["stt"], row["keyword"])
        try:
            res = regenerate_one(row, g)
        except Exception as e:  # noqa: BLE001
            log.error("Row %s failed: %s\n%s", row["stt"], e, traceback.format_exc())
            res = {"stt": row["stt"], "status": "error", "reason": str(e)}
        results.append(res)
        if i < len(rows):
            time.sleep(delay_sec)

    print("\n=== REGENERATE SUMMARY ===")
    ok = sum(1 for r in results if r.get("status") == "ok")
    print(f"  ok: {ok}/{len(results)}")
    for r in results:
        if r.get("status") != "ok":
            print(f"  [{r.get('status')}] STT={r['stt']} {r.get('reason', '')}")
    return results


if __name__ == "__main__":
    main()
