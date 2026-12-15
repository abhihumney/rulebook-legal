"""Playbook PR and template command groups."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

import typer
from rich.console import Console
from rich.table import Table

from rulebook.config import RulebookSettings
from rulebook.corpus.templates import (
    build_template_profile,
    enrich_playbook_with_template,
    seed_playbook_from_template,
)
from rulebook.llm.client import create_llm_client
from rulebook.playbook.pr_engine import (
    LockedRuleError,
    apply_playbook_pr,
    revert_playbook_pr,
)
from rulebook.playbook.store import (
    RulebookDB,
    load_playbook,
    playbook_write_lock,
    save_playbook,
)
from rulebook.review.feedback import consolidate_prs

console = Console()


def register_playbook_commands(pr_app: typer.Typer, template_app: typer.Typer) -> None:
    """Register the playbook commands."""

    @pr_app.command("list")
    def pr_list(
        db_path: Path = typer.Option(Path("runs/rulebook.db"), "--db"),
        status: str | None = typer.Option(None, "--status", help="pending | approved | dismissed"),
    ) -> None:
        """List Playbook PR proposals."""
        db = RulebookDB(db_path)
        try:
            prs = db.list_prs(status=status)
        finally:
            db.close()

        table = Table(title="Playbook PRs")
        table.add_column("PR ID", style="cyan")
        table.add_column("Status")
        table.add_column("Rule")
        table.add_column("Theme")
        table.add_column("Type")
        table.add_column("Evidence", justify="right")
        table.add_column("Summary")
        for pr in prs:
            table.add_row(
                pr.pr_id,
                pr.status,
                pr.rule_id,
                pr.theme or "-",
                pr.change_type,
                str(pr.evidence_count),
                pr.summary,
            )
        console.print(table)

    @pr_app.command("approve")
    def pr_approve(
        pr_id: str = typer.Argument(..., help="PR ID to approve."),
        playbook_path: Path = typer.Option(..., "--playbook", help="Playbook YAML to update."),
        db_path: Path = typer.Option(Path("runs/rulebook.db"), "--db"),
        force: bool = typer.Option(False, "--force", help="Override lock_state=locked."),
    ) -> None:
        """Approve and apply a Playbook PR to playbook.yaml."""
        db = RulebookDB(db_path)
        try:
            pr = db.get_pr(pr_id)
            if pr is None:
                console.print(f"[red]PR not found: {pr_id}[/red]")
                raise typer.Exit(code=1)
            with playbook_write_lock(playbook_path).hold():
                playbook = load_playbook(playbook_path)
                try:
                    updated = apply_playbook_pr(playbook, pr, force=force)
                except LockedRuleError as exc:
                    console.print(f"[red]{exc}[/red]")
                    raise typer.Exit(code=1) from exc
                save_playbook(updated, playbook_path)
                db.save_pr(pr)
        finally:
            db.close()

        console.print(f"[green]Approved and applied {pr_id} -> {playbook_path}[/green]")

    @pr_app.command("dismiss")
    def pr_dismiss(
        pr_id: str = typer.Argument(..., help="PR ID to dismiss as one-off exception."),
        reason: str = typer.Option("One-off deal concession", "--reason"),
        db_path: Path = typer.Option(Path("runs/rulebook.db"), "--db"),
    ) -> None:
        """Dismiss a Playbook PR as a one-off exception so it does not alter rules."""
        db = RulebookDB(db_path)
        try:
            pr = db.get_pr(pr_id)
            if pr is None:
                console.print(f"[red]PR not found: {pr_id}[/red]")
                raise typer.Exit(code=1)
            pr.status = "dismissed"
            pr.dismiss_reason = reason
            db.save_pr(pr)
        finally:
            db.close()

        console.print(f"[yellow]Dismissed {pr_id} ({reason})[/yellow]")

    @pr_app.command("consolidate")
    def pr_consolidate(
        playbook_path: Path = typer.Option(
            Path("playbook.yaml"), "--playbook", help="Playbook YAML path."
        ),
        db_path: Path = typer.Option(Path("runs/rulebook.db"), "--db"),
        use_llm: bool = typer.Option(
            False, "--use-llm", help="Use LLM fallback for borderline pairs."
        ),
    ) -> None:
        """Semantically deduplicate pending Playbook PRs and auto-accept >=3x deal patterns."""
        settings = RulebookSettings()
        llm = create_llm_client(settings) if use_llm else None
        if not playbook_path.exists():
            console.print(f"[red]Playbook not found: {playbook_path}[/red]")
            raise typer.Exit(code=1)
        db = RulebookDB(db_path)
        try:
            with playbook_write_lock(playbook_path).hold():
                playbook = load_playbook(playbook_path)
                res = consolidate_prs(
                    db,
                    playbook,
                    playbook_path=playbook_path,
                    auto_accept_threshold=settings.pr_auto_accept_threshold,
                    llm_client=llm,
                )
        finally:
            db.close()
        console.print(
            f"[green]Consolidated pending PRs: {res['before_count']} -> {res['after_count']} "
            f"(merged={res['merged_count']}, noise_cleaned={res['cleaned_noise_count']}, "
            f"auto_accepted={res['auto_accepted_count']})[/green]"
        )

    @pr_app.command("revert")
    def pr_revert(
        pr_id: str = typer.Argument(..., help="PR ID to revert from playbook.yaml."),
        playbook_path: Path = typer.Option(
            Path("playbook.yaml"), "--playbook", help="Playbook YAML to update."
        ),
        db_path: Path = typer.Option(Path("runs/rulebook.db"), "--db"),
        force: bool = typer.Option(False, "--force", help="Override lock_state=locked."),
    ) -> None:
        """Surgically revert an approved or auto-accepted Playbook PR."""
        db = RulebookDB(db_path)
        try:
            pr = db.get_pr(pr_id)
            if pr is None:
                console.print(f"[red]PR not found: {pr_id}[/red]")
                raise typer.Exit(code=1)
            with playbook_write_lock(playbook_path).hold():
                playbook = load_playbook(playbook_path)
                try:
                    updated = revert_playbook_pr(playbook, pr, force=force)
                except (LockedRuleError, ValueError) as exc:
                    console.print(f"[red]{exc}[/red]")
                    raise typer.Exit(code=1) from exc
                save_playbook(updated, playbook_path)
                db.save_pr(pr)
                db.index_playbook_precedents(updated)
        finally:
            db.close()
        console.print(f"[yellow]Reverted {pr_id} from {playbook_path}[/yellow]")

    @template_app.command("add")
    def template_add(
        docx_path: Path = typer.Argument(..., help="Standard company template (.docx or .pdf)."),
        db_path: Path = typer.Option(Path("runs/rulebook.db"), "--db", help="SQLite DB path."),
        name: str = typer.Option("", "--name", help="Human-friendly template name."),
        role: Literal["vendor", "customer"] = typer.Option("vendor", "--role"),
        agreement_type: str = typer.Option("B2B SaaS Agreement", "--agreement-type"),
        playbook_path: Path | None = typer.Option(
            None,
            "--playbook",
            "-p",
            help="Optional playbook.yaml to enrich with standard_language.",
        ),
    ) -> None:
        """Register a standard company template for Our-Paper detection & baseline language."""
        profile = build_template_profile(
            docx_path,
            name=name,
            our_role=role,
            agreement_type=agreement_type,
        )
        db = RulebookDB(db_path)
        try:
            db.save_template(profile)
        finally:
            db.close()

        console.print(
            f"[green]Onboarded template '{profile.name}' ({profile.template_id})[/green] "
            f"- {len(profile.clauses)} clauses, {len(profile.shingles)} fingerprint shingles -> {db_path}"
        )

        if playbook_path is not None:
            with playbook_write_lock(playbook_path).hold():
                pb = load_playbook(playbook_path)
                enriched = enrich_playbook_with_template(pb, profile)
                save_playbook(enriched, playbook_path)
            filled = sum(1 for r in enriched.rules if r.standard_language.strip())
            console.print(
                f"[green]Enriched {filled}/{len(enriched.rules)} playbook rules with template language -> {playbook_path}[/green]"
            )

    @template_app.command("list")
    def template_list(
        db_path: Path = typer.Option(Path("runs/rulebook.db"), "--db", help="SQLite DB path."),
    ) -> None:
        """List onboarded company templates."""
        db = RulebookDB(db_path)
        try:
            templates = db.list_templates()
        finally:
            db.close()

        table = Table(title="Onboarded Company Templates")
        table.add_column("ID", style="cyan")
        table.add_column("Name")
        table.add_column("Role")
        table.add_column("Agreement Type")
        table.add_column("Clauses", justify="right")
        table.add_column("Shingles", justify="right")
        for t in templates:
            table.add_row(
                t.template_id,
                t.name,
                t.our_role,
                t.agreement_type,
                str(len(t.clauses)),
                str(len(t.shingles)),
            )
        console.print(table)

    @template_app.command("remove")
    def template_remove(
        template_id: str = typer.Argument(..., help="Template ID to remove."),
        db_path: Path = typer.Option(Path("runs/rulebook.db"), "--db", help="SQLite DB path."),
    ) -> None:
        """Remove an onboarded template from the database."""
        db = RulebookDB(db_path)
        try:
            removed = db.delete_template(template_id)
        finally:
            db.close()
        if not removed:
            console.print(f"[red]Template not found: {template_id}[/red]")
            raise typer.Exit(code=1)
        console.print(f"[yellow]Removed template {template_id}[/yellow]")

    @template_app.command("init-playbook")
    def template_init_playbook(
        docx_path: Path = typer.Argument(..., help="Standard company template (.docx or .pdf)."),
        out: Path = typer.Option(
            Path("playbook.yaml"), "--out", "-o", help="Output Playbook YAML."
        ),
        name: str = typer.Option("", "--name", help="Template display name."),
        role: Literal["vendor", "customer"] = typer.Option("vendor", "--role"),
        db_path: Path | None = typer.Option(
            None, "--db", help="Optional SQLite DB path to register template."
        ),
    ) -> None:
        """Bootstrap a Day-1 draft Living Playbook directly from your standard template."""
        settings = RulebookSettings()
        llm = create_llm_client(settings)
        profile = build_template_profile(docx_path, name=name, our_role=role)
        if db_path is not None:
            db = RulebookDB(db_path)
            try:
                db.save_template(profile)
            finally:
                db.close()
        pb = seed_playbook_from_template(profile, llm)
        with playbook_write_lock(out).hold():
            save_playbook(pb, out)
        console.print(
            f"[green]Seeded {len(pb.rules)} Day-1 draft playbook rules from '{profile.name}' -> {out}[/green]"
        )
