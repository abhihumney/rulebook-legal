"""Google Drive connector supporting OAuth2, Service Account, and LocalDriveBackend."""

from __future__ import annotations

import hashlib
import io
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal, Protocol, runtime_checkable

from pydantic import BaseModel, Field

from rulebook.config import RulebookSettings

WATCHED_FOLDERS: tuple[str, ...] = (
    "templates",
    "precedents",
    "inbox",
    "for-legal-review",
    "ready-to-send",
    "reviewed-by-legal",
)

DRIVE_SCOPES: list[str] = ["https://www.googleapis.com/auth/drive"]
FOLDER_MIME = "application/vnd.google-apps.folder"
GOOGLE_DOC_MIME = "application/vnd.google-apps.document"
DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
PDF_MIME = "application/pdf"
SUPPORTED_DOC_EXTS: set[str] = {".docx", ".pdf"}


class DriveFileMeta(BaseModel):
    """Metadata for a file stored in Google Drive (or LocalDriveBackend)."""

    file_id: str
    name: str
    mime_type: str = ""
    modified_time: str = ""
    md5_checksum: str = ""
    web_view_link: str = ""
    parents: list[str] = Field(default_factory=list)
    relative_path: str = ""
    trashed: bool = False

    def drive_url(self) -> str:
        """Return canonical clickable Google Drive URL for this file."""
        return self.web_view_link or f"https://drive.google.com/file/d/{self.file_id}/view"


@runtime_checkable
class DriveBackend(Protocol):
    """Abstract interface implemented by GoogleDriveClient and LocalDriveBackend."""

    def ensure_folder(self, name: str, parent_id: str) -> str: ...

    def list_files(self, folder_id: str, *, recursive: bool = False) -> list[DriveFileMeta]: ...

    def download_file(self, file_meta: DriveFileMeta, dest_path: Path) -> Path: ...

    def upload_file(
        self,
        local_path: Path,
        folder_id: str,
        *,
        name: str | None = None,
        existing_file_id: str | None = None,
        mime_type: str | None = None,
    ) -> DriveFileMeta: ...


def _is_supported_drive_file(name: str, mime_type: str) -> bool:
    if name.startswith("~$"):
        return False
    if mime_type == GOOGLE_DOC_MIME:
        return True
    return Path(name).suffix.lower() in SUPPORTED_DOC_EXTS


def _escape_drive_query(value: str) -> str:
    return value.replace("\\", "\\\\").replace("'", "\\'")


def _guess_mime(path: Path, explicit: str | None = None) -> str:
    if explicit:
        return explicit
    ext = path.suffix.lower()
    if ext == ".pdf":
        return PDF_MIME
    if ext == ".docx":
        return DOCX_MIME
    return "application/octet-stream"


