"""requirements.txt lists every third-party package the app imports (a missing one only shows on a fresh Streamlit Cloud deploy)."""
import ast
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_every_import_is_in_requirements():
    wanted = {re.split(r"[<>=!~\[; ]", line.strip(), maxsplit=1)[0].lower()          # name before any version pin
              for line in (ROOT / "requirements.txt").read_text().splitlines() if line.strip() and not line.startswith("#")}
    local = {p.stem for p in ROOT.glob("*.py")}
    found = set()
    for f in ROOT.glob("*.py"):
        for node in ast.walk(ast.parse(f.read_text())):
            if isinstance(node, ast.Import):
                found |= {a.name.split(".")[0] for a in node.names}
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                found.add(node.module.split(".")[0])
    third_party = {m for m in found - local if m not in sys.stdlib_module_names}
    assert third_party <= wanted, f"missing from requirements.txt: {sorted(third_party - wanted)}"


def test_every_requirement_is_pinned_below_next_major():
    """Owner, 2026-12-19: a Streamlit Cloud reboot installs the newest versions; each package has an upper bound so a
    breaking major release cannot take the app down."""
    for line in (ROOT / "requirements.txt").read_text().splitlines():
        if line.strip() and not line.startswith("#"):
            assert "<" in line, f"pin {line!r} as name<next major"
