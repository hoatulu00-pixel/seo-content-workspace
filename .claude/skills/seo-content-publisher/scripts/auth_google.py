"""Google API auth via Service Account."""
from __future__ import annotations

from dataclasses import dataclass

from google.oauth2 import service_account
from googleapiclient.discovery import build

from .utils import load_settings, log

SCOPES = [
    "https://www.googleapis.com/auth/documents",
    "https://www.googleapis.com/auth/spreadsheets",
    "https://www.googleapis.com/auth/drive",
]


@dataclass
class GoogleClients:
    docs: any  # type: ignore[valid-type]
    sheets: any  # type: ignore[valid-type]
    drive: any  # type: ignore[valid-type]


def get_clients() -> GoogleClients:
    settings = load_settings()
    sa_path = settings["service_account_path"]
    log.info("Loading service account from %s", sa_path)
    creds = service_account.Credentials.from_service_account_file(sa_path, scopes=SCOPES)
    return GoogleClients(
        docs=build("docs", "v1", credentials=creds, cache_discovery=False),
        sheets=build("sheets", "v4", credentials=creds, cache_discovery=False),
        drive=build("drive", "v3", credentials=creds, cache_discovery=False),
    )


if __name__ == "__main__":
    g = get_clients()
    settings = load_settings()
    folder_id = settings.get("drive_folder_id")
    if folder_id:
        result = g.drive.files().list(
            q=f"'{folder_id}' in parents and trashed = false",
            pageSize=5,
            fields="files(id, name, mimeType)",
        ).execute()
        files = result.get("files", [])
        print(f"OK. Folder accessible. Files in folder: {len(files)}")
        for f in files:
            print(f"  - {f['name']} ({f['mimeType']})")
    else:
        print("OK but drive_folder_id not set in settings.json yet.")
