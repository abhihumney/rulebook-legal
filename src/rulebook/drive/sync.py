"""Incremental 6-folder Google Drive sync engine for Rulebook."""

from __future__ import annotations

import logging
import re
import time
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field

from rulebook.config import RulebookSettings
from rulebook.corpus.scanner import scan_corpus
from rulebook.corpus.templates import (
    build_template_profile,
    compute_shingle_hashes,
    enrich_playbook_with_template,
)
from rulebook.corpus.trajectory import (
    enrich_playbook_precedent_links,
    merge_playbooks,
    mine_playbook,
    normalize_drive_url,
)
from rulebook.drive.client import (
    GOOGLE_DOC_MIME,
    WATCHED_FOLDERS,
    DriveBackend,
    DriveFileMeta,
)
from rulebook.llm.client import LLMClient, usage_delta
from rulebook.models import Playbook, ReviewManifest
from rulebook.ooxml.parser import parse_docx
from rulebook.ooxml.sanitizer import sanitize_docx
from rulebook.playbook.pr_engine import maybe_auto_accept_prs
from rulebook.playbook.store import RulebookDB, load_playbook, save_playbook
from rulebook.review.feedback import analyze_feedback
from rulebook.review.redline_agent import review_document

logger = logging.getLogger(__name__)

# Possessive separator quantifiers keep the engine from repartitioning
# separator runs in a crafted filename (WC-14 CodeQL py/redos x2). The
# version groups require a digit so a separator is never consumed and
# then handed back, which preserves the pre-fix stripping semantics.
_WORKFLOW_SUFFIX_RE = re.compile(
    r"(?:[_\-\s]++(?:lawyer(?:[_\-\s]++v\d*|[_\-\s]++\d+|v\d+|\d+)?|ai(?:[_\-\s]++v\d*|[_\-\s]++\d+|v\d+|\d+)?|reviewed|customer[_\-\s]*+ready|legal|edits|final|redline[sd]?|clean|v\d+))+$",
    re.IGNORECASE,
)
_DEAL_VALUE_CURRENCY_RE = re.compile(
    r"(?i)(?:(?<=^)|(?<=[\s_\-(\[]))(?:\$|usd[\s_\-]*|acv[\s_\-]*)(\d+(?:,\d{3})*(?:\.\d+)?)\s*([km])?(?=$|[\s_\-)\]])"
)
_DEAL_VALUE_SUFFIX_RE = re.compile(
    r"(?i)(?:(?<=^)|(?<=[\s_\-(\[]))(\d+(?:\.\d+)?)\s*([km])(?=$|[\s_\-)\]])"
)


class DriveSyncAction(BaseModel):
    """Single action taken (or planned during dry-run) by DriveSyncEngine."""

    folder: str
    action: str
    filename: str
    detail: str = ""
    drive_url: str = ""


class DriveSyncReport(BaseModel):
    """Structured summary of one Drive sync cycle."""

    started_at: str
    completed_at: str
    dry_run: bool = False
    folders: dict[str, str] = Field(default_factory=dict)
    templates_synced: int = 0
    templates_removed: int = 0
    precedents_synced: int = 0
    precedents_mined_deals: list[str] = Field(default_factory=list)
    precedent_links_updated: int = 0
    inbox_reviewed: int = 0
    deferred_inbox_count: int = 0
    ready_uploaded: int = 0
    feedback_processed: int = 0
    prs_generated: int = 0
    estimated_spend_usd: float = 0.0
    actions: list[DriveSyncAction] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)


def _utc_now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def today_spend_key() -> str:
    return f"spend_usd:{datetime.now(UTC).strftime('%Y-%m-%d')}"


def today_budget_bonus_key() -> str:
    return f"budget_bonus_usd:{datetime.now(UTC).strftime('%Y-%m-%d')}"


def get_today_spend(db: RulebookDB) -> float:
    raw = db.get_sync_meta(today_spend_key(), "0.0")
    try:
        return max(0.0, float(raw))
    except ValueError:
        return 0.0


def add_today_spend(db: RulebookDB, delta_usd: float) -> float:
    total = round(get_today_spend(db) + max(0.0, delta_usd), 6)
    db.set_sync_meta(today_spend_key(), f"{total:.6f}")
    return total


def get_today_budget_bonus(db: RulebookDB) -> float:
    raw = db.get_sync_meta(today_budget_bonus_key(), "0.0")
    try:
        return max(0.0, float(raw))
    except ValueError:
        return 0.0


def add_today_budget_bonus(db: RulebookDB, add_usd: float) -> float:
    total = round(get_today_budget_bonus(db) + max(0.0, add_usd), 6)
    db.set_sync_meta(today_budget_bonus_key(), f"{total:.6f}")
    return total


