"""The zone code is the same in this repo and in AutoTasks (ZONE_RULES.md there); compared when AutoTasks is beside this folder."""
import ast
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent.parent
THERE = next((d / "markethealth" for d in (HERE.parent / n for n in ("AutoTasks", "autotasks")) if (d / "markethealth" / "zone_tools.py").exists()), None)
pytestmark = pytest.mark.skipif(THERE is None, reason="AutoTasks is not beside this folder")


def test_zone_tools_is_the_same_file():
    text = lambda p: p.read_text(encoding="utf-8").replace("\r\n", "\n")
    assert text(HERE / "zone_tools.py") == text(THERE / "zone_tools.py")


def test_support_resistance_is_the_same_code():
    def code(p):
        body = ast.parse(p.read_text(encoding="utf-8")).body
        first = {}
        for n in body:                                       # the script's own functions (the first of a name)
            if isinstance(n, ast.FunctionDef):
                first.setdefault(n.name, ast.dump(n))
        frames = next(ast.literal_eval(n.value) for n in body if isinstance(n, ast.Assign) and n.targets[0].id == "TIMEFRAMES")
        return [first[k] for k in ("atr", "find_pivots", "build_zones")], {t: (c["pivot_window"], c["max_zones"]) for t, c in frames.items()}
    assert code(HERE / "spy_qqq_levels.py") == code(THERE / "spy_qqq_levels.py")


def test_as_many_days_as_stdist():
    """The bars before the 3 years (for the ATR of the first weeks) decide whether the oldest zones are found (MSTR, 2026-12-27)."""
    import re
    import spy_qqq_levels as lv
    days = int(re.search(r"^HISTORY_DAYS = (\d+)", (THERE.parent / "stdist" / "scan.py").read_text(encoding="utf-8"), re.M).group(1))
    assert {int(float(c["fetch_period"].rstrip("y")) * lv.FETCH_DAYS_PER_YEAR) + lv.FETCH_EXTRA_DAYS for c in lv.TIMEFRAMES.values()} == {days}
