"""Create + populate a Google Doc in shared Drive folder."""
from __future__ import annotations

import re

from .auth_google import GoogleClients
from .utils import load_settings, log, retry


def _create_empty_doc(g: GoogleClients, title: str, folder_id: str) -> str:
    metadata = {
        "name": title,
        "mimeType": "application/vnd.google-apps.document",
        "parents": [folder_id],
    }
    doc = g.drive.files().create(body=metadata, fields="id").execute()
    return doc["id"]


def _md_to_requests(markdown_body: str) -> list[dict]:
    """Convert Markdown to Google Docs batchUpdate requests.

    Strategy: insert plain text first at index 1, then apply heading + bold
    styling via updateParagraphStyle / updateTextStyle ranges.
    """
    lines = markdown_body.splitlines()

    text_blocks: list[tuple[str, str]] = []  # (style, content_line_with_newline)
    for raw in lines:
        line = raw.rstrip()
        if line.startswith("# "):
            text_blocks.append(("HEADING_1", line[2:].strip() + "\n"))
        elif line.startswith("## "):
            text_blocks.append(("HEADING_2", line[3:].strip() + "\n"))
        elif line.startswith("### "):
            text_blocks.append(("HEADING_3", line[4:].strip() + "\n"))
        elif line.startswith("> "):
            text_blocks.append(("QUOTE", line[2:].strip() + "\n"))
        elif line.startswith(("- ", "* ")):
            text_blocks.append(("BULLET", line[2:].strip() + "\n"))
        elif re.match(r"^\d+\.\s", line):
            text_blocks.append(("NUMBERED", re.sub(r"^\d+\.\s", "", line) + "\n"))
        elif line.strip() == "":
            text_blocks.append(("NORMAL", "\n"))
        else:
            text_blocks.append(("NORMAL", line + "\n"))

    full_text = "".join(b[1] for b in text_blocks)
    if not full_text.endswith("\n"):
        full_text += "\n"

    requests: list[dict] = [
        {"insertText": {"location": {"index": 1}, "text": full_text}},
    ]

    cursor = 1
    for style, content in text_blocks:
        length = len(content)
        if length == 0:
            continue
        start, end = cursor, cursor + length
        if style.startswith("HEADING"):
            requests.append({
                "updateParagraphStyle": {
                    "range": {"startIndex": start, "endIndex": end},
                    "paragraphStyle": {"namedStyleType": style},
                    "fields": "namedStyleType",
                }
            })
        elif style == "QUOTE":
            requests.append({
                "updateParagraphStyle": {
                    "range": {"startIndex": start, "endIndex": end},
                    "paragraphStyle": {"namedStyleType": "NORMAL_TEXT", "indentStart": {"magnitude": 36, "unit": "PT"}},
                    "fields": "namedStyleType,indentStart",
                }
            })
        elif style == "BULLET":
            requests.append({
                "createParagraphBullets": {
                    "range": {"startIndex": start, "endIndex": end},
                    "bulletPreset": "BULLET_DISC_CIRCLE_SQUARE",
                }
            })
        elif style == "NUMBERED":
            requests.append({
                "createParagraphBullets": {
                    "range": {"startIndex": start, "endIndex": end},
                    "bulletPreset": "NUMBERED_DECIMAL_NESTED",
                }
            })
        cursor = end

    return requests


def create_doc(g: GoogleClients, title: str, markdown_body: str) -> tuple[str, str]:
    settings = load_settings()
    folder_id = settings["drive_folder_id"]
    if not folder_id or folder_id.startswith("PASTE_"):
        raise RuntimeError("drive_folder_id not configured. See SETUP.md.")

    log.info("Creating Google Doc: %s", title)
    doc_id = retry(lambda: _create_empty_doc(g, title, folder_id), label="drive.create_doc")

    requests = _md_to_requests(markdown_body)
    retry(
        lambda: g.docs.documents().batchUpdate(documentId=doc_id, body={"requests": requests}).execute(),
        label="docs.batchUpdate",
    )

    share_link = f"https://docs.google.com/document/d/{doc_id}/edit"
    log.info("Doc created: %s", share_link)
    return doc_id, share_link
