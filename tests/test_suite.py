# tests/test_suite.py - pytest 入口：每個 check_*.py 一個測試案例
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from run_all import HERE, run_script  # noqa: E402


@pytest.mark.parametrize("script", sorted(HERE.glob("check_*.py")), ids=lambda p: p.stem)
def test_script(script):
    good, out, err = run_script(script)
    assert good, "\n".join(l for l in out.splitlines() if "[FAIL]" in l) + "\n" + err[-1500:]
