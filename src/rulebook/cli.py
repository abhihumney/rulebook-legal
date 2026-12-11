"""Rulebook CLI: inspect-corpus, mine, graph, review, sanitize, feedback, pr."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

import typer
from rich.console import Console
from rich.table import Table

from rulebook import __version__
from rulebook.config import RulebookSettings
from rulebook.corpus.scanner import scan_corpus
from rulebook.corpus.templates import (
    build_template_profile,
    enrich_playbook_with_template,
    seed_playbook_from_template,
)
from rulebook.corpus.trajectory import auto_detect_internal_authors, mine_playbook
from rulebook.drive.client import WATCHED_FOLDERS, create_drive_backend
from rulebook.drive.sync import DriveSyncEngine, DriveSyncReport
from rulebook.llm.client import create_llm_client, create_triage_llm_client
from rulebook.logging_config import configure_logging
from rulebook.models import CompanyProfile, DealTriplet, ReviewManifest
from rulebook.ooxml.parser import parse_docx
from rulebook.ooxml.sanitizer import sanitize_docx
from rulebook.playbook.baseline import apply_profile_to_playbook
from rulebook.playbook.pr_engine import (
    LockedRuleError,
    apply_playbook_pr,
    maybe_auto_accept_prs,
    revert_playbook_pr,
)
from rulebook.playbook.store import RulebookDB, load_playbook, save_playbook
from rulebook.review.benchmark import benchmark_against_ground_truth
from rulebook.review.feedback import analyze_feedback, consolidate_prs
from rulebook.review.graph import build_contract_graph
from rulebook.review.redline_agent import review_document

app = typer.Typer(
    name="rulebook",
    help="Open-source B2B legal contract redlining & Living Playbook engine.",
    no_args_is_help=True,
)
pr_app = typer.Typer(help="Manage human-approved Playbook PR proposals.")
template_app = typer.Typer(help="Onboard and manage standard company contract templates.")
drive_app = typer.Typer(help="Sync and watch Google Drive workflow folders.")
app.add_typer(pr_app, name="pr")
app.add_typer(template_app, name="template")
app.add_typer(drive_app, name="drive")

console = Console()


def _version_callback(value: bool) -> None:
    if value:
        typer.echo(f"rulebook {__version__}")
        raise typer.Exit()


@app.callback()
def _main_callback(
    version: bool | None = typer.Option(
        None,
        "--version",
        "-v",
        is_eager=True,
        callback=_version_callback,
        help="Show the Rulebook version and exit.",
    ),
) -> None:
    """Rulebook command group entry point (version flag only)."""
    # Structured JSON logging (WC-34) for the review and Drive paths;
    # the API entrypoint configures the same handler in create_app.
    configure_logging(RulebookSettings().log_level)


@app.command("inspect-corpus")
def inspect_corpus(
    corpus_dir: Path = typer.Argument(..., help="Directory of historical deals/agreements."),
    json_out: Path | None = typer.Option(None, "--json-out", help="Write full JSON summary."),
) -> None:
    """Scan an agreements folder into DealTriplets and inspect OOXML revisions/authors."""
    triplets: list[DealTriplet] = scan_corpus(corpus_dir)

    table = Table(title=f"Rulebook Corpus Inspection ({len(triplets)} groups)")
    table.add_column("Deal", style="bold cyan")
    table.add_column("Paper Type")
    table.add_column("Initial (v0)")
    table.add_column("Rounds", justify="right")
    table.add_column("Final")
    table.add_column("Tracked / Comments", justify="right")
    table.add_column("Authors")

    total_files = 0
    for t in triplets:
        files_in_deal = (
            ([t.initial_file] if t.initial_file else [])
            + t.negotiation_rounds
            + ([t.final_file] if t.final_file else [])
            + t.addenda
        )
        total_files += len(files_in_deal)
        tc_sum = sum(f.tracked_change_count for f in files_in_deal)
        c_sum = sum(f.comment_count for f in files_in_deal)
        table.add_row(
            t.deal_name,
            t.paper_type,
            t.initial_file.filename[:32] if t.initial_file else "-",
            str(len(t.negotiation_rounds)),
            t.final_file.filename[:32] if t.final_file else "-",
            f"{tc_sum} / {c_sum}",
            ", ".join(t.all_authors[:4]) + ("..." if len(t.all_authors) > 4 else ""),
        )

    console.print(table)
    console.print(f"[green]Total parsed files:[/green] {total_files}")

    if json_out is not None:
        json_out.parent.mkdir(parents=True, exist_ok=True)
        json_out.write_text(
            json.dumps([t.model_dump(mode="json") for t in triplets], indent=2),
            encoding="utf-8",
        )
        console.print(f"Wrote corpus summary to [bold]{json_out}[/bold]")


@app.command("mine")
def mine(
    corpus_dir: Path = typer.Argument(..., help="Directory of historical negotiation triplets."),
    out: Path = typer.Option(
        Path("playbook.yaml"), "--out", "-o", help="Output playbook YAML path."
    ),
    our_role: Literal["vendor", "customer"] = typer.Option("vendor", "--our-role"),
    our_authors: str | None = typer.Option(
        None, "--our-authors", help="Comma-separated internal lawyer author names."
    ),
    exclude_deals: str | None = typer.Option(
        None, "--exclude-deals", help="Comma-separated deal names to hold out from mining."
    ),
    db_path: Path | None = typer.Option(
        None, "--db", help="Optional SQLite DB path to index mined precedents."
    ),
) -> None:
    """Mine Initial -> Redline Rounds -> Final trajectories into a Living Playbook YAML."""
    settings = RulebookSettings()
    llm = create_llm_client(settings)
    triplets = scan_corpus(corpus_dir)
    author_set = {a.strip() for a in our_authors.split(",") if a.strip()} if our_authors else None
    exclude_set = (
        {d.strip() for d in exclude_deals.split(",") if d.strip()} if exclude_deals else None
    )
    if author_set is None:
        excluded_norm = {d.lower() for d in (exclude_set or set())}
        detected = auto_detect_internal_authors(
            [t for t in triplets if t.deal_name.lower() not in excluded_norm]
        )
        if detected:
            console.print(f"Auto-detected internal authors: {', '.join(sorted(detected))}")
            author_set = detected

    playbook = mine_playbook(
        triplets,
        llm,
        our_role=our_role,
        our_authors=author_set,
        exclude_deals=exclude_set,
    )
    save_playbook(playbook, out)
    console.print(f"[green]Mined {len(playbook.rules)} playbook rules -> {out}[/green]")

    if db_path is not None:
        db = RulebookDB(db_path)
        count = db.index_playbook_precedents(playbook)
        db.close()
        console.print(f"Indexed {count} precedents in {db_path}")


@app.command("benchmark")
def benchmark_cmd(
    original: Path = typer.Option(
        ..., "--original", help="Original clean incoming or counterparty-marked .docx."
    ),
    ai_v1: Path = typer.Option(..., "--ai-v1", help="AI-redlined .docx."),
    manifest_path: Path = typer.Option(..., "--manifest", help="ReviewManifest JSON."),
    ground_truth: Path = typer.Option(..., "--ground-truth", help="Lawyer's real redlined .docx."),
    our_authors: str | None = typer.Option(
        None, "--our-authors", help="Optional comma-separated internal lawyer names."
    ),
    paper_type: Literal["auto", "customer_paper", "our_paper"] = typer.Option(
        "auto", "--paper-type", help="Agreement flow: auto | customer_paper | our_paper."
    ),
    json_out: Path | None = typer.Option(None, "--json-out", help="Write benchmark JSON."),
) -> None:
    """Benchmark AI_v1.docx against a legal team's real redlined ground-truth .docx."""
    manifest = ReviewManifest.model_validate_json(manifest_path.read_text(encoding="utf-8"))
    author_set = {a.strip() for a in our_authors.split(",") if a.strip()} if our_authors else None
    res = benchmark_against_ground_truth(
        original,
        ai_v1,
        manifest,
        ground_truth,
        our_authors=author_set,
        paper_type=paper_type,
    )

    table = Table(title="Rulebook Blind Holdout Benchmark")
    table.add_column("Metric", style="bold cyan")
    table.add_column("Value")
    table.add_row("Paper Type", str(res["paper_type"]))
    table.add_row("Total Paragraphs (v0)", str(res["total_paragraphs"]))
    if res.get("counterparty_marked_paragraphs", 0) > 0:
        table.add_row("Counterparty Marked Paragraphs", str(res["counterparty_marked_paragraphs"]))
    if res.get("triage_matched_count", 0) > 0:
        table.add_row("Semantic Triage Rescued", str(res["triage_matched_count"]))
    table.add_row("AI Edited Clauses", str(res["ai_edited_clauses"]))
    table.add_row("AI Untouched Favorable", str(res["ai_untouched_favorable"]))
    table.add_row("Ground-Truth Edited Paragraphs", str(res["ground_truth_edited_paragraphs"]))
    table.add_row(
        "Paragraph Recall",
        f"{res['paragraph_recall'] * 100:.1f}% ({res['matched_paragraphs']}/{res['ground_truth_edited_paragraphs']})",
    )
    table.add_row("Ground-Truth Topics", ", ".join(res["ground_truth_topics"]) or "-")
    table.add_row("AI Topics", ", ".join(res["ai_topics"]) or "-")
    table.add_row("Topic Recall", f"{res['topic_recall'] * 100:.1f}%")
    table.add_row("AI Avg Diff Ratio", f"{res['ai_avg_diff_ratio']:.3f}")
    table.add_row("Lawyer Avg Diff Ratio", f"{res['ground_truth_avg_diff_ratio']:.3f}")
    usage = res.get("usage") or {}
    if usage.get("total_tokens", 0) > 0:
        table.add_row(
            "Tokens / Est. Cost",
            f"{usage['total_tokens']:,} tokens ({usage.get('calls', 0)} calls) | ${usage.get('estimated_cost_usd', 0.0):.4f}",
        )
    console.print(table)

    if json_out is not None:
        json_out.parent.mkdir(parents=True, exist_ok=True)
        json_out.write_text(json.dumps(res, indent=2), encoding="utf-8")
        console.print(f"Wrote benchmark report to [bold]{json_out}[/bold]")