def get_effective_daily_budget(db: RulebookDB, base_cap: float) -> float:
    if base_cap <= 0:
        return 0.0
    return round(base_cap + get_today_budget_bonus(db), 6)


def parse_deal_value_from_filename(filename: str) -> tuple[float | None, str]:
    """Extract an optional deal value (e.g. $250k, $1.5M, USD75,000) and clean customer-safe stem."""
    stem = Path(filename).stem.strip()
    m = _DEAL_VALUE_CURRENCY_RE.search(stem) or _DEAL_VALUE_SUFFIX_RE.search(stem)
    if not m:
        return None, stem or "Contract"

    num_str = m.group(1).replace(",", "")
    try:
        amount = float(num_str)
    except ValueError:
        return None, stem or "Contract"

    mult = {"k": 1_000.0, "m": 1_000_000.0}.get((m.group(2) or "").lower(), 1.0)
    deal_value = round(amount * mult, 2)

    cleaned = f"{stem[: m.start()]}{stem[m.end() :]}"
    cleaned = re.sub(r"\(\s*\)|\[\s*\]", "", cleaned)
    cleaned = re.sub(r"_{2,}", "_", cleaned)
    cleaned = re.sub(r"-{2,}", "-", cleaned)
    cleaned = re.sub(r"\s{2,}", " ", cleaned)
    cleaned = cleaned.strip(" _-.")
    return deal_value, cleaned or "Contract"


def _clean_deal_stem(filename: str) -> str:
    """Normalize a contract filename stem by stripping deal-value tags and workflow suffixes."""
    _, stripped = parse_deal_value_from_filename(filename)
    cleaned = _WORKFLOW_SUFFIX_RE.sub("", stripped).strip(" _-.")
    normalized = re.sub(r"[^a-z0-9]+", "_", (cleaned or stripped).lower()).strip("_")
    return normalized


def _is_file_unchanged(meta: DriveFileMeta, existing: dict[str, Any] | None) -> bool:
    if existing is None or existing.get("status") != "processed":
        return False
    if meta.md5_checksum and existing.get("md5_checksum"):
        return bool(meta.md5_checksum == existing["md5_checksum"])
    if meta.modified_time and existing.get("modified_time"):
        return bool(meta.modified_time == existing["modified_time"])
    return False


def _is_docx_or_gdoc(meta: DriveFileMeta) -> bool:
    return meta.mime_type == GOOGLE_DOC_MIME or Path(meta.name).suffix.lower() == ".docx"


def _safe_docx_name(meta: DriveFileMeta) -> str:
    name = Path(meta.name).name
    if meta.mime_type == GOOGLE_DOC_MIME and Path(name).suffix.lower() != ".docx":
        return f"{name}.docx"
    return name


def _safe_rel_path(meta: DriveFileMeta) -> Path:
    rel = Path(meta.relative_path or meta.name)
    parts = [p for p in rel.parts if p not in ("", ".", "..")]
    if not parts:
        parts = [Path(meta.name).name]
    out = Path(*parts)
    if meta.mime_type == GOOGLE_DOC_MIME and out.suffix.lower() != ".docx":
        out = out.with_suffix(".docx")
    return out