class GoogleDriveClient:
    """Google Drive v3 client supporting Service Account and Desktop OAuth2 credentials."""

    def __init__(
        self,
        *,
        auth_mode: Literal["auto", "service_account", "oauth"] = "auto",
        service_account_file: str | Path = "",
        oauth_client_secrets: str | Path = "",
        oauth_token_file: str | Path = "runs/drive_token.json",
        service: Any = None,
    ) -> None:
        self.auth_mode = auth_mode
        self.service_account_file = str(service_account_file).strip()
        self.oauth_client_secrets = str(oauth_client_secrets).strip()
        self.oauth_token_file = Path(oauth_token_file) if str(oauth_token_file).strip() else Path("runs/drive_token.json")
        self._service = service

    @property
    def service(self) -> Any:
        if self._service is None:
            self._service = self._build_service()
        return self._service

    def _resolve_auth_mode(self) -> Literal["service_account", "oauth"]:
        if self.auth_mode == "service_account":
            if not self.service_account_file:
                raise ValueError(
                    "GOOGLE_SERVICE_ACCOUNT_FILE must be set when auth_mode='service_account'."
                )
            return "service_account"
        if self.auth_mode == "oauth":
            return "oauth"
        if self.service_account_file and Path(self.service_account_file).exists():
            return "service_account"
        if self.oauth_client_secrets or self.oauth_token_file.exists():
            return "oauth"
        raise ValueError(
            "No Google Drive credentials configured. Set GOOGLE_SERVICE_ACCOUNT_FILE or "
            "GOOGLE_OAUTH_CLIENT_SECRETS (or pass --local-root for offline local sync)."
        )

    def _build_service(self) -> Any:
        try:
            from google.auth.transport.requests import Request
            from google.oauth2 import service_account
            from google.oauth2.credentials import Credentials
            from google_auth_oauthlib.flow import InstalledAppFlow
            from googleapiclient.discovery import build
        except ImportError as exc:
            raise RuntimeError(
                "Google Drive dependencies are not installed. Run: uv sync --extra drive"
            ) from exc

        mode = self._resolve_auth_mode()
        if mode == "service_account":
            sa_path = Path(self.service_account_file)
            if not sa_path.exists():
                raise FileNotFoundError(f"Service account key file not found: {sa_path}")
            creds = service_account.Credentials.from_service_account_file(
                str(sa_path),
                scopes=DRIVE_SCOPES,
            )
            return build("drive", "v3", credentials=creds, cache_discovery=False)

        creds = None
        if self.oauth_token_file.exists():
            creds = Credentials.from_authorized_user_file(
                str(self.oauth_token_file),
                DRIVE_SCOPES,
            )

        if not creds or not creds.valid:
            if creds and creds.expired and creds.refresh_token:
                creds.refresh(Request())
            else:
                if not self.oauth_client_secrets:
                    raise ValueError(
                        "GOOGLE_OAUTH_CLIENT_SECRETS is required for initial OAuth2 sign-in."
                    )
                secrets_path = Path(self.oauth_client_secrets)
                if not secrets_path.exists():
                    raise FileNotFoundError(f"OAuth client secrets file not found: {secrets_path}")
                flow = InstalledAppFlow.from_client_secrets_file(
                    str(secrets_path),
                    DRIVE_SCOPES,
                )
                creds = flow.run_local_server(port=0)

            self.oauth_token_file.parent.mkdir(parents=True, exist_ok=True)
            self.oauth_token_file.write_text(creds.to_json(), encoding="utf-8")

        return build("drive", "v3", credentials=creds, cache_discovery=False)

    def _list_raw_children(self, folder_id: str, *, extra_query: str = "") -> list[dict[str, Any]]:
        q_parts = [f"'{_escape_drive_query(folder_id)}' in parents", "trashed = false"]
        if extra_query:
            q_parts.append(extra_query)
        query = " and ".join(q_parts)

        items: list[dict[str, Any]] = []
        page_token: str | None = None
        while True:
            resp = (
                self.service.files()
                .list(
                    q=query,
                    spaces="drive",
                    fields=(
                        "nextPageToken, files(id, name, mimeType, modifiedTime, "
                        "md5Checksum, webViewLink, parents, trashed)"
                    ),
                    pageToken=page_token,
                    supportsAllDrives=True,
                    includeItemsFromAllDrives=True,
                )
                .execute()
            )
            items.extend(resp.get("files", []))
            page_token = resp.get("nextPageToken")
            if not page_token:
                break
        return items

    def ensure_folder(self, name: str, parent_id: str) -> str:
        """Find an existing subfolder by name under parent_id, or create it."""
        folders = self._list_raw_children(
            parent_id,
            extra_query=f"mimeType = '{FOLDER_MIME}'",
        )
        target_low = name.strip().lower()
        for f in folders:
            if str(f.get("name", "")).strip().lower() == target_low:
                return str(f["id"])

        created = (
            self.service.files()
            .create(
                body={
                    "name": name,
                    "mimeType": FOLDER_MIME,
                    "parents": [parent_id],
                },
                fields="id",
                supportsAllDrives=True,
            )
            .execute()
        )
        return str(created["id"])

    def list_files(self, folder_id: str, *, recursive: bool = False) -> list[DriveFileMeta]:
        """List supported contract files (.docx, .pdf, Google Docs) inside folder_id."""
        collected: list[DriveFileMeta] = []

        def _walk(cur_folder_id: str, prefix: str) -> None:
            children = self._list_raw_children(cur_folder_id)
            for item in children:
                if item.get("trashed"):
                    continue
                fid = str(item.get("id", ""))
                fname = str(item.get("name", ""))
                mime = str(item.get("mimeType", ""))
                if mime == FOLDER_MIME:
                    if recursive and fid:
                        sub_prefix = f"{prefix}/{fname}" if prefix else fname
                        _walk(fid, sub_prefix)
                    continue
                if not _is_supported_drive_file(fname, mime):
                    continue
                rel = f"{prefix}/{fname}" if prefix else fname
                web_link = str(item.get("webViewLink", "")) or (
                    f"https://drive.google.com/file/d/{fid}/view"
                )
                collected.append(
                    DriveFileMeta(
                        file_id=fid,
                        name=fname,
                        mime_type=mime,
                        modified_time=str(item.get("modifiedTime", "")),
                        md5_checksum=str(item.get("md5Checksum", "")),
                        web_view_link=web_link,
                        parents=list(item.get("parents", [])),
                        relative_path=rel,
                        trashed=bool(item.get("trashed", False)),
                    )
                )

        _walk(folder_id, "")
        return sorted(collected, key=lambda m: m.relative_path.lower())

    def download_file(self, file_meta: DriveFileMeta, dest_path: Path) -> Path:
        """Download a binary file or export a Google Doc to .docx."""
        try:
            from googleapiclient.http import MediaIoBaseDownload
        except ImportError as exc:
            raise RuntimeError(
                "Google Drive dependencies are not installed. Run: uv sync --extra drive"
            ) from exc

        target = Path(dest_path)
        if file_meta.mime_type == GOOGLE_DOC_MIME and target.suffix.lower() != ".docx":
            target = target.with_suffix(".docx")
        target.parent.mkdir(parents=True, exist_ok=True)

        if file_meta.mime_type == GOOGLE_DOC_MIME:
            request = self.service.files().export_media(
                fileId=file_meta.file_id,
                mimeType=DOCX_MIME,
            )
        else:
            request = self.service.files().get_media(
                fileId=file_meta.file_id,
                supportsAllDrives=True,
            )

        buf = io.BytesIO()
        downloader = MediaIoBaseDownload(buf, request)
        done = False
        while not done:
            _, done = downloader.next_chunk()

        target.write_bytes(buf.getvalue())
        return target

    def upload_file(
        self,
        local_path: Path,
        folder_id: str,
        *,
        name: str | None = None,
        existing_file_id: str | None = None,
        mime_type: str | None = None,
    ) -> DriveFileMeta:
        """Upload a local file to folder_id, updating in place if matching name/ID exists."""
        try:
            from googleapiclient.http import MediaFileUpload
        except ImportError as exc:
            raise RuntimeError(
                "Google Drive dependencies are not installed. Run: uv sync --extra drive"
            ) from exc

        local_path = Path(local_path)
        upload_name = name or local_path.name
        resolved_mime = _guess_mime(local_path, mime_type)

        target_id = existing_file_id
        if not target_id:
            existing = self._list_raw_children(
                folder_id,
                extra_query=f"name = '{_escape_drive_query(upload_name)}'",
            )
            if existing:
                target_id = str(existing[0]["id"])

        media = MediaFileUpload(str(local_path), mimetype=resolved_mime, resumable=False)
        fields = "id, name, mimeType, modifiedTime, md5Checksum, webViewLink, parents, trashed"
        if target_id:
            resp = (
                self.service.files()
                .update(
                    fileId=target_id,
                    body={"name": upload_name},
                    media_body=media,
                    fields=fields,
                    supportsAllDrives=True,
                )
                .execute()
            )
        else:
            resp = (
                self.service.files()
                .create(
                    body={"name": upload_name, "parents": [folder_id]},
                    media_body=media,
                    fields=fields,
                    supportsAllDrives=True,
                )
                .execute()
            )

        fid = str(resp.get("id", ""))
        web_link = str(resp.get("webViewLink", "")) or (
            f"https://drive.google.com/file/d/{fid}/view"
        )
        return DriveFileMeta(
            file_id=fid,
            name=str(resp.get("name", upload_name)),
            mime_type=str(resp.get("mimeType", resolved_mime)),
            modified_time=str(resp.get("modifiedTime", "")),
            md5_checksum=str(resp.get("md5Checksum", "")),
            web_view_link=web_link,
            parents=list(resp.get("parents", [folder_id])),
            relative_path=str(resp.get("name", upload_name)),
            trashed=bool(resp.get("trashed", False)),
        )


