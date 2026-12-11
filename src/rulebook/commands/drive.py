"""Google Drive sync and watch commands."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

import typer
from rich.console import Console
from rich.table import Table

from rulebook.config import RulebookSettings
from rulebook.drive.client import WATCHED_FOLDERS, create_drive_backend
from rulebook.drive.sync import DriveSyncEngine, DriveSyncReport
from rulebook.llm.client import create_llm_client, create_triage_llm_client
from rulebook.playbook.store import RulebookDB

console = Console()


def _resolve_drive_engine(
    *,
    settings: RulebookSettings,
    playbook_path: Path,
    db: RulebookDB,
    cache_dir: Path | None,
    root_folder_id: str | None,
    local_root: Path | None,
    auth_mode: Literal["auto", "service_account", "oauth"] | None,
    service_account_file: Path | None,
    oauth_client_secrets: Path | None,
    oauth_token_file: Path | None,
    need_llm: bool = False,
) -> DriveSyncEngine:
    resolved_root = (
        root_folder_id or settings.drive_root_folder_id or ("." if local_root is not None else "")
    )
    if not resolved_root:
        console.print(
            "[red]Missing Google Drive root folder ID. Pass --root-folder-id, set "
            "RULEBOOK_DRIVE_ROOT_FOLDER_ID, or pass --local-root for offline sync.[/red]"
        )
        raise typer.Exit(code=1)

    backend = create_drive_backend(
        settings,
        local_root=local_root,
        auth_mode=auth_mode,
        service_account_file=service_account_file,
        oauth_client_secrets=oauth_client_secrets,
        oauth_token_file=oauth_token_file,
    )
    llm = create_llm_client(settings) if need_llm else None
    triage_llm = create_triage_llm_client(settings) if need_llm else None
    return DriveSyncEngine(
        backend,
        root_folder_id=resolved_root,
        playbook_path=playbook_path,
        db=db,
        cache_dir=cache_dir or Path(settings.drive_cache_dir),
        settings=settings,
        llm_client=llm,
        triage_llm_client=triage_llm,
    )


def _print_drive_report(report: DriveSyncReport) -> None:
    mode_tag = " [yellow](DRY RUN)[/yellow]" if report.dry_run else ""
    table = Table(title=f"Rulebook Drive Sync Summary{mode_tag}")
    table.add_column("Metric", style="bold cyan")
    table.add_column("Value")
    table.add_row(
        "Templates Synced / Removed", f"{report.templates_synced} / {report.templates_removed}"
    )
    table.add_row("Precedents Synced", str(report.precedents_synced))
    table.add_row(
        "Mined Deals",
        ", ".join(report.precedents_mined_deals) if report.precedents_mined_deals else "-",
    )
    table.add_row("Precedent Links Updated", str(report.precedent_links_updated))
    table.add_row("Inbox Docs Reviewed", str(report.inbox_reviewed))
    if report.deferred_inbox_count > 0:
        table.add_row("Inbox Docs Deferred", str(report.deferred_inbox_count))
    table.add_row("Customer-Ready Uploaded", str(report.ready_uploaded))
    table.add_row(
        "Feedback Analyzed / PRs", f"{report.feedback_processed} / {report.prs_generated}"
    )
    if report.estimated_spend_usd > 0:
        table.add_row("Est. Cycle Spend", f"${report.estimated_spend_usd:.4f}")
    console.print(table)

    if report.actions:
        act_tbl = Table(title="Sync Actions")
        act_tbl.add_column("Folder", style="cyan")
        act_tbl.add_column("Action")
        act_tbl.add_column("File")
        act_tbl.add_column("Detail")
        for a in report.actions:
            act_tbl.add_row(a.folder, a.action, a.filename, a.detail or a.drive_url)
        console.print(act_tbl)

    for err in report.errors:
        console.print(f"[red]Warning:[/red] {err}")


def register_drive_commands(drive_app: typer.Typer) -> None:
    """Register the drive commands."""

    @drive_app.command("init")
    def drive_init(
        root_folder_id: str | None = typer.Option(
            None,
            "--root-folder-id",
            help="Google Drive root folder ID containing the 6 workflow folders.",
        ),
        local_root: Path | None = typer.Option(
            None, "--local-root", help="Use a local directory instead of live Google Drive API."
        ),
        playbook_path: Path = typer.Option(Path("playbook.yaml"), "--playbook", "-p"),
        db_path: Path = typer.Option(Path("runs/rulebook.db"), "--db"),
        cache_dir: Path | None = typer.Option(None, "--cache-dir"),
        auth_mode: Literal["auto", "service_account", "oauth"] | None = typer.Option(
            None, "--auth-mode"
        ),
        service_account_file: Path | None = typer.Option(None, "--service-account-file"),
        oauth_client_secrets: Path | None = typer.Option(None, "--oauth-client-secrets"),
        oauth_token_file: Path | None = typer.Option(None, "--oauth-token-file"),
    ) -> None:
        """Discover or create the 6 watched workflow folders in Google Drive."""
        settings = RulebookSettings()
        db = RulebookDB(db_path)
        try:
            engine = _resolve_drive_engine(
                settings=settings,
                playbook_path=playbook_path,
                db=db,
                cache_dir=cache_dir,
                root_folder_id=root_folder_id,
                local_root=local_root,
                auth_mode=auth_mode,
                service_account_file=service_account_file,
                oauth_client_secrets=oauth_client_secrets,
                oauth_token_file=oauth_token_file,
                need_llm=False,
            )
            folders = engine.init_folders()
        finally:
            db.close()

        table = Table(title="Google Drive Watched Folders")
        table.add_column("Workflow Folder", style="bold cyan")
        table.add_column("Folder ID / Path")
        for name in WATCHED_FOLDERS:
            table.add_row(f"/{name}", folders.get(name, ""))
        console.print(table)

    @drive_app.command("status")
    def drive_status(
        db_path: Path = typer.Option(Path("runs/rulebook.db"), "--db"),
    ) -> None:
        """Show tracked Drive folder sync state, synced items, templates, and pending PRs."""
        db = RulebookDB(db_path)
        try:
            last_sync = db.get_sync_meta("last_sync_at", "never")
            root_id = db.get_sync_meta("root_folder_id", "-")
            today_key = f"spend_usd:{datetime.now(UTC).strftime('%Y-%m-%d')}"
            today_spend = db.get_sync_meta(today_key, "0.0000")
            templates_count = len(db.list_templates())
            pending_prs = len(db.list_prs(status="pending"))
            items = db.list_drive_items()
        finally:
            db.close()

        console.print(
            f"[bold]Drive Sync Status[/bold] | Root: {root_id} | Last Sync: {last_sync} "
            f"| Today Spend: ${float(today_spend):.4f} | Templates: {templates_count} | Pending PRs: {pending_prs}"
        )

        counts: dict[str, dict[str, int]] = {}
        for role in WATCHED_FOLDERS:
            counts[role] = {"processed": 0, "unmatched": 0, "deleted": 0}
        for it in items:
            bucket = counts.setdefault(
                it["folder_role"], {"processed": 0, "unmatched": 0, "deleted": 0}
            )
            st = it["status"]
            bucket[st] = bucket.get(st, 0) + 1

        table = Table(title="Tracked Folder Counts")
        table.add_column("Folder", style="cyan")
        table.add_column("Processed", justify="right")
        table.add_column("Unmatched", justify="right")
        table.add_column("Deleted", justify="right")
        for role, c in counts.items():
            table.add_row(
                f"/{role}",
                str(c.get("processed", 0)),
                str(c.get("unmatched", 0)),
                str(c.get("deleted", 0)),
            )
        console.print(table)

    @drive_app.command("sync")
    def drive_sync(
        root_folder_id: str | None = typer.Option(None, "--root-folder-id"),
        local_root: Path | None = typer.Option(None, "--local-root"),
        playbook_path: Path = typer.Option(Path("playbook.yaml"), "--playbook", "-p"),
        db_path: Path = typer.Option(Path("runs/rulebook.db"), "--db"),
        cache_dir: Path | None = typer.Option(None, "--cache-dir"),
        auth_mode: Literal["auto", "service_account", "oauth"] | None = typer.Option(
            None, "--auth-mode"
        ),
        service_account_file: Path | None = typer.Option(None, "--service-account-file"),
        oauth_client_secrets: Path | None = typer.Option(None, "--oauth-client-secrets"),
        oauth_token_file: Path | None = typer.Option(None, "--oauth-token-file"),
        our_role: Literal["vendor", "customer"] | None = typer.Option(None, "--our-role"),
        our_authors: str | None = typer.Option(None, "--our-authors"),
        dry_run: bool = typer.Option(
            False,
            "--dry-run",
            help="Preview pending changes without editing files or spending LLM credits.",
        ),
        auto_mine: bool = typer.Option(True, "--auto-mine/--no-auto-mine"),
        auto_review: bool = typer.Option(True, "--auto-review/--no-auto-review"),
        auto_sanitize: bool = typer.Option(True, "--auto-sanitize/--no-auto-sanitize"),
        auto_feedback: bool = typer.Option(True, "--auto-feedback/--no-auto-feedback"),
        max_clauses: int | None = typer.Option(None, "--max-clauses"),
        max_files_per_cycle: int | None = typer.Option(
            None,
            "--max-files-per-cycle",
            help="Max inbox files to review per sync cycle (0 = unlimited).",
        ),
        max_spend_usd: float | None = typer.Option(
            None,
            "--max-spend-usd",
            help="Daily LLM spend cap in USD for Drive sync (0 = unlimited).",
        ),
    ) -> None:
        """Run one incremental sync cycle across all 6 watched Google Drive folders."""
        settings = RulebookSettings()
        author_set = (
            {a.strip() for a in our_authors.split(",") if a.strip()} if our_authors else None
        )
        need_llm = (not dry_run) and (auto_mine or auto_review)
        db = RulebookDB(db_path)
        try:
            engine = _resolve_drive_engine(
                settings=settings,
                playbook_path=playbook_path,
                db=db,
                cache_dir=cache_dir,
                root_folder_id=root_folder_id,
                local_root=local_root,
                auth_mode=auth_mode,
                service_account_file=service_account_file,
                oauth_client_secrets=oauth_client_secrets,
                oauth_token_file=oauth_token_file,
                need_llm=need_llm,
            )
            report = engine.sync_once(
                dry_run=dry_run,
                auto_mine=auto_mine,
                auto_review=auto_review,
                auto_sanitize=auto_sanitize,
                auto_feedback=auto_feedback,
                our_role=our_role,
                our_authors=author_set,
                max_clauses=max_clauses,
                max_files_per_cycle=max_files_per_cycle,
                max_spend_usd=max_spend_usd,
            )
        finally:
            db.close()

        _print_drive_report(report)

    @drive_app.command("watch")
    def drive_watch(
        root_folder_id: str | None = typer.Option(None, "--root-folder-id"),
        local_root: Path | None = typer.Option(None, "--local-root"),
        playbook_path: Path = typer.Option(Path("playbook.yaml"), "--playbook", "-p"),
        db_path: Path = typer.Option(Path("runs/rulebook.db"), "--db"),
        cache_dir: Path | None = typer.Option(None, "--cache-dir"),
        auth_mode: Literal["auto", "service_account", "oauth"] | None = typer.Option(
            None, "--auth-mode"
        ),
        service_account_file: Path | None = typer.Option(None, "--service-account-file"),
        oauth_client_secrets: Path | None = typer.Option(None, "--oauth-client-secrets"),
        oauth_token_file: Path | None = typer.Option(None, "--oauth-token-file"),
        our_role: Literal["vendor", "customer"] | None = typer.Option(None, "--our-role"),
        our_authors: str | None = typer.Option(None, "--our-authors"),
        interval: int | None = typer.Option(
            None, "--interval", help="Polling interval in seconds."
        ),
        max_cycles: int | None = typer.Option(
            None, "--max-cycles", help="Stop after N polling cycles."
        ),
        dry_run: bool = typer.Option(False, "--dry-run"),
        auto_mine: bool = typer.Option(True, "--auto-mine/--no-auto-mine"),
        auto_review: bool = typer.Option(True, "--auto-review/--no-auto-review"),
        auto_sanitize: bool = typer.Option(True, "--auto-sanitize/--no-auto-sanitize"),
        auto_feedback: bool = typer.Option(True, "--auto-feedback/--no-auto-feedback"),
        max_clauses: int | None = typer.Option(None, "--max-clauses"),
        max_files_per_cycle: int | None = typer.Option(
            None,
            "--max-files-per-cycle",
            help="Max inbox files to review per polling cycle (0 = unlimited).",
        ),
        max_spend_usd: float | None = typer.Option(
            None,
            "--max-spend-usd",
            help="Daily LLM spend cap in USD for unattended watch (0 = unlimited).",
        ),
    ) -> None:
        """Continuously watch Google Drive folders and trigger incremental sync cycles."""
        settings = RulebookSettings()
        poll_interval = interval if interval is not None else settings.drive_poll_interval
        author_set = (
            {a.strip() for a in our_authors.split(",") if a.strip()} if our_authors else None
        )
        need_llm = (not dry_run) and (auto_mine or auto_review)
        db = RulebookDB(db_path)
        try:
            engine = _resolve_drive_engine(
                settings=settings,
                playbook_path=playbook_path,
                db=db,
                cache_dir=cache_dir,
                root_folder_id=root_folder_id,
                local_root=local_root,
                auth_mode=auth_mode,
                service_account_file=service_account_file,
                oauth_client_secrets=oauth_client_secrets,
                oauth_token_file=oauth_token_file,
                need_llm=need_llm,
            )

            def _on_cycle(cycle_num: int, rep: DriveSyncReport) -> None:
                console.print(
                    f"[cyan][Cycle {cycle_num} @ {rep.completed_at}][/cyan] "
                    f"templates={rep.templates_synced}, precedents={rep.precedents_synced}, "
                    f"reviewed={rep.inbox_reviewed}, deferred={rep.deferred_inbox_count}, "
                    f"feedback={rep.feedback_processed}, prs={rep.prs_generated}, "
                    f"spend=${rep.estimated_spend_usd:.4f}"
                )

            engine.watch(
                interval_seconds=poll_interval,
                max_cycles=max_cycles,
                on_cycle=_on_cycle,
                dry_run=dry_run,
                auto_mine=auto_mine,
                auto_review=auto_review,
                auto_sanitize=auto_sanitize,
                auto_feedback=auto_feedback,
                our_role=our_role,
                our_authors=author_set,
                max_clauses=max_clauses,
                max_files_per_cycle=max_files_per_cycle,
                max_spend_usd=max_spend_usd,
            )
        finally:
            db.close()
