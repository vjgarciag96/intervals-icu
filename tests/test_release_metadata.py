"""The MCP Registry rejects a release whose versions or mcp-name marker disagree."""

import json
import re
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PYPROJECT = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]
SERVER = json.loads((ROOT / "server.json").read_text())


def test_versions_match():
    assert SERVER["version"] == PYPROJECT["version"]
    assert [p["version"] for p in SERVER["packages"]] == [PYPROJECT["version"]]


def test_registry_entry_points_at_this_package():
    assert [p["identifier"] for p in SERVER["packages"]] == [PYPROJECT["name"]]


def test_server_runs_under_the_package_name():
    # Clients run a PyPI server as `uvx <package>`, which needs a script of that name.
    assert PYPROJECT["scripts"][PYPROJECT["name"]] == "intervals_icu.mcp_server:main"


def test_readme_proves_ownership_of_the_server_name():
    readme = (ROOT / PYPROJECT["readme"]).read_text()
    assert re.search(rf"mcp-name: {re.escape(SERVER['name'])}(\s|-->)", readme)


def test_registry_description_fits_the_limit():
    assert len(SERVER["description"]) <= 100