class LocalDriveBackend:
    """Offline filesystem-backed DriveBackend for deterministic testing and local dry runs."""

    def __init__(self, root_path: str | Path) -> None:
        self.root_path = Path(root_path).resolve()
        self.root_path.mkdir(parents=True, exist_ok=True)

    def _folder_path(self, folder_id: str) -> Path:
        if not folder_id or folder_id in {"root", "."}:
            return self.root_path
        p = Path(folder_id)
        return p if p.is_absolute() else (self.root_path / folder_id)

    def _file_meta_for(self, path: Path, base_dir: Path) -> DriveFileMeta:
        rel_root = path.relative_to(self.root_path).as_posix()
        rel_folder = path.relative_to(base_dir).as_posix()
        fid = f"local-{hashlib.sha1(rel_root.encode('utf-8')).hexdigest()[:12]}"
        stat = path.stat()
        mtime = datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc).strftime(
            "%Y-%m-%dT%H:%M:%SZ"
        )
        md5 = hashlib.md5(path.read_bytes()).hexdigest()
        return DriveFileMeta(
            file_id=fid,
            name=path.name,
            mime_type=_guess_mime(path),
            modified_time=mtime,
            md5_checksum=md5,
            web_view_link=f"https://drive.google.com/file/d/{fid}/view",
            parents=[str(path.parent)],
            relative_path=rel_folder,
            trashed=False,
        )

    def ensure_folder(self, name: str, parent_id: str) -> str:
        parent = self._folder_path(parent_id)
        folder = parent / name
        folder.mkdir(parents=True, exist_ok=True)
        return str(folder)

    def list_files(self, folder_id: str, *, recursive: bool = False) -> list[DriveFileMeta]:
        base = self._folder_path(folder_id)
        if not base.exists():
            return []
        iterator = base.rglob("*") if recursive else base.iterdir()
        items: list[DriveFileMeta] = []
        for path in sorted(iterator):
            if not path.is_file():
                continue
            mime = _guess_mime(path)
            if not _is_supported_drive_file(path.name, mime):
                continue
            items.append(self._file_meta_for(path, base))
        return items

    def download_file(self, file_meta: DriveFileMeta, dest_path: Path) -> Path:
        src = self._find_by_id(file_meta.file_id)
        if src is None:
            raise FileNotFoundError(f"LocalDriveBackend file not found: {file_meta.file_id}")
        target = Path(dest_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, target)
        return target

    def _find_by_id(self, file_id: str) -> Path | None:
        for path in self.root_path.rglob("*"):
            if not path.is_file():
                continue
            rel_root = path.relative_to(self.root_path).as_posix()
            fid = f"local-{hashlib.sha1(rel_root.encode('utf-8')).hexdigest()[:12]}"
            if fid == file_id:
                return path
        return None

    def upload_file(
        self,
        local_path: Path,
        folder_id: str,
        *,
        name: str | None = None,
        existing_file_id: str | None = None,
        mime_type: str | None = None,
    ) -> DriveFileMeta:
        del mime_type
        local_path = Path(local_path)
        folder = self._folder_path(folder_id)
        folder.mkdir(parents=True, exist_ok=True)
        target = None
        if existing_file_id:
            target = self._find_by_id(existing_file_id)
        if target is None:
            target = folder / (name or local_path.name)
        shutil.copy2(local_path, target)
        return self._file_meta_for(target, folder)


def create_drive_backend(
    settings: RulebookSettings,
    *,
    local_root: str | Path | None = None,
    auth_mode: Literal["auto", "service_account", "oauth"] | None = None,
    service_account_file: str | Path | None = None,
    oauth_client_secrets: str | Path | None = None,
    oauth_token_file: str | Path | None = None,
) -> DriveBackend:
    """Create a LocalDriveBackend (when local_root is set) or a GoogleDriveClient."""
    if local_root is not None:
        return LocalDriveBackend(local_root)
    return GoogleDriveClient(
        auth_mode=auth_mode or settings.drive_auth_mode,
        service_account_file=(
            str(service_account_file)
            if service_account_file is not None
            else settings.drive_service_account_file
        ),
        oauth_client_secrets=(
            str(oauth_client_secrets)
            if oauth_client_secrets is not None
            else settings.drive_oauth_client_secrets
        ),
        oauth_token_file=(
            oauth_token_file
            if oauth_token_file is not None
            else settings.drive_oauth_token_file
        ),
    )
