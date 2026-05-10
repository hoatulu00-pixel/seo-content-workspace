---
name: seo-content-publisher
description: Tự động hóa toàn bộ pipeline SEO content cho blog Hoa Xuân Fashion — research keyword, viết bài Google Doc, đăng web app, quản lý Google Sheet. Trigger bằng `/seo-publish <topic>` hoặc khi user nói "viết bài SEO", "đăng blog Hoa Xuân", "tạo content cho blog fashion", "research keyword + đăng bài". Mode autonomous với `--from-queue` đọc keyword Pending từ Sheet.
version: 1.0.0
---

# SEO Content Publisher — Hoa Xuân Fashion

Skill tự động hóa pipeline content marketing cho blog https://resilient-expression-production-1149.up.railway.app/blog. Mục tiêu: 1 thao tác → bài viết hoàn chỉnh đăng lên web + lưu vết quản lý.

## Khi nào kích hoạt

Activate skill khi user:
- Gọi `/seo-publish <topic>` hoặc `/seo-publish --from-queue`
- Yêu cầu "viết bài SEO cho [topic]", "đăng blog Hoa Xuân về X", "research keyword X"
- Hỏi "lên content cho blog fashion tuần này"

## Trước khi chạy lần đầu

Kiểm tra `config/settings.json` đã tồn tại chưa. Nếu chưa → hướng dẫn user làm theo `SETUP.md` ở root workspace. Nếu `tracker_sheet_id` rỗng → chạy `python -m scripts.seed_categories` trước.

## Workflow chính (orchestrator: `scripts/publish.py`)

Khi user gọi `/seo-publish <topic>`:

1. **Parse args**: lấy `<topic>`. Nếu có flag `--from-queue` → đọc 1 row `Content Status = Pending` từ tracker Sheet thay vì topic.

2. **Auth setup**:
   - Web app: chạy `auth_webapp.login()` → cache JWT vào `.cache/webapp_token.json`
   - Google: chạy `auth_google.get_clients()` → trả `(docs, sheets, drive)` services

3. **Research** (`keyword_research.py`):
   - Cào Google autocomplete cho topic + 3 biến thể câu hỏi ("là gì", "cách", "tại sao")
   - Cào "People also ask" + related searches
   - Trả `{primary_keyword, secondary_keywords[], questions[]}`

4. **Intent + Content type** (`intent_analyzer.py`, `category_classifier.py`):
   - Phân tích intent: informational / commercial / transactional / navigational
   - Map sang 1 trong 7 content types (xem `references/content_types.md`)
   - Lấy `category_id` tương ứng từ web app (cache trong settings)

5. **Outline** (`outline_generator.py`):
   - Load template `assets/article_templates/<content_type>.md`
   - Sinh outline H1-H3 theo cấu trúc SEO + AEO (xem `references/seo_checklist.md`, `references/aeo_guidelines.md`)
   - Lưu `outputs/runs/<date>_<slug>/outline.md`

6. **Write content** (`content_writer.py`):
   - Tạo bài Markdown đầy đủ: meta description (150-160 ký tự), TL;DR 40-60 từ, body theo outline, FAQ section, internal anchor links
   - Yêu cầu bắt buộc:
     - Title ≤60 ký tự, có primary keyword
     - H1 unique, H2 chứa secondary keywords
     - Đoạn đầu trả lời thẳng câu hỏi chính trong 40-60 từ (AEO)
     - Mỗi 300 từ có 1 heading
     - Có FAQ section ≥3 câu cuối bài
     - Alt text mô tả cho ảnh
     - 1-2 internal links sang category hoặc bài khác
   - Lưu `outputs/runs/<date>_<slug>/article.md`

7. **Google Doc** (`google_doc_writer.py`):
   - Tạo Doc trong folder Drive (settings.drive_folder_id) với title = bài title
   - Insert nội dung formatted (headings → Heading 1/2/3 styles, bold, lists)
   - Trả `doc_id` + share link

8. **Publish web** (`webapp_publisher.py`):
   - Convert Markdown → HTML qua `markdown_to_html.py`
   - Upload cover image qua `POST /upload` nếu article có frontmatter `cover_image`
   - POST `/posts` với payload `{title, content (HTML), excerpt, cover_image_url, category_id, is_published: true}`
   - Lấy `slug` từ response, build URL = `<blog_url_prefix>/<slug>`

9. **Tracker Sheet** (`sheet_tracker.py`):
   - Append row mới vào tracker Sheet với 9 cột:
     `STT | Ngày đăng | Keyword | Tiêu đề bài viết | Link Google Doc | Content Status | Web Status | Link Web | Notes`
   - Content Status = `Done` nếu Doc tạo xong; Web Status = `Published` nếu POST /posts thành công
   - Nếu fail bước nào → ghi status `Failed` + note error vào cột `Notes` để admin chỉnh

10. **Save artifacts**:
    - Lưu `keywords.json`, `outline.md`, `article.md`, `publish_log.json` vào `outputs/runs/<date>_<slug>/`
    - In summary cho user: link Doc, link Web, link Sheet row

## Mode autonomous (`--from-queue`)

```
/seo-publish --from-queue
```

`sheet_tracker.read_queue()` lấy row đầu tiên có `Content Status = Pending` → dùng cell `Keyword` làm topic → chạy step 3-10. Cập nhật ngược về row đó (không append mới). Admin có thể pre-fill nhiều row Pending để skill chạy lần lượt.

## Thực thi

```bash
cd .claude/skills/seo-content-publisher
python -m scripts.publish "<topic>"           # Mode chỉ định
python -m scripts.publish --from-queue        # Mode autonomous
```

Skill mặc định gọi `python -m scripts.publish`. Nếu Python không có sẵn dependency, nhắc user `pip install` theo `SETUP.md`.

## Files trong skill

- `scripts/` — 14 module Python (orchestrator + auth + research + write + publish + tracker + seed)
- `references/` — 6 doc: SEO checklist, AEO guidelines, content types, API spec, Google setup, Sheet schema
- `assets/article_templates/` — 7 template (how_to, listicle, trend_report, styling_guide, product_review, care_guide, behind_scenes)
- `assets/prompts/` — 3 prompt template (intent, outline, writing)
- `config/` — settings.example.json + categories_seed.json
- `outputs/runs/` — artifact mỗi lần chạy

## Error handling

- Nếu auth web app fail → in lỗi, gợi ý kiểm tra `webapp_email/password` trong settings
- Nếu Drive permission deny → gợi ý share folder cho service account email
- Nếu keyword scrape rỗng → fallback dùng topic gốc + Claude reasoning sinh keywords
- Mọi lỗi đều ghi vào row Sheet (status `Failed` + Notes) để không mất dấu
