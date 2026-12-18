"""Review, sanitize, and feedback commands."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

import typer
from rich.console import Console

from rulebook.config import RulebookSettings
from rulebook.corpus.templates import (
    build_template_profile,
)
from rulebook.llm.client import create_llm_client, create_triage_llm_client
from rulebook.models import ReviewManifest
from rulebook.ooxml.sanitizer import sanitize_docx
from rulebook.playbook.pr_engine import (
    maybe_auto_accept_prs,
)
from rulebook.playbook.store import RulebookDB, load_playbook, playbook_write_lock
from rulebook.review.feedback import analyze_feedback
from rulebook.review.redline_agent import review_document

console = Console()


def register_review_commands(app: typer.Typer) -> None:
    """Register the review commands."""

    @app.command("review")
    def review_cmd(
        docx_path: Path = typer.Argument(
            ..., help="Incoming counterparty .docx or counterparty-marked template .docx."
        ),
        playbook_path: Path = typer.Option(..., "--playbook", "-p", help="Path to playbook.yaml."),
        out: Path = typer.Option(..., "--out", "-o", help="Output redlined .docx path."),
        deal_value: float | None = typer.Option(
            None, "--deal-value", help="Annual contract value."
        ),
        role: Literal["vendor", "customer"] | None = typer.Option(None, "--role"),
        paper_type: Literal["auto", "customer_paper", "our_paper"] = typer.Option(
            "auto", "--paper-type", help="Review mode: auto | customer_paper | our_paper."
        ),
        our_authors: str | None = typer.Option(
            None,
            "--our-authors",
            help="Comma-separated internal lawyer names (filtered out in our_paper mode).",
        ),
        semantic_triage: bool = typer.Option(
            True,
            "--semantic-triage/--no-semantic-triage",
            help="Use LLM semantic triage for non-keyword substantive clauses.",
        ),
        manifest_out: Path | None = typer.Option(
            None, "--manifest", help="Optional JSON path for the ReviewManifest."
        ),
        db_path: Path | None = typer.Option(None, "--db", help="Optional SQLite DB path."),
        template_path: Path | None = typer.Option(
            None, "--template", help="Optional standard template .docx to fingerprint/diff against."
        ),
        max_clauses: int | None = typer.Option(
            None, "--max-clauses", help="Limit review to a sample of N matched clauses."
        ),
    ) -> None:
        """Run the 4-Gate Surgical Redliner on an incoming .docx agreement."""
        settings = RulebookSettings()
        llm = create_llm_client(settings)
        triage_llm = create_triage_llm_client(settings)
        playbook = load_playbook(playbook_path)
        db = RulebookDB(db_path) if db_path else None
        author_set = (
            {a.strip() for a in our_authors.split(",") if a.strip()} if our_authors else None
        )
        ad_hoc_templates = None
        if template_path is not None:
            tpl = build_template_profile(template_path, our_role=role or playbook.our_role)
            ad_hoc_templates = [tpl]
            if db is not None:
                ad_hoc_templates.extend(db.list_templates())
        try:
            manifest = review_document(
                str(docx_path),
                str(out),
                playbook,
                llm,
                db=db,
                deal_value=deal_value,
                our_role=role,
                paper_type=paper_type,
                our_authors=author_set,
                templates=ad_hoc_templates,
                semantic_triage=semantic_triage,
                triage_llm_client=triage_llm,
                max_diff_ratio=settings.max_diff_ratio,
                author=settings.agent_author,
                max_clauses=max_clauses,
                invariant_policy=settings.invariant_policy,
                max_edits_per_10k_words=settings.max_edits_per_10k_words,
            )
        finally:
            if db is not None:
                db.close()

        m_path = manifest_out or out.with_suffix(".manifest.json")
        m_path.write_text(manifest.model_dump_json(indent=2), encoding="utf-8")
        console.print(
            f"[green]Redlined {len(manifest.records)} clauses ({manifest.paper_type}) -> {out}[/green] "
            f"(left {len(manifest.untouched_favorable)} favorable clauses untouched"
            + (
                f", semantic triage rescued {manifest.triage_matched_count} clauses"
                if manifest.triage_matched_count > 0
                else ""
            )
            + (
                f", matched template '{manifest.matched_template}' ({manifest.template_similarity * 100:.1f}%)"
                if manifest.matched_template
                else ""
            )
            + ")"
        )
        u = manifest.usage
        if u.calls > 0:
            console.print(
                f"LLM usage: {u.calls} calls | {u.prompt_tokens:,} in / {u.completion_tokens:,} out "
                f"({u.total_tokens:,} total) | Est. cost: ${u.estimated_cost_usd:.4f} ({u.cost_source})"
            )
        console.print(f"Manifest saved to [bold]{m_path}[/bold]")

    @app.command("sanitize")
    def sanitize_cmd(
        docx_path: Path = typer.Argument(..., help="Reviewed .docx with [INTERNAL] comments."),
        out: Path = typer.Option(..., "--out", "-o", help="Clean counterparty-ready .docx."),
        author: str = typer.Option(
            "Legal Team", "--author", help="Author name for kept revisions."
        ),
        agent_author: str = typer.Option("Rulebook AI", "--agent-author"),
    ) -> None:
        """Strip [INTERNAL] comments and re-attribute AI edits before sending to customer."""
        stats = sanitize_docx(
            docx_path,
            out,
            agent_author=agent_author,
            target_author=author,
        )
        console.print(
            f"[green]Sanitized -> {out}[/green] "
            f"(removed {stats['internal_comments_removed']} internal comments, "
            f"cleaned {stats['external_comments_cleaned']} external prefixes, "
            f"re-attributed {stats['revisions_reattributed']} items)"
        )

    @app.command("feedback")
    def feedback_cmd(
        original: Path = typer.Option(..., "--original", help="Original incoming v0.docx."),
        ai_v1: Path = typer.Option(..., "--ai-v1", help="AI-redlined AI_v1.docx."),
        manifest_path: Path = typer.Option(..., "--manifest", help="Run manifest JSON."),
        lawyer_v2: Path = typer.Option(..., "--lawyer-v2", help="Lawyer-reviewed Lawyer_v2.docx."),
        playbook_path: Path = typer.Option(..., "--playbook", help="Living Playbook YAML."),
        db_path: Path = typer.Option(Path("runs/rulebook.db"), "--db", help="SQLite DB path."),
        deal_name: str = typer.Option("", "--deal-name"),
        deal_value: float | None = typer.Option(None, "--deal-value"),
    ) -> None:
        """Diff AI_v1 vs Lawyer_v2 and generate human-approved Playbook PR proposals."""
        settings = RulebookSettings()
        manifest = ReviewManifest.model_validate_json(manifest_path.read_text(encoding="utf-8"))
        db = RulebookDB(db_path)
        try:
            with playbook_write_lock(playbook_path).hold():
                playbook = load_playbook(playbook_path)
                items, prs = analyze_feedback(
                    original,
                    ai_v1,
                    manifest,
                    lawyer_v2,
                    playbook,
                    db=db,
                    deal_name=deal_name,
                    deal_value=deal_value,
                    repeat_threshold=settings.pr_repeat_threshold,
                    run_id=manifest.run_id,
                )
                _, auto_accepted = maybe_auto_accept_prs(
                    playbook,
                    prs,
                    db,
                    playbook_path=playbook_path,
                    threshold=settings.pr_auto_accept_threshold,
                )
        finally:
            db.close()

        console.print(
            f"[green]Recorded {len(items)} feedback signals; generated {len(prs)} Playbook PR(s) "
            f"({len(auto_accepted)} auto-accepted).[/green]"
        )
        for pr in prs:
            console.print(f"  - [{pr.pr_id}] ({pr.status}, {pr.change_type}) {pr.summary}")