class DriveSyncEngine:
    """Watches Rulebook's 6 Google Drive workflow folders and runs incremental sync."""

    def __init__(
        self,
        backend: DriveBackend,
        *,
        root_folder_id: str,
        playbook_path: str | Path,
        db: RulebookDB,
        cache_dir: str | Path = "runs/drive_cache",
        settings: RulebookSettings | None = None,
        llm_client: LLMClient | None = None,
        triage_llm_client: LLMClient | None = None,
    ) -> None:
        self.backend = backend
        self.root_folder_id = root_folder_id
        self.playbook_path = Path(playbook_path)
        self.db = db
        self.cache_dir = Path(cache_dir)
        self.settings = settings or RulebookSettings()
        self.llm_client = llm_client
        self.triage_llm_client = triage_llm_client

    def _today_spend_key(self) -> str:
        return today_spend_key()

    def _get_today_spend(self) -> float:
        return get_today_spend(self.db)

    def _add_today_spend(self, delta_usd: float) -> float:
        return add_today_spend(self.db, delta_usd)

    def init_folders(self) -> dict[str, str]:
        """Resolve or create all 6 watched subfolders under root_folder_id."""
        folder_map: dict[str, str] = {}
        for folder_name in WATCHED_FOLDERS:
            fid = self.backend.ensure_folder(folder_name, self.root_folder_id)
            folder_map[folder_name] = fid
            self.db.set_sync_meta(f"folder_id:{folder_name}", fid)
        self.db.set_sync_meta("root_folder_id", self.root_folder_id)
        return folder_map

    def _load_or_init_playbook(
        self, our_role: Literal["vendor", "customer"] | None = None
    ) -> Playbook:
        if self.playbook_path.exists():
            return load_playbook(self.playbook_path)
        return Playbook(
            name="Rulebook Living Playbook",
            our_role=our_role or "vendor",
            updated_at=_utc_now(),
            rules=[],
        )

    def _match_reviewed_file(
        self,
        reviewed_meta: DriveFileMeta,
        lawyer_v2_local: Path,
        inbox_items: list[dict[str, Any]],
    ) -> dict[str, Any] | None:
        if not inbox_items:
            return None

        # Tier 1: Normalized filename stem or parent folder name match.
        cand_stems: list[str] = []
        file_stem = _clean_deal_stem(reviewed_meta.name)
        if file_stem:
            cand_stems.append(file_stem)
        parent_name = Path(reviewed_meta.relative_path).parent.name
        if parent_name and parent_name != ".":
            parent_stem = _clean_deal_stem(parent_name)
            if parent_stem and parent_stem not in cand_stems:
                cand_stems.append(parent_stem)

        exact_matches: list[dict[str, Any]] = []
        partial_matches: list[dict[str, Any]] = []
        for item in inbox_items:
            meta = item.get("meta") or {}
            inbox_stem = _clean_deal_stem(str(meta.get("stem") or item.get("name", "")))
            if not inbox_stem:
                continue
            if any(cs == inbox_stem for cs in cand_stems):
                exact_matches.append(item)
            elif any(cs in inbox_stem or inbox_stem in cs for cs in cand_stems if len(cs) >= 4):
                partial_matches.append(item)

        if len(exact_matches) == 1:
            return exact_matches[0]
        if len(partial_matches) == 1:
            return partial_matches[0]

        # Tier 2: 5-gram shingle containment against cached original inbox documents.
        try:
            reviewed_doc = parse_docx(lawyer_v2_local)
            reviewed_shingles = compute_shingle_hashes(reviewed_doc)
        except Exception:  # noqa: BLE001 - unparseable reviewed docx means no shingle match; None is the fallback
            return None
        if not reviewed_shingles:
            return None

        best_item: dict[str, Any] | None = None
        best_score = 0.0
        for item in inbox_items:
            meta = item.get("meta") or {}
            orig_path_str = str(meta.get("original_local_path") or item.get("local_path") or "")
            if not orig_path_str or not Path(orig_path_str).exists():
                continue
            try:
                orig_doc = parse_docx(orig_path_str)
                orig_shingles = compute_shingle_hashes(orig_doc)
            except Exception:  # noqa: BLE001, S112 - skip an unparseable candidate while matching the reviewed docx
                continue
            if not orig_shingles:
                continue
            overlap = len(reviewed_shingles & orig_shingles)
            score = overlap / max(1, min(len(reviewed_shingles), len(orig_shingles)))
            if score > best_score:
                best_score = score
                best_item = item

        if best_item is not None and best_score >= 0.35:
            return best_item
        return None

    def sync_once(
        self,
        *,
        dry_run: bool = False,
        auto_mine: bool = True,
        auto_review: bool = True,
        auto_sanitize: bool = True,
        auto_feedback: bool = True,
        sanitize_reviewed: bool = True,
        our_role: Literal["vendor", "customer"] | None = None,
        our_authors: set[str] | None = None,
        max_clauses: int | None = None,
        max_files_per_cycle: int | None = None,
        max_spend_usd: float | None = None,
    ) -> DriveSyncReport:
        """Run one incremental sync pass across all 6 watched Drive folders."""
        started_at = _utc_now()
        folders = self.init_folders()
        effective_max_files = (
            self.settings.drive_max_files_per_cycle
            if max_files_per_cycle is None
            else max_files_per_cycle
        )
        effective_max_spend = get_effective_daily_budget(
            self.db,
            self.settings.drive_max_spend_usd if max_spend_usd is None else max_spend_usd,
        )
        report = DriveSyncReport(
            started_at=started_at,
            completed_at=started_at,
            dry_run=dry_run,
            folders=folders,
        )
        # Counts and flags only (WC-34): Drive filenames can carry real
        # deal or party names and must never reach the logs.
        logger.info(
            "drive sync started",
            extra={"event": "drive_sync_started", "dry_run": dry_run},
        )

        playbook = self._load_or_init_playbook(our_role=our_role)
        role: Literal["vendor", "customer"] = our_role or playbook.our_role
        playbook_dirty = False

        # ------------------------------------------------------------------
        # 1. Sync /templates -> RulebookDB.save_template(...)
        # ------------------------------------------------------------------
        template_files = self.backend.list_files(folders["templates"], recursive=False)
        active_tpl_ids = {f.file_id for f in template_files}
        prev_tpl_items = self.db.list_drive_items(folder_role="templates", status="processed")

        for prev_tpl in prev_tpl_items:
            if prev_tpl["file_id"] not in active_tpl_ids:
                report.templates_removed += 1
                report.actions.append(
                    DriveSyncAction(
                        folder="templates",
                        action="would_remove" if dry_run else "removed",
                        filename=prev_tpl["name"],
                        detail=f"Removed template {prev_tpl.get('linked_id', '')}".strip(),
                    )
                )
                if not dry_run:
                    if prev_tpl.get("linked_id"):
                        self.db.delete_template(prev_tpl["linked_id"])
                    self.db.mark_drive_item_deleted(prev_tpl["file_id"])

        for f in template_files:
            prev = self.db.get_drive_item(f.file_id)
            if _is_file_unchanged(f, prev):
                continue
            if dry_run:
                report.templates_synced += 1
                report.actions.append(
                    DriveSyncAction(
                        folder="templates",
                        action="would_sync",
                        filename=f.name,
                        drive_url=f.drive_url(),
                    )
                )
                continue

            dest = self.cache_dir / "templates" / f"{f.file_id}_{_safe_docx_name(f)}"
            local_tpl = self.backend.download_file(f, dest)
            profile = build_template_profile(
                local_tpl,
                name=Path(f.name).stem,
                our_role=role,
            )
            if prev and prev.get("linked_id"):
                profile.template_id = str(prev["linked_id"])
            profile.source_path = f.drive_url()
            self.db.save_template(profile)

            if playbook.rules:
                enriched = enrich_playbook_with_template(playbook, profile)
                if enriched != playbook:
                    playbook = enriched
                    playbook_dirty = True

            self.db.upsert_drive_item(
                file_id=f.file_id,
                folder_role="templates",
                name=f.name,
                relative_path=f.relative_path,
                web_view_link=f.drive_url(),
                modified_time=f.modified_time,
                md5_checksum=f.md5_checksum,
                local_path=str(local_tpl),
                status="processed",
                linked_id=profile.template_id,
            )
            report.templates_synced += 1
            report.actions.append(
                DriveSyncAction(
                    folder="templates",
                    action="synced",
                    filename=f.name,
                    detail=f"{len(profile.clauses)} clauses -> {profile.template_id}",
                    drive_url=f.drive_url(),
                )
            )

        # ------------------------------------------------------------------
        # 2. Sync /precedents (recursive) -> Incremental Mining & Clickable Links
        # ------------------------------------------------------------------
        precedent_files = self.backend.list_files(folders["precedents"], recursive=True)
        active_prec_ids = {f.file_id for f in precedent_files}
        prev_prec_items = self.db.list_drive_items(folder_role="precedents", status="processed")
        precedents_mirror_dir = self.cache_dir / "precedents"

        for prev in prev_prec_items:
            if prev["file_id"] not in active_prec_ids:
                if not dry_run:
                    local_old = Path(prev.get("local_path", ""))
                    if local_old.is_file():
                        local_old.unlink(missing_ok=True)
                    self.db.mark_drive_item_deleted(prev["file_id"])
                report.actions.append(
                    DriveSyncAction(
                        folder="precedents",
                        action="would_remove" if dry_run else "removed",
                        filename=prev["name"],
                    )
                )

        changed_prec_files: list[DriveFileMeta] = []
        file_url_map: dict[str, str] = {}
        file_id_map: dict[str, str] = {}
        local_prec_paths: dict[str, Path] = {}

        for f in precedent_files:
            rel = _safe_rel_path(f)
            local_p = precedents_mirror_dir / rel
            local_prec_paths[f.file_id] = local_p

            url = f.drive_url()
            for key in (rel.as_posix(), str(local_p), str(local_p.resolve())):
                file_url_map[key] = url
                file_id_map[key] = f.file_id

            prev = self.db.get_drive_item(f.file_id)
            if not _is_file_unchanged(f, prev) or not local_p.exists():
                changed_prec_files.append(f)

        needs_link_refresh = bool(precedent_files) and any(
            not normalize_drive_url(prec.source_file).startswith(("http://", "https://"))
            for r in playbook.rules
            for prec in r.precedents
        )
        before_prec_urls: dict[tuple[str, str, str], str] = {
            (
                r.clause_id,
                prec.deal_id.strip().lower(),
                prec.quote.strip()[:60].lower(),
            ): normalize_drive_url(prec.source_file)
            for r in playbook.rules
            for prec in r.precedents
        }

        if changed_prec_files or needs_link_refresh:
            if dry_run:
                for f in changed_prec_files:
                    report.precedents_synced += 1
                    report.actions.append(
                        DriveSyncAction(
                            folder="precedents",
                            action="would_sync",
                            filename=f.relative_path or f.name,
                            drive_url=f.drive_url(),
                        )
                    )
            else:
                for f in changed_prec_files:
                    local_p = local_prec_paths[f.file_id]
                    self.backend.download_file(f, local_p)
                    report.precedents_synced += 1
                    report.actions.append(
                        DriveSyncAction(
                            folder="precedents",
                            action="downloaded",
                            filename=f.relative_path or f.name,
                            drive_url=f.drive_url(),
                        )
                    )

                mining_deferred = False
                if precedents_mirror_dir.exists():
                    all_triplets = scan_corpus(
                        precedents_mirror_dir,
                        file_url_map=file_url_map,
                        file_id_map=file_id_map,
                    )
                    changed_ids = {f.file_id for f in changed_prec_files}
                    dirty_triplets = []
                    for t in all_triplets:
                        if t.paper_type == "template":
                            continue
                        t_files = (
                            ([t.initial_file] if t.initial_file else [])
                            + t.negotiation_rounds
                            + ([t.final_file] if t.final_file else [])
                            + t.addenda
                        )
                        if any(df.drive_file_id in changed_ids for df in t_files):
                            dirty_triplets.append(t)

                    if dirty_triplets and auto_mine:
                        if self.llm_client is None:
                            report.errors.append(
                                "New precedent files detected, but no LLM client is configured for auto-mining."
                            )
                        elif (
                            effective_max_spend > 0
                            and self._get_today_spend() >= effective_max_spend
                        ):
                            mining_deferred = True
                            msg = (
                                f"Deferred precedent mining: daily spend cap reached "
                                f"(${self._get_today_spend():.4f} / ${effective_max_spend:.2f})."
                            )
                            report.errors.append(msg)
                            report.actions.append(
                                DriveSyncAction(
                                    folder="precedents",
                                    action="deferred_spend_cap",
                                    filename=", ".join(t.deal_name for t in dirty_triplets),
                                    detail=msg,
                                )
                            )
                        else:
                            get_usage_fn = getattr(self.llm_client, "get_usage", None)
                            usage_before = get_usage_fn() if callable(get_usage_fn) else None
                            mined = mine_playbook(
                                dirty_triplets,
                                self.llm_client,
                                our_role=role,
                                our_authors=our_authors,
                            )
                            usage_after = get_usage_fn() if callable(get_usage_fn) else None
                            mine_delta = usage_delta(usage_before, usage_after)
                            if mine_delta.estimated_cost_usd > 0:
                                report.estimated_spend_usd = round(
                                    report.estimated_spend_usd + mine_delta.estimated_cost_usd, 6
                                )
                                self._add_today_spend(mine_delta.estimated_cost_usd)

                            playbook = merge_playbooks(playbook, mined) if playbook.rules else mined
                            for tpl in self.db.list_templates():
                                playbook = enrich_playbook_with_template(playbook, tpl)
                            playbook_dirty = True
                            report.precedents_mined_deals = [t.deal_name for t in dirty_triplets]
                            report.actions.append(
                                DriveSyncAction(
                                    folder="precedents",
                                    action="mined",
                                    filename=", ".join(report.precedents_mined_deals),
                                    detail=f"{len(playbook.rules)} playbook rules",
                                )
                            )

                    playbook, links_updated = enrich_playbook_precedent_links(
                        playbook, all_triplets
                    )
                    if links_updated > 0:
                        playbook_dirty = True

                    newly_linked = 0
                    for r in playbook.rules:
                        for prec in r.precedents:
                            cur_url = normalize_drive_url(prec.source_file)
                            if not cur_url.startswith(("http://", "https://")):
                                continue
                            pkey = (
                                r.clause_id,
                                prec.deal_id.strip().lower(),
                                prec.quote.strip()[:60].lower(),
                            )
                            if before_prec_urls.get(pkey) != cur_url:
                                newly_linked += 1
                    report.precedent_links_updated = newly_linked

                if not mining_deferred:
                    for f in precedent_files:
                        local_p = local_prec_paths[f.file_id]
                        self.db.upsert_drive_item(
                            file_id=f.file_id,
                            folder_role="precedents",
                            name=f.name,
                            relative_path=f.relative_path,
                            web_view_link=f.drive_url(),
                            modified_time=f.modified_time,
                            md5_checksum=f.md5_checksum,
                            local_path=str(local_p),
                            status="processed",
                        )

        if playbook_dirty and not dry_run:
            save_playbook(playbook, self.playbook_path)
            self.db.index_playbook_precedents(playbook)
        elif not dry_run and playbook.rules and (changed_prec_files or needs_link_refresh):
            self.db.index_playbook_precedents(playbook)

        # ------------------------------------------------------------------
        # 3. Sync /inbox -> /for-legal-review (+ sanitized /ready-to-send)
        # ------------------------------------------------------------------
        inbox_files = self.backend.list_files(folders["inbox"], recursive=False)
        spend_cap_warned = False
        for f in inbox_files:
            prev = self.db.get_drive_item(f.file_id)
            if _is_file_unchanged(f, prev):
                continue

            if not _is_docx_or_gdoc(f):
                report.actions.append(
                    DriveSyncAction(
                        folder="inbox",
                        action="skipped_unsupported",
                        filename=f.name,
                        detail="Only .docx or Google Docs can be redlined with OOXML Track Changes.",
                        drive_url=f.drive_url(),
                    )
                )
                continue

            if not auto_review:
                continue

            if dry_run:
                report.inbox_reviewed += 1
                report.actions.append(
                    DriveSyncAction(
                        folder="inbox",
                        action="would_review",
                        filename=f.name,
                        drive_url=f.drive_url(),
                    )
                )
                continue

            if self.llm_client is None:
                report.errors.append(
                    f"Skipped inbox review of '{f.name}': no LLM client configured."
                )
                continue
            if not playbook.rules:
                report.errors.append(
                    f"Skipped inbox review of '{f.name}': playbook has 0 rules ({self.playbook_path})."
                )
                continue

            if effective_max_files > 0 and report.inbox_reviewed >= effective_max_files:
                report.deferred_inbox_count += 1
                report.actions.append(
                    DriveSyncAction(
                        folder="inbox",
                        action="deferred_rate_limit",
                        filename=f.name,
                        detail=f"Deferred (max_files_per_cycle={effective_max_files})",
                        drive_url=f.drive_url(),
                    )
                )
                continue

            if effective_max_spend > 0 and self._get_today_spend() >= effective_max_spend:
                report.deferred_inbox_count += 1
                msg = (
                    f"Daily spend cap reached (${self._get_today_spend():.4f} / "
                    f"${effective_max_spend:.2f})"
                )
                if not spend_cap_warned:
                    report.errors.append(f"Inbox review paused: {msg}.")
                    spend_cap_warned = True
                report.actions.append(
                    DriveSyncAction(
                        folder="inbox",
                        action="deferred_spend_cap",
                        filename=f.name,
                        detail=msg,
                        drive_url=f.drive_url(),
                    )
                )
                continue

            safe_name = _safe_docx_name(f)
            stem = Path(safe_name).stem
            deal_value, customer_stem = parse_deal_value_from_filename(safe_name)
            local_in = self.backend.download_file(
                f, self.cache_dir / "inbox" / f.file_id / safe_name
            )
            local_ai_v1 = self.cache_dir / "for_legal_review" / f.file_id / f"{stem}_AI_v1.docx"
            manifest = review_document(
                str(local_in),
                str(local_ai_v1),
                playbook,
                self.llm_client,
                db=self.db,
                deal_value=deal_value,
                our_role=role,
                our_authors=our_authors,
                triage_llm_client=self.triage_llm_client,
                max_diff_ratio=self.settings.max_diff_ratio,
                author=self.settings.agent_author,
                max_clauses=max_clauses,
            )
            if manifest.usage.estimated_cost_usd > 0:
                report.estimated_spend_usd = round(
                    report.estimated_spend_usd + manifest.usage.estimated_cost_usd, 6
                )
                self._add_today_spend(manifest.usage.estimated_cost_usd)
            manifest_local_path = local_ai_v1.with_suffix(".manifest.json")
            manifest_local_path.write_text(manifest.model_dump_json(indent=2), encoding="utf-8")

            prev_meta = (prev or {}).get("meta") or {}
            ai_meta = self.backend.upload_file(
                local_ai_v1,
                folders["for-legal-review"],
                name=f"{stem}_AI_v1.docx",
                existing_file_id=prev_meta.get("ai_v1_drive_id"),
            )
            report.inbox_reviewed += 1
            val_suffix = f", deal_value=${deal_value:,.0f}" if deal_value is not None else ""
            report.actions.append(
                DriveSyncAction(
                    folder="for-legal-review",
                    action="uploaded",
                    filename=ai_meta.name,
                    detail=f"{len(manifest.records)} edits ({manifest.paper_type}{val_suffix})",
                    drive_url=ai_meta.drive_url(),
                )
            )

            ready_meta: DriveFileMeta | None = None
            if auto_sanitize:
                ready_name = f"{customer_stem}_Customer_Ready.docx"
                local_ready = self.cache_dir / "ready_to_send" / f.file_id / ready_name
                sanitize_docx(
                    local_ai_v1,
                    local_ready,
                    agent_author=self.settings.agent_author,
                    target_author=self.settings.company_author,
                )
                ready_meta = self.backend.upload_file(
                    local_ready,
                    folders["ready-to-send"],
                    name=ready_name,
                    existing_file_id=prev_meta.get("ready_drive_id"),
                )
                report.ready_uploaded += 1
                report.actions.append(
                    DriveSyncAction(
                        folder="ready-to-send",
                        action="uploaded",
                        filename=ready_meta.name,
                        detail="Sanitized counterparty-ready draft",
                        drive_url=ready_meta.drive_url(),
                    )
                )

            self.db.upsert_drive_item(
                file_id=f.file_id,
                folder_role="inbox",
                name=f.name,
                relative_path=f.relative_path,
                web_view_link=f.drive_url(),
                modified_time=f.modified_time,
                md5_checksum=f.md5_checksum,
                local_path=str(local_in),
                status="processed",
                linked_id=manifest.run_id,
                meta={
                    "stem": stem,
                    "customer_stem": customer_stem,
                    "deal_value": deal_value,
                    "deal_name": _clean_deal_stem(stem) or stem,
                    "run_id": manifest.run_id,
                    "original_local_path": str(local_in),
                    "ai_v1_local_path": str(local_ai_v1),
                    "manifest_local_path": str(manifest_local_path),
                    "ai_v1_drive_id": ai_meta.file_id,
                    "ai_v1_drive_url": ai_meta.drive_url(),
                    "ready_drive_id": ready_meta.file_id if ready_meta else "",
                    "ready_drive_url": ready_meta.drive_url() if ready_meta else "",
                },
            )

        # ------------------------------------------------------------------
        # 4. Sync /reviewed-by-legal -> Clustered Playbook PRs (+ Re-Sanitize)
        # ------------------------------------------------------------------
        reviewed_files = self.backend.list_files(folders["reviewed-by-legal"], recursive=True)
        inbox_processed = self.db.list_drive_items(folder_role="inbox", status="processed")

        for f in reviewed_files:
            prev = self.db.get_drive_item(f.file_id)
            if _is_file_unchanged(f, prev):
                continue
            if not _is_docx_or_gdoc(f) or not auto_feedback:
                continue

            if dry_run:
                report.feedback_processed += 1
                report.actions.append(
                    DriveSyncAction(
                        folder="reviewed-by-legal",
                        action="would_analyze_feedback",
                        filename=f.relative_path or f.name,
                        drive_url=f.drive_url(),
                    )
                )
                continue

            safe_name = _safe_docx_name(f)
            local_lawyer_v2 = self.backend.download_file(
                f, self.cache_dir / "reviewed" / f.file_id / safe_name
            )
            matched_inbox = self._match_reviewed_file(f, local_lawyer_v2, inbox_processed)
            if matched_inbox is None:
                self.db.upsert_drive_item(
                    file_id=f.file_id,
                    folder_role="reviewed-by-legal",
                    name=f.name,
                    relative_path=f.relative_path,
                    web_view_link=f.drive_url(),
                    modified_time=f.modified_time,
                    md5_checksum=f.md5_checksum,
                    local_path=str(local_lawyer_v2),
                    status="unmatched",
                )
                report.actions.append(
                    DriveSyncAction(
                        folder="reviewed-by-legal",
                        action="unmatched",
                        filename=f.relative_path or f.name,
                        detail="Could not match reviewed file to an earlier /inbox run.",
                        drive_url=f.drive_url(),
                    )
                )
                continue

            inbox_meta = matched_inbox.get("meta") or {}
            run_id = str(inbox_meta.get("run_id") or matched_inbox.get("linked_id") or "")
            matched_manifest = self.db.get_manifest(run_id) if run_id else None
            if matched_manifest is None and inbox_meta.get("manifest_local_path"):
                m_path = Path(str(inbox_meta["manifest_local_path"]))
                if m_path.exists():
                    matched_manifest = ReviewManifest.model_validate_json(
                        m_path.read_text(encoding="utf-8")
                    )
            if matched_manifest is None:
                report.errors.append(
                    f"Matched '{f.name}' to inbox run '{run_id}', but manifest was missing."
                )
                continue

            orig_local = Path(
                str(inbox_meta.get("original_local_path") or matched_manifest.source_docx)
            )
            ai_v1_local = Path(
                str(inbox_meta.get("ai_v1_local_path") or matched_manifest.output_docx)
            )
            deal_label = str(
                inbox_meta.get("stem") or inbox_meta.get("deal_name") or Path(f.name).stem
            )

            fb_items, prs = analyze_feedback(
                orig_local,
                ai_v1_local,
                matched_manifest,
                local_lawyer_v2,
                playbook,
                db=self.db,
                deal_name=deal_label,
                deal_value=matched_manifest.deal_value,
                repeat_threshold=self.settings.pr_repeat_threshold,
                run_id=matched_manifest.run_id,
            )
            playbook, _ = maybe_auto_accept_prs(
                playbook,
                prs,
                self.db,
                playbook_path=self.playbook_path,
                threshold=self.settings.pr_auto_accept_threshold,
            )
            report.feedback_processed += 1
            report.prs_generated += len(prs)
            report.actions.append(
                DriveSyncAction(
                    folder="reviewed-by-legal",
                    action="feedback_analyzed",
                    filename=f.relative_path or f.name,
                    detail=f"{len(fb_items)} signals -> {len(prs)} PR(s)",
                    drive_url=f.drive_url(),
                )
            )

            if sanitize_reviewed:
                inbox_stem = str(inbox_meta.get("stem") or Path(f.name).stem)
                customer_stem = str(
                    inbox_meta.get("customer_stem") or parse_deal_value_from_filename(inbox_stem)[1]
                )
                ready_name = f"{customer_stem}_Customer_Ready.docx"
                local_ready_rev = self.cache_dir / "ready_to_send" / f.file_id / ready_name
                sanitize_docx(
                    local_lawyer_v2,
                    local_ready_rev,
                    agent_author=self.settings.agent_author,
                    target_author=self.settings.company_author,
                )
                ready_meta = self.backend.upload_file(
                    local_ready_rev,
                    folders["ready-to-send"],
                    name=ready_name,
                    existing_file_id=inbox_meta.get("ready_drive_id") or None,
                )
                report.ready_uploaded += 1
                report.actions.append(
                    DriveSyncAction(
                        folder="ready-to-send",
                        action="refreshed_from_legal",
                        filename=ready_meta.name,
                        detail="Re-sanitized from lawyer-reviewed draft",
                        drive_url=ready_meta.drive_url(),
                    )
                )

            self.db.upsert_drive_item(
                file_id=f.file_id,
                folder_role="reviewed-by-legal",
                name=f.name,
                relative_path=f.relative_path,
                web_view_link=f.drive_url(),
                modified_time=f.modified_time,
                md5_checksum=f.md5_checksum,
                local_path=str(local_lawyer_v2),
                status="processed",
                linked_id=matched_manifest.run_id,
                meta={
                    "matched_inbox_file_id": matched_inbox["file_id"],
                    "feedback_count": len(fb_items),
                    "pr_ids": [pr.pr_id for pr in prs],
                },
            )

        completed_at = _utc_now()
        report.completed_at = completed_at
        if not dry_run:
            self.db.set_sync_meta("last_sync_at", completed_at)
        logger.info(
            "drive sync completed",
            extra={
                "event": "drive_sync_completed",
                "dry_run": dry_run,
                "templates_synced": report.templates_synced,
                "templates_removed": report.templates_removed,
                "precedents_synced": report.precedents_synced,
                "precedents_mined": len(report.precedents_mined_deals),
                "precedent_links_updated": report.precedent_links_updated,
                "inbox_reviewed": report.inbox_reviewed,
                "ready_uploaded": report.ready_uploaded,
                "feedback_processed": report.feedback_processed,
                "prs_generated": report.prs_generated,
                "estimated_spend_usd": report.estimated_spend_usd,
                "error_count": len(report.errors),
            },
        )
        return report

    def watch(
        self,
        *,
        interval_seconds: int = 60,
        max_cycles: int | None = None,
        on_cycle: Callable[[int, DriveSyncReport], None] | None = None,
        **sync_kwargs: Any,
    ) -> list[DriveSyncReport]:
        """Poll watched Drive folders on an interval until interrupted or max_cycles reached."""
        reports: list[DriveSyncReport] = []
        cycle = 0
        try:
            while max_cycles is None or cycle < max_cycles:
                cycle += 1
                report = self.sync_once(**sync_kwargs)
                reports.append(report)
                logger.info(
                    "drive watch cycle completed",
                    extra={"event": "drive_watch_cycle", "cycle": cycle},
                )
                if on_cycle is not None:
                    on_cycle(cycle, report)
                if max_cycles is not None and cycle >= max_cycles:
                    break
                time.sleep(max(1, interval_seconds))
        except KeyboardInterrupt:
            pass
        return reports
