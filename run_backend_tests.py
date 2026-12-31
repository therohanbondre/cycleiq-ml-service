"""Programmatic backend test runner that persists a summary artifact.

PowerShell tool sessions intermittently swallow long-running pytest stdout, so
this wrapper writes tests/test_reports/backend_pytest_ROOTCAUSE.txt itself.
Run from ml-service root: python run_backend_tests.py [extra pytest args]
"""
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent
REPORT = ROOT / "tests" / "test_reports" / "backend_pytest_ROOTCAUSE.txt"


def main() -> int:
    args = sys.argv[1:]
    paths = [a for a in args if not a.startswith("-")]
    targets = paths if paths else ["tests"]
    fixed = ["-q", "--tb=short", "--no-header",
             "--junitxml=tests/test_reports/backend_pytest_ROOTCAUSE.xml"]
    args = targets + [a for a in args if a.startswith("-")] + fixed
    t0 = time.time()
    code = pytest.main(args)
    lines = [
        f"exit_code: {code}",
        f"duration_s: {time.time() - t0:.1f}",
        f"command: pytest {' '.join(args)}",
    ]
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
