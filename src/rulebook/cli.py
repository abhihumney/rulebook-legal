"""Rulebook CLI assembly (WC-42 split).

The Typer apps and the eager ``--version`` callback stay here; each
command group registers itself from its module under
``rulebook.commands`` (corpus, review, playbook, drive, serve).
"""

from __future__ import annotations

import typer
from rich.console import Console

from rulebook import __version__
from rulebook.commands.corpus import register_corpus_commands
from rulebook.commands.drive import _print_drive_report as _print_drive_report
from rulebook.commands.drive import register_drive_commands
from rulebook.commands.playbook import register_playbook_commands
from rulebook.commands.review import register_review_commands
from rulebook.commands.serve import register_serve_commands
from rulebook.config import RulebookSettings
from rulebook.logging_config import configure_logging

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
    settings = RulebookSettings()
    configure_logging(settings.log_level)
    settings.log_provider_inference()


register_corpus_commands(app)
register_review_commands(app)
register_playbook_commands(pr_app, template_app)
register_drive_commands(drive_app)
register_serve_commands(app)
