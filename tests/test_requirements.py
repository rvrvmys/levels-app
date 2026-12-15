"""requirements.txt lists every third-party package the app imports (a missing one only shows on a fresh Streamlit Cloud deploy)."""
import ast
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_every_import_is_in_requirements():
    wanted = {line.strip().lower() for line in (ROOT / "requirements.txt").read_text().split() if line.strip()}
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
