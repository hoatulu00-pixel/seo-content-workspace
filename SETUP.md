# Setup Guide — `seo-content-publisher`

Hướng dẫn 1-time setup. Sau khi xong các bước này, gọi `/seo-publish <topic>` là chạy hoàn toàn tự động.

## 1. Cài Python dependencies

```powershell
pip install google-api-python-client google-auth google-auth-oauthlib google-auth-httplib2 requests beautifulsoup4 markdown python-slugify
```

## 2. Tạo Service Account Google

1. Mở https://console.cloud.google.com/ → tạo project mới (vd `hoa-xuan-blog`)
2. **APIs & Services → Library** → enable 3 API:
   - Google Docs API
   - Google Sheets API
   - Google Drive API
3. **APIs & Services → Credentials → Create Credentials → Service Account**:
   - Tên: `hoa-xuan-publisher`
   - Role: skip (không cần)
4. Vào Service Account vừa tạo → tab **Keys → Add Key → JSON** → tải file về
5. Đổi tên thành `hoa-xuan-sa.json` → lưu vào `C:\Users\yingt\.claude\secrets\hoa-xuan-sa.json`
6. Copy email service account (dạng `hoa-xuan-publisher@<project>.iam.gserviceaccount.com`) — cần ở bước 3

## 3. Tạo & share Drive folder

1. Mở https://drive.google.com → tạo folder mới `Hoa Xuan Blog`
2. Click chuột phải → **Share** → paste email service account → quyền **Editor** → Send
3. Mở folder, copy ID từ URL: `https://drive.google.com/drive/folders/<FOLDER_ID>`

## 4. Điền `settings.json`

```powershell
cd "C:\Users\yingt\Downloads\Claude Code (SEONGON)\seo-content-workspace\.claude\skills\seo-content-publisher\config"
copy settings.example.json settings.json
```

Mở `settings.json` và điền:

```json
{
  "service_account_path": "C:/Users/yingt/.claude/secrets/hoa-xuan-sa.json",
  "drive_folder_id": "<FOLDER_ID_TỪ_BƯỚC_3>",
  "tracker_sheet_id": "",
  "webapp_base_url": "https://resilient-expression-production-1149.up.railway.app",
  "webapp_email": "admin@hoaxuan.com",
  "webapp_password": "HoaXuan2024!",
  "blog_url_prefix": "https://resilient-expression-production-1149.up.railway.app/blog"
}
```

`tracker_sheet_id` để rỗng — script seed sẽ tạo Sheet mới và in ID ra để bạn paste vào.

## 5. Test auth

```powershell
cd "C:\Users\yingt\Downloads\Claude Code (SEONGON)\seo-content-workspace\.claude\skills\seo-content-publisher"
python -m scripts.auth_webapp
python -m scripts.auth_google
```

Cả 2 phải in success message và không lỗi.

## 6. Seed categories + Sheet

```powershell
python -m scripts.seed_categories
```

Script sẽ:
- POST tạo 7 categories trên Hoa Xuân Fashion
- Tạo Google Sheet "Hoa Xuan Blog Tracker" với 9 cột header
- Share Sheet về email cá nhân của bạn (`hoatulu00@gmail.com`)
- In ra `tracker_sheet_id` — paste vào `settings.json` rồi **lưu lại**

## 7. Khởi tạo Git repo

```powershell
cd "C:\Users\yingt\Downloads\Claude Code (SEONGON)\seo-content-workspace"
git init
git add .
git commit -m "init: SEO content workspace"
gh repo create seo-content-workspace --public --source=. --push
```

(`.gitignore` đã loại trừ secrets / settings.json / token cache)

## 8. Test pipeline

Trong Claude Code:

```
/seo-publish "cách phối chân váy hoa mùa xuân"
```

Kiểm tra:
- ✅ Google Sheet có 1 row mới đầy đủ link Doc + link Web
- ✅ `https://resilient-expression-production-1149.up.railway.app/blog/<slug>` hiển thị bài
- ✅ `outputs/runs/<date>_<slug>/` có 4 file artifact

## 9. Export conversation (BTVN #2)

Trong Claude Code: `/export` → save vào `conversations/` dạng `.txt`.

## Troubleshooting

| Lỗi | Cách xử |
|---|---|
| `403 forbidden` khi tạo Doc | Folder Drive chưa share Editor cho service account email |
| `401 unauthorized` từ web app | Sai password trong settings.json hoặc admin user bị xóa |
| `category_id` null | Chưa chạy `seed_categories.py` |
| Keyword scraper trả empty | Google chặn IP — đợi 5 phút hoặc dùng VPN |
