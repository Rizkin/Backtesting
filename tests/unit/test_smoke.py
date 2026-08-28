"""Skeleton smoke test: the package imports and the CLI is invocable."""

from typer.testing import CliRunner

import levbt
from levbt.cli import app


def test_version_present() -> None:
    assert levbt.__version__


def test_indicator_namespace_exposed() -> None:
    assert levbt.ind is not None


def test_cli_app_constructed() -> None:
    assert app.info.name == "levbt"


def test_cli_version_runs() -> None:
    # A Typer app with no registered command raises at get_command(), so this
    # exercises the console-script path rather than just constructing the app.
    result = CliRunner().invoke(app, ["version"])
    assert result.exit_code == 0
    assert levbt.__version__ in result.stdout