@app.command("graph")
def graph_cmd(
    docx_path: Path = typer.Argument(..., help="Path to a .docx contract."),
    our_role: Literal["vendor", "customer"] = typer.Option("vendor", "--role"),
    json_out: Path | None = typer.Option(None, "--json-out", help="Write full graph JSON."),
) -> None:
    """Build and inspect the Contract Dependency Graph (Party Map, Defined Terms, Cross-Refs)."""
    doc = parse_docx(docx_path)
    cg = build_contract_graph(doc, our_role=our_role)

    console.print(
        f"[bold]Contract Graph:[/bold] {docx_path.name} "
        f"(paragraphs={len(doc.paragraphs)}, tables={doc.tables_count}, numbering={doc.has_numbering})"
    )
    console.print(
        f"  Party Role Map: us={cg.party_map.us_labels} | counterparty={cg.party_map.counterparty_labels}"
    )
    console.print(
        f"  Defined Terms: {len(cg.defined_terms)} | Cross-References/Links: {len(cg.cross_references)} | Sections: {len(cg.section_map)}"
    )

    if cg.defined_terms:
        t = Table(title="Sample Defined Terms (top 10)")
        t.add_column("Term", style="cyan")
        t.add_column("Section")
        t.add_column("Paragraph #", justify="right")
        for dt in cg.defined_terms[:10]:
            t.add_row(dt.term, dt.section or "-", str(dt.paragraph_index))
        console.print(t)

    if json_out is not None:
        json_out.parent.mkdir(parents=True, exist_ok=True)
        json_out.write_text(cg.model_dump_json(indent=2), encoding="utf-8")
        console.print(f"Wrote graph JSON to [bold]{json_out}[/bold]")


