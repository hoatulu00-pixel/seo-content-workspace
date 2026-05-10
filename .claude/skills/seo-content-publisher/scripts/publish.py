"""Main orchestrator — entry point for /seo-publish.

Usage:
  python -m scripts.publish "<topic>"                 # write 1 article
  python -m scripts.publish --batch 10 "<seed>"       # expand seed → 10 articles
  python -m scripts.publish --topics-file topics.txt  # one topic per line
  python -m scripts.publish --from-queue              # next Pending row from Sheet
  python -m scripts.publish --from-queue --all-pending
"""
from __future__ import annotations

import argparse
import json
import time
import traceback
from datetime import datetime
from pathlib import Path

from . import (
    auth_google,
    category_classifier,
    content_writer,
    google_doc_writer,
    image_processor,
    intent_analyzer,
    keyword_research,
    outline_generator,
    sheet_tracker,
    topic_expander,
    webapp_publisher,
)
from .text_normalizer import normalize_capitalization, sanitize_typography
from .utils import OUTPUTS_DIR, load_settings, log, make_run_dir, parse_frontmatter, rebuild_md, slugify


def run(topic: str, *, queue_stt: int | None = None, with_images: bool = True) -> dict:
    """Execute full pipeline for a single topic. Returns summary dict."""
    summary: dict = {"topic": topic, "started_at": datetime.now().isoformat()}

    if queue_stt:
        sheet_tracker.update_row(queue_stt, content_status="Drafting", web_status="Not yet")

    try:
        log.info("=== STEP 1: Research ===")
        research = keyword_research.research(topic)

        log.info("=== STEP 2: Intent + Content type ===")
        ip = intent_analyzer.analyze(topic, research["secondary_keywords"], research["questions"])
        ctype = category_classifier.classify_content_type(topic, research["secondary_keywords"])
        cat_id = category_classifier.get_category_id(ctype)
        if cat_id is None:
            raise RuntimeError(f"No category_id for content_type={ctype}. Run seed_categories first.")

        brief = {
            "primary_keyword": research["primary_keyword"],
            "secondary_keywords": research["secondary_keywords"],
            "questions": research["questions"],
            "intent": ip["intent"],
            "persona": ip["persona"],
            "target_word_count": 1200 if ctype != "behind_scenes" else 800,
        }
        slug = slugify(brief["primary_keyword"])
        run_dir = make_run_dir(slug)
        (run_dir / "keywords.json").write_text(
            json.dumps({**research, **ip, "content_type": ctype, "category_id": cat_id}, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        summary["run_dir"] = str(run_dir)
        summary["content_type"] = ctype
        summary["category_id"] = cat_id

        log.info("=== STEP 3: Outline ===")
        outline = outline_generator.fallback_outline({**brief})
        (run_dir / "outline.md").write_text(outline, encoding="utf-8")

        log.info("=== STEP 4: Write article ===")
        article_md = content_writer.fallback_article(brief, outline, ctype)
        meta, body, errors = content_writer.validate(article_md)
        if errors:
            log.warning("SEO validation errors: %s", errors)

        if with_images:
            log.info("=== STEP 4b: Images (Pexels + thumbnail + upload) ===")
            try:
                meta, body = image_processor.process(meta, body, run_dir, brief)
            except Exception as e:  # noqa: BLE001
                log.warning("Image processing failed (%s); proceeding without images", e)

        body = sanitize_typography(normalize_capitalization(body))
        meta["title"] = sanitize_typography(meta.get("title", ""))
        meta["excerpt"] = sanitize_typography(meta.get("excerpt", ""))
        article_md = rebuild_md(meta, body)
        (run_dir / "article.md").write_text(article_md, encoding="utf-8")

        log.info("=== STEP 5: Google Doc ===")
        g = auth_google.get_clients()
        doc_id, doc_link = google_doc_writer.create_doc(
            g, meta["title"], body, cover_image_url=meta.get("cover_image") or None,
        )
        summary["doc_id"] = doc_id
        summary["doc_link"] = doc_link

        if queue_stt:
            sheet_tracker.update_row(queue_stt, doc_link=doc_link, content_status="Done")

        log.info("=== STEP 6: Publish to web app ===")
        try:
            pub = webapp_publisher.publish_post(meta, body, cat_id)
            summary["web_url"] = pub["web_url"]
            summary["post_id"] = pub["post_id"]
            web_status = "Published"
            notes = "OK" if not errors else f"SEO warnings: {'; '.join(errors)}"
        except Exception as e:  # noqa: BLE001
            log.error("Publish failed: %s", e)
            summary["web_error"] = str(e)
            pub = {"web_url": ""}
            web_status = "Failed"
            notes = f"Publish error: {e}"

        log.info("=== STEP 7: Update tracker Sheet ===")
        if queue_stt:
            sheet_tracker.update_row(
                queue_stt, title=meta["title"], web_status=web_status,
                web_link=pub.get("web_url", ""), notes=notes,
            )
        else:
            stt = sheet_tracker.append_row(
                keyword=brief["primary_keyword"], title=meta["title"],
                doc_link=doc_link, content_status="Done",
                web_status=web_status, web_link=pub.get("web_url", ""), notes=notes,
            )
            summary["tracker_stt"] = stt

        (run_dir / "publish_log.json").write_text(
            json.dumps(summary, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

        log.info("=== DONE: %s ===", meta.get("title", topic))
        return summary

    except Exception as e:  # noqa: BLE001
        log.error("Pipeline failed: %s\n%s", e, traceback.format_exc())
        if queue_stt:
            sheet_tracker.update_row(queue_stt, content_status="Failed", notes=str(e)[:500])
        summary["error"] = str(e)
        return summary


def run_batch(seed: str, n: int, *, with_images: bool = True, delay_sec: float = 3.0) -> list[dict]:
    log.info("Expanding seed %r into %d sub-topics...", seed, n)
    topics = topic_expander.expand(seed, n)
    log.info("Topics queued: %s", topics)

    results: list[dict] = []
    for i, t in enumerate(topics, start=1):
        log.info("\n========== [%d/%d] %s ==========", i, len(topics), t)
        try:
            res = run(t, with_images=with_images)
        except Exception as e:  # noqa: BLE001
            log.error("Article %d crashed: %s", i, e)
            res = {"topic": t, "error": str(e)}
        results.append(res)
        if i < len(topics):
            time.sleep(delay_sec)
    return results


def run_topics_file(path: Path, *, with_images: bool = True, delay_sec: float = 3.0) -> list[dict]:
    topics = [t.strip() for t in path.read_text(encoding="utf-8").splitlines() if t.strip() and not t.strip().startswith("#")]
    log.info("Loaded %d topics from %s", len(topics), path)
    results: list[dict] = []
    for i, t in enumerate(topics, start=1):
        log.info("\n========== [%d/%d] %s ==========", i, len(topics), t)
        try:
            res = run(t, with_images=with_images)
        except Exception as e:  # noqa: BLE001
            log.error("Article %d crashed: %s", i, e)
            res = {"topic": t, "error": str(e)}
        results.append(res)
        if i < len(topics):
            time.sleep(delay_sec)
    return results


def main() -> None:
    parser = argparse.ArgumentParser(description="SEO content publisher orchestrator")
    parser.add_argument("topic", nargs="?", help="Topic / seed to write about")
    parser.add_argument("--batch", type=int, default=0, help="Expand topic into N articles (default 0 = single)")
    parser.add_argument("--topics-file", type=Path, help="Path to txt file with one topic per line")
    parser.add_argument("--from-queue", action="store_true", help="Pick next Pending row from tracker Sheet")
    parser.add_argument("--all-pending", action="store_true", help="With --from-queue, process all pending rows")
    parser.add_argument("--no-images", action="store_true", help="Skip image fetching (faster, no Pexels key needed)")
    parser.add_argument("--delay", type=float, default=3.0, help="Seconds to wait between batch articles")
    args = parser.parse_args()

    with_images = not args.no_images

    if args.topics_file:
        results = run_topics_file(args.topics_file, with_images=with_images, delay_sec=args.delay)
        print(f"\n=== BATCH SUMMARY: {len(results)} articles ===")
        for r in results:
            mark = "OK " if "web_url" in r else "ERR"
            print(f"  [{mark}] {r.get('topic')} -> {r.get('web_url', r.get('error', ''))}")
        return

    if args.from_queue:
        queue = sheet_tracker.read_queue()
        if not queue:
            print("No Pending rows in tracker Sheet.")
            return
        targets = queue if args.all_pending else queue[:1]
        for item in targets:
            print(f"\n>>> Processing STT={item['stt']} keyword={item['keyword']!r}")
            res = run(item["keyword"], queue_stt=item["stt"], with_images=with_images)
            print(json.dumps(res, ensure_ascii=False, indent=2))
        return

    if not args.topic:
        parser.error("Provide a topic, --batch <seed>, --topics-file, or --from-queue")

    if args.batch and args.batch > 0:
        results = run_batch(args.topic, args.batch, with_images=with_images, delay_sec=args.delay)
        print(f"\n=== BATCH SUMMARY: {len(results)} articles ===")
        for r in results:
            mark = "OK " if "web_url" in r else "ERR"
            print(f"  [{mark}] {r.get('topic')} -> {r.get('web_url', r.get('error', ''))}")
        return

    res = run(args.topic, with_images=with_images)
    print(json.dumps(res, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
