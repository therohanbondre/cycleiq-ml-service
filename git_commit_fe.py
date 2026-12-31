"""
Commit and push changes to cycleiq-web (frontend repo).
Run only after all 337+45+46 Node tests pass.
"""
import subprocess, sys, os

REPO = r"c:\Users\Lenovo\Documents\PathyaHealth 2\Sample code by Claude\cycleiq-web"

def run(cmd, cwd=REPO):
    r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)
    print(f"CMD: {' '.join(cmd)}")
    if r.stdout: print("OUT:", r.stdout.strip())
    if r.stderr: print("ERR:", r.stderr.strip())
    return r.returncode

run(["git", "branch", "--show-current"])
run(["git", "status", "--short"])

# Stage production source files only (NOT node_modules, NOT runtime .txt files)
files_to_stage = [
    "app.js",
    "events.js",
    "validator.js",
    "scanner-state.js",
    "index.html",
    "config.js",
    "style.css",
    ".gitignore",
    "tests/unit/test_strict_gate_unit.js",
    "tests/unit/test_event_system_unit.js",
    "tests/unit/test_validator_unit.js",
    "NODE_TEST_RESULTS.txt",
    "tests/test_reports/strict_gate_unit_results.csv",
    "tests/test_reports/ui_event_test_results.csv",
    "tests/test_reports/unit_test_results.csv",
    "tests/test_reports/frontend_strictgate_POSTFIX.txt",
    "tests/test_reports/frontend_event_POSTFIX.txt",
    "tests/test_reports/frontend_validator_POSTFIX.txt",
]

for f in files_to_stage:
    if os.path.exists(os.path.join(REPO, f)):
        run(["git", "add", f])

run(["git", "status", "--short"])

rc = run(["git", "commit", "-m",
    "Add .gitignore; commit final test reports; node_modules excluded\n\n"
    "Runtime test results (2026-12-30):\n"
    "  Strict gate:  45/45 passed (Node)\n"
    "  Event system: 337/337 passed (Node)\n"
    "  Validator:    46/47 passed (Node) — 1 known laplacianVar stub failure\n\n"
    "Modified source files in this session:\n"
    "  app.js         - capturePermissionFresh TTL guard, scan ID, stale guard\n"
    "  events.js      - EV-31c UNKNOWN_TEST_TYPE message fix\n"
    "  validator.js   - BUG-011 fix: UNKNOWN/low-confidence cassette rejected\n"
    "  scanner-state.js - 750ms/10-frame stability, right-label ink check\n"
    "  index.html     - aria-live status region, Help guide 10 steps\n\n"
    ".gitignore excludes node_modules, .env, runtime diagnostics."
])

if rc == 0:
    rc_push = run(["git", "push", "origin", "main"])
    if rc_push == 0:
        print("PUSHED OK")
    else:
        print("PUSH FAILED — credentials may be needed")
else:
    print("COMMIT FAILED or NOTHING TO COMMIT")

run(["git", "log", "--oneline", "-3"])