@app.command("review")
def review_cmd(
    docx_path: Path = typer.Argument(
        ..., help="Incoming counterparty .docx or counterparty-marked template .docx."
    ),
    playbook_path: Path = typer.Option(..., "--playbook", "-p", help="Path to playbook.yaml."),
    out: Path = typer.Option(..., "--out", "-o", help="Output redlined .docx path."),
    deal_value: float | None = typer.Option(None, "--deal-value", help="Annual contract value."),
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
    author_set = {a.strip() for a in our_authors.split(",") if a.strip()} if our_authors else None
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
    author: str = typer.Option("Legal Team", "--author", help="Author name for kept revisions."),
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
    playbook = load_playbook(playbook_path)
    manifest = ReviewManifest.model_validate_json(manifest_path.read_text(encoding="utf-8"))
    db = RulebookDB(db_path)
    try:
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
    use_llm: bool = typer.Option(False, "--use-llm", help="Use LLM fallback for borderline pairs."),
) -> None:
    """Semantically deduplicate pending Playbook PRs and auto-accept >=3x deal patterns."""
    settings = RulebookSettings()
    llm = create_llm_client(settings) if use_llm else None
    playbook = load_playbook(playbook_path) if playbook_path.exists() else None
    if playbook is None:
        console.print(f"[red]Playbook not found: {playbook_path}[/red]")
        raise typer.Exit(code=1)
    db = RulebookDB(db_path)
    try:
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
        None, "--playbook", "-p", help="Optional playbook.yaml to enrich with standard_language."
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
    out: Path = typer.Option(Path("playbook.yaml"), "--out", "-o", help="Output Playbook YAML."),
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
    save_playbook(pb, out)
    console.print(
        f"[green]Seeded {len(pb.rules)} Day-1 draft playbook rules from '{profile.name}' -> {out}[/green]"
    )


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
        None, "--max-spend-usd", help="Daily LLM spend cap in USD for Drive sync (0 = unlimited)."
    ),
) -> None:
    """Run one incremental sync cycle across all 6 watched Google Drive folders."""
    settings = RulebookSettings()
    author_set = {a.strip() for a in our_authors.split(",") if a.strip()} if our_authors else None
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
    interval: int | None = typer.Option(None, "--interval", help="Polling interval in seconds."),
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
    author_set = {a.strip() for a in our_authors.split(",") if a.strip()} if our_authors else None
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


