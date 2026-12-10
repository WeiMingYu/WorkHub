# tests/run_all.py - 依序執行所有 check_*.py，任何一個失敗就回傳非 0
# 用法：python tests/run_all.py        （或 pytest tests/）
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def run_script(path: Path):
    r = subprocess.run([sys.executable, str(path)], capture_output=True, text=True, encoding="utf-8",
                       env=None, cwd=str(HERE.parent), timeout=600)
    bad = r.returncode != 0 or "[FAIL]" in r.stdout or "Traceback" in r.stderr
    return (not bad), r.stdout, r.stderr


def main() -> int:
    failed = []
    for p in sorted(HERE.glob("check_*.py")):
        good, out, err = run_script(p)
        print(f"{'PASS' if good else 'FAIL'}  {p.name}  ({out.count('[ok]')} checks)")
        if not good:
            failed.append(p.name)
            print("\n".join(l for l in out.splitlines() if "[FAIL]" in l))
            print(err[-1500:])
    print("\nALL PASSED" if not failed else f"\nFAILED: {failed}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
