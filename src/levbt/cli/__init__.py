"""levbt command line entry point."""

from __future__ import annotations

import time
from pathlib import Path
from typing import Annotated

import typer

from levbt import __version__
from levbt.cli.ui import ui_app
from levbt.obs.progress import Progress

app = typer.Typer(name="levbt", no_args_is_help=True)
app.add_typer(ui_app, name="ui")


@app.callback()
def main(
    ctx: typer.Context,
    progress: Annotated[Path | None, typer.Option("--progress")] = None,
    job_id: Annotated[str | None, typer.Option("--job-id")] = None,
) -> None:
    """Research backtester for leveraged products."""
    ctx.ensure_object(dict)
    ctx.obj["progress"] = Progress(job_id=job_id or "", path=progress)


def _progress(ctx: typer.Context) -> Progress:
    prog = ctx.obj["progress"]
    assert isinstance(prog, Progress)
    return prog


@app.command()
def version(ctx: typer.Context) -> None:
    """Print the installed levbt version."""
    prog = _progress(ctx)
    try:
        typer.echo(__version__)
        prog.done()
    except Exception as exc:
        prog.failed(str(exc))
        raise


@app.command(hidden=True, name="debug-sleep")
def debug_sleep(
    ctx: typer.Context,
    seconds: Annotated[float, typer.Option("--seconds")] = 30.0,
) -> None:
    """Test helper: sleep while emitting progress. Not a user verb."""
    prog = _progress(ctx)
    steps = max(int(seconds * 10), 1)
    try:
        for i in range(steps):
            prog.emit(stage="sleep", step=i + 1, total=steps, msg="sleep")
            time.sleep(seconds / steps)
        prog.done()
    except Exception as exc:
        prog.failed(str(exc))
        raise