@app.command("serve")
def serve_cmd(
    playbook_path: Path = typer.Option(Path("playbook.yaml"), "--playbook", "-p"),
    db_path: Path = typer.Option(Path("runs/rulebook.db"), "--db"),
    uploads_dir: Path = typer.Option(Path("runs/web_uploads"), "--uploads-dir"),
    host: str = typer.Option("127.0.0.1", "--host"),
    port: int = typer.Option(8000, "--port"),
) -> None:
    """Start the FastAPI backend server for the Legal Team Web UI."""
    try:
        import uvicorn

        from rulebook.api.server import create_app
    except ImportError as exc:
        console.print(
            "[red]Web UI API dependencies are not installed. Run: uv sync --extra web[/red]"
        )
        raise typer.Exit(code=1) from exc

    console.print(
        f"[bold green]Starting Rulebook API server[/bold green] at http://{host}:{port} "
        f"(playbook={playbook_path}, db={db_path})"
    )
    console.print(
        "Start the Next.js Web UI with: [cyan]cd web && pnpm dev[/cyan] -> http://localhost:3000"
    )
    api = create_app(
        playbook_path=playbook_path,
        db_path=db_path,
        uploads_dir=uploads_dir,
    )
    uvicorn.run(api, host=host, port=port)


@app.command("init-saas")
def init_saas_cmd(
    out: Path = typer.Option(
        Path("playbook.yaml"), "--out", "-o", help="Output Playbook YAML path."
    ),
    db_path: Path = typer.Option(Path("runs/rulebook.db"), "--db", help="SQLite DB path."),
    company: str = typer.Option("", "--company", help="Company legal name."),
    email: str = typer.Option("", "--email", help="Legal notice email address."),
    role: Literal["vendor", "customer"] = typer.Option("vendor", "--role"),
    gov_law: str = typer.Option("Delaware", "--gov-law", help="Preferred governing law state."),
    cap: str = typer.Option("1x 12-month fees", "--cap", help="Standard liability cap."),
    payment_terms: str = typer.Option("Net 30", "--payment-terms", help="Preferred payment terms."),
    replace: bool = typer.Option(
        False, "--replace", help="Replace existing rules instead of merging."
    ),
) -> None:
    """Seed a parameterized 20-clause Series A/B SaaS Playbook and Company Profile ($0)."""
    now = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    profile = CompanyProfile(
        company_legal_name=company.strip(),
        our_role=role,
        legal_notice_email=email.strip(),
        preferred_governing_law=gov_law.strip() or "Delaware",
        liability_cap=cap.strip() or "1x 12-month fees",
        payment_terms_preferred=payment_terms.strip() or "Net 30",
        onboarding_completed=True,
        onboarding_tier="profile_only",
        updated_at=now,
    )
    existing = load_playbook(out) if out.exists() else None
    pb, stats = apply_profile_to_playbook(existing, profile, mode="replace" if replace else "merge")
    save_playbook(pb, out)
    db = RulebookDB(db_path)
    try:
        db.save_company_profile(profile)
        db.index_playbook_precedents(pb)
    finally:
        db.close()
    console.print(
        f"[green]Initialized {len(pb.rules)}-clause SaaS Playbook -> {out}[/green] "
        f"(added={stats['added']}, refreshed={stats['refreshed']}, preserved={stats['preserved']}; db={db_path})"
    )
