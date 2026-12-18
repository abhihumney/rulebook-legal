"""API server and SaaS playbook seeding commands."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

import typer
from rich.console import Console

from rulebook.config import RulebookSettings
from rulebook.models import CompanyProfile
from rulebook.playbook.baseline import apply_profile_to_playbook
from rulebook.playbook.store import (
    RulebookDB,
    load_playbook,
    playbook_write_lock,
    save_playbook,
)

console = Console()


def uvicorn_server_kwargs(host: str, port: int) -> dict[str, Any]:
    """Explicit Uvicorn options for ``rulebook serve``.

    Uvicorn defaults to ``proxy_headers=True`` with a loopback
    ``forwarded_allow_ips`` list, which lets any local caller rewrite
    ``request.client.host`` through ``X-Forwarded-For``. The API rate
    limiter keys on that address, so the default would let a caller
    rotate its header to bypass the burst guard. The CLI server is the
    edge in the shipped single-host setup: disable proxy-header trust
    entirely rather than relying on the framework default.
    """
    return {
        "host": host,
        "port": port,
        "proxy_headers": False,
        "forwarded_allow_ips": "",
    }


def register_serve_commands(app: typer.Typer) -> None:
    """Register the serve commands."""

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

        if host.strip().lower() not in {"127.0.0.1", "localhost", "::1"}:
            settings = RulebookSettings()
            if not settings.api_key.get_secret_value().strip():
                console.print(
                    f"WARNING: binding to {host} without RULEBOOK_API_KEY set. "
                    "The API has no shared key and must stay on localhost, a "
                    "private network, or behind an authenticated reverse proxy.",
                    style="bold yellow",
                )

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
        uvicorn.run(api, **uvicorn_server_kwargs(host, port))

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
        payment_terms: str = typer.Option(
            "Net 30", "--payment-terms", help="Preferred payment terms."
        ),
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
        with playbook_write_lock(out).hold():
            existing = load_playbook(out) if out.exists() else None
            pb, stats = apply_profile_to_playbook(
                existing, profile, mode="replace" if replace else "merge"
            )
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
