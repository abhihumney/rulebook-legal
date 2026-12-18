"""Corpus inspection, mining, benchmark, and graph commands."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Literal

import typer
from rich.console import Console
from rich.table import Table

from rulebook.config import RulebookSettings
from rulebook.corpus.scanner import scan_corpus
from rulebook.corpus.trajectory import auto_detect_internal_authors, mine_playbook
from rulebook.llm.client import create_llm_client
from rulebook.models import DealTriplet, ReviewManifest
from rulebook.ooxml.parser import parse_docx
from rulebook.playbook.store import RulebookDB, playbook_write_lock, save_playbook
from rulebook.review.benchmark import benchmark_against_ground_truth
from rulebook.review.graph import build_contract_graph

console = Console()


def register_corpus_commands(app: typer.Typer) -> None:
    """Register the corpus commands."""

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
        corpus_dir: Path = typer.Argument(
            ..., help="Directory of historical negotiation triplets."
        ),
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
        author_set = (
            {a.strip() for a in our_authors.split(",") if a.strip()} if our_authors else None
        )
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
        with playbook_write_lock(out).hold():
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
        ground_truth: Path = typer.Option(
            ..., "--ground-truth", help="Lawyer's real redlined .docx."
        ),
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
        author_set = (
            {a.strip() for a in our_authors.split(",") if a.strip()} if our_authors else None
        )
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
            table.add_row(
                "Counterparty Marked Paragraphs", str(res["counterparty_marked_paragraphs"])
            )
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
