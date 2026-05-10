# SEO Content Workspace — Hoa Xuân Fashion

Không gian làm việc cá nhân Claude Code chứa skill `seo-content-publisher` tự động hóa toàn bộ pipeline SEO content cho blog Hoa Xuân Fashion: research keyword → outline → viết bài Google Doc → đăng web app → quản lý qua Google Sheet.

## Một thao tác duy nhất

```
/seo-publish "cách phối chân váy hoa mùa xuân"
```

Skill sẽ tự:

1. Cào Google autocomplete + related searches để mở rộng keyword
2. Phân tích search intent + chọn content type (how-to / listicle / trend / styling / review / care / behind-scenes)
3. Sinh outline theo SEO + AEO checklist
4. Viết bài hoàn chỉnh, lưu vào Google Doc
5. Convert sang HTML + đăng lên `https://resilient-expression-production-1149.up.railway.app/blog/<slug>` qua API
6. Append 1 row mới vào Google Sheet quản lý (STT, Ngày đăng, Keyword, Tiêu đề, Link Doc, Content Status, Web Status, Link Web, Notes)
7. Lưu artifact (`keywords.json`, `outline.md`, `article.md`, `publish_log.json`) vào `outputs/runs/`

Mode autonomous: `/seo-publish --from-queue` đọc keyword `Pending` từ Sheet rồi xử lý hết.

## Cấu trúc workspace

```
seo-content-workspace/
├── README.md                         # File này
├── SETUP.md                          # 1-time setup guide
├── .gitignore
├── .claude/skills/seo-content-publisher/   # Skill chính (multi-file)
│   ├── SKILL.md
│   ├── scripts/                      # 14 module Python
│   ├── references/                   # SEO/AEO checklist, API spec
│   ├── assets/                       # Templates + prompts
│   ├── config/                       # settings + categories seed
│   └── outputs/runs/                 # Artifact mỗi lần chạy
├── conversations/                    # Lịch sử chat /export (.txt)
└── outputs/                          # Mirror outputs từ skill runs
```

## Setup nhanh

Xem `SETUP.md` để hướng dẫn chi tiết. Tóm tắt:

```powershell
pip install google-api-python-client google-auth google-auth-oauthlib requests beautifulsoup4 markdown python-slugify
```

1. Tạo Service Account Google → tải JSON → lưu vào `C:\Users\yingt\.claude\secrets\hoa-xuan-sa.json`
2. Tạo folder Drive "Hoa Xuan Blog" → share Editor cho email service account → copy folder ID
3. Copy `config/settings.example.json` → `config/settings.json`, điền giá trị
4. Chạy lần đầu: `python -m scripts.seed_categories`

## Tiêu chí BTVN đáp ứng

| # | Yêu cầu | Đáp ứng tại |
|---|---|---|
| 1 | Workspace là GitHub repo | Toàn bộ folder này (`git init` + push) |
| 2 | File .txt export lịch sử trò chuyện | `conversations/` (chạy `/export` trong Claude Code) |
| 3 | Skill có nhiều files/folders bên cạnh SKILL.md | `.claude/skills/seo-content-publisher/{scripts,references,assets,config,outputs}` |

## Lệnh tham khảo

| Lệnh | Việc |
|---|---|
| `/seo-publish <topic>` | Pipeline đầy đủ với topic chỉ định |
| `/seo-publish --from-queue` | Pick keyword `Pending` từ Sheet |
| `python -m scripts.seed_categories` | Tạo 7 categories + Sheet (lần đầu) |
| `python -m scripts.auth_webapp` | Test login web app |
| `python -m scripts.auth_google` | Test Service Account |
