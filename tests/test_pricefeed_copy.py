"""pricefeed.py is the same text as AutoTasks' common/pricefeed.py (owner, 2026-12-23: one price code for every app).
Change it in AutoTasks, run "python -m common.sync_pricefeed" there and push both. Skipped without AutoTasks beside this folder."""
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parents[1]


def test_pricefeed_is_autotasks_copy():
    theirs = next((p for n in ("AutoTasks", "autotasks") if (p := HERE.parent / n / "common" / "pricefeed.py").is_file()), None)
    if theirs is None:
        pytest.skip("AutoTasks is not beside this folder")
    a, b = ((p.read_bytes().replace(b"\r\n", b"\n")) for p in (HERE / "pricefeed.py", theirs))
    assert a == b, 'pricefeed.py differs from AutoTasks: run "python -m common.sync_pricefeed" in AutoTasks'
