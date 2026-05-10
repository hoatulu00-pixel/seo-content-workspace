"""Google Sheets tracker — append/update rows."""
from __future__ import annotations

from datetime import datetime

from .auth_google import GoogleClients, get_clients
from .utils import load_settings, log, retry, save_settings

TAB = "Posts"
HEADER = ["STT", "Ngày đăng", "Keyword", "Tiêu đề bài viết", "Link Google Doc",
          "Content Status", "Web Status", "Link Web", "Notes"]


def _ensure_sheet_id() -> str:
    settings = load_settings()
    sheet_id = settings.get("tracker_sheet_id", "").strip()
    if not sheet_id:
        raise RuntimeError("tracker_sheet_id not set. Run: python -m scripts.seed_categories")
    return sheet_id


def create_tracker_sheet(g: GoogleClients) -> str:
    """Create the tracker spreadsheet inside Drive folder, write headers, share with user. Returns sheet_id."""
    settings = load_settings()
    folder_id = settings["drive_folder_id"]
    if not folder_id or folder_id.startswith("PASTE_"):
        raise RuntimeError("drive_folder_id not set in settings.json")

    metadata = {
        "name": "Hoa Xuan Blog Tracker",
        "mimeType": "application/vnd.google-apps.spreadsheet",
        "parents": [folder_id],
    }
    sf = g.drive.files().create(body=metadata, fields="id").execute()
    sheet_id = sf["id"]

    spreadsheet = g.sheets.spreadsheets().get(spreadsheetId=sheet_id).execute()
    default_sheet_id = spreadsheet["sheets"][0]["properties"]["sheetId"]
    g.sheets.spreadsheets().batchUpdate(
        spreadsheetId=sheet_id,
        body={"requests": [{"updateSheetProperties": {
            "properties": {"sheetId": default_sheet_id, "title": TAB},
            "fields": "title",
        }}]},
    ).execute()

    g.sheets.spreadsheets().values().update(
        spreadsheetId=sheet_id,
        range=f"{TAB}!A1:I1",
        valueInputOption="RAW",
        body={"values": [HEADER]},
    ).execute()

    g.sheets.spreadsheets().batchUpdate(
        spreadsheetId=sheet_id,
        body={"requests": [
            {"repeatCell": {
                "range": {"sheetId": default_sheet_id, "startRowIndex": 0, "endRowIndex": 1},
                "cell": {"userEnteredFormat": {
                    "textFormat": {"bold": True},
                    "backgroundColor": {"red": 0.95, "green": 0.85, "blue": 0.9},
                }},
                "fields": "userEnteredFormat(textFormat,backgroundColor)",
            }},
            {"updateSheetProperties": {
                "properties": {"sheetId": default_sheet_id, "gridProperties": {"frozenRowCount": 1}},
                "fields": "gridProperties.frozenRowCount",
            }},
        ]},
    ).execute()

    share_email = settings.get("share_sheet_with_email")
    if share_email:
        try:
            g.drive.permissions().create(
                fileId=sheet_id,
                body={"type": "user", "role": "writer", "emailAddress": share_email},
                sendNotificationEmail=True,
                fields="id",
            ).execute()
            log.info("Shared sheet with %s", share_email)
        except Exception as e:  # noqa: BLE001
            log.warning("Share sheet failed: %s", e)

    settings["tracker_sheet_id"] = sheet_id
    settings["tracker_sheet_url"] = f"https://docs.google.com/spreadsheets/d/{sheet_id}/edit"
    save_settings(settings)
    log.info("Tracker sheet created: %s", settings["tracker_sheet_url"])
    return sheet_id


def _get_clients() -> GoogleClients:
    return get_clients()


def next_stt(g: GoogleClients, sheet_id: str) -> int:
    r = g.sheets.spreadsheets().values().get(
        spreadsheetId=sheet_id, range=f"{TAB}!A2:A",
    ).execute()
    rows = r.get("values", [])
    return len(rows) + 1


def append_row(keyword: str, title: str, doc_link: str,
               content_status: str, web_status: str, web_link: str,
               notes: str = "") -> int:
    sheet_id = _ensure_sheet_id()
    g = _get_clients()
    stt = next_stt(g, sheet_id)
    today = datetime.now().strftime("%Y-%m-%d")
    row = [stt, today, keyword, title, doc_link, content_status, web_status, web_link, notes]

    retry(
        lambda: g.sheets.spreadsheets().values().append(
            spreadsheetId=sheet_id,
            range=f"{TAB}!A:I",
            valueInputOption="USER_ENTERED",
            insertDataOption="INSERT_ROWS",
            body={"values": [row]},
        ).execute(),
        label="sheets.append",
    )
    log.info("Tracker row #%d appended", stt)
    return stt


def update_row(stt: int, **fields) -> None:
    """Update specific cells of an existing row identified by STT."""
    sheet_id = _ensure_sheet_id()
    g = _get_clients()

    r = g.sheets.spreadsheets().values().get(spreadsheetId=sheet_id, range=f"{TAB}!A2:A").execute()
    rows = r.get("values", [])
    target_row = None
    for idx, row in enumerate(rows, start=2):
        if row and str(row[0]) == str(stt):
            target_row = idx
            break
    if not target_row:
        log.warning("STT %s not found in tracker", stt)
        return

    col_map = {"date": "B", "keyword": "C", "title": "D", "doc_link": "E",
               "content_status": "F", "web_status": "G", "web_link": "H", "notes": "I"}
    data = []
    for key, val in fields.items():
        if key in col_map:
            data.append({"range": f"{TAB}!{col_map[key]}{target_row}", "values": [[val]]})

    if data:
        g.sheets.spreadsheets().values().batchUpdate(
            spreadsheetId=sheet_id,
            body={"valueInputOption": "USER_ENTERED", "data": data},
        ).execute()
        log.info("Tracker row #%d updated: %s", stt, list(fields.keys()))


def read_queue() -> list[dict]:
    """Return rows with Content Status == 'Pending', sorted by STT."""
    sheet_id = _ensure_sheet_id()
    g = _get_clients()
    r = g.sheets.spreadsheets().values().get(spreadsheetId=sheet_id, range=f"{TAB}!A2:I").execute()
    rows = r.get("values", [])
    queue = []
    for row in rows:
        padded = row + [""] * (9 - len(row))
        if padded[5].strip().lower() == "pending":
            queue.append({
                "stt": int(padded[0]) if padded[0].isdigit() else None,
                "keyword": padded[2],
                "title": padded[3],
                "notes": padded[8],
            })
    return queue
