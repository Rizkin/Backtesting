"""Local monitoring UI. Bind loopback unless --allow-remote is set."""

from __future__ import annotations

import webbrowser
from typing import Annotated

import typer
import uvicorn

from levbt.ui.app import create_app, is_loopback

ui_app = typer.Typer(no_args_is_help=True, help="Local monitoring UI.")


@ui_app.command("serve")
def serve(
    port: Annotated[int, typer.Option("--port")] = 8787,
    host: Annotated[str, typer.Option("--host")] = "127.0.0.1",
    allow_remote: Annotated[bool, typer.Option("--allow-remote")] = False,
    no_open: Annotated[bool, typer.Option("--no-open")] = False,
) -> None:
    """Serve the UI. Loopback only unless --allow-remote is passed."""
    if not is_loopback(host) and not allow_remote:
        typer.echo(
            "Refusing non-loopback --host without --allow-remote "
            "(there is no authentication).",
            err=True,
        )
        raise typer.Exit(code=1)
    if allow_remote and not is_loopback(host):
        typer.echo(
            "WARNING: --allow-remote binds a host with no auth. Laptop-only use.",
            err=True,
        )
    app = create_app()
    if not no_open:
        webbrowser.open(f"http://{host}:{port}/")
    uvicorn.run(app, host=host, port=port, log_level="info")
