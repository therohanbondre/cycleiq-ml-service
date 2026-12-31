"""
Commit and push changes to apps/ml-service (backend production repo).
Run only after 183/183 tests pass.
"""
import subprocess, sys, os

REPO = r"c:\Users\Lenovo\Documents\PathyaHealth 2\Project Test Strip Analyser\Project Test Strip Analyser\apps\ml-service"

def run(cmd, cwd=REPO):
    r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)
    print(f"CMD: {' '.join(cmd)}")
    if r.stdout: print("OUT:", r.stdout.strip())
    if r.stderr: print("ERR:", r.stderr.strip())
    return r.returncode

# Safety: confirm on correct branch
run(["git", "branch", "--show-current"])
run(["git", "status", "--short"])

# Stage only source code, tests, and essential reports
# Explicitly exclude __pycache__, *.xml result files (keep specific ones), and temp files
run(["git", "add",
     "app/main.py",
     "tests/unit/test_color_detector.py",
     ".gitignore",
     "REMAINING_BUGS.md",
     "PYTHON_FINAL_RESULTS.txt",
     "PYTHON_FINAL_RESULTS.xml",
     "PYTHON_TEST_RESULTS_AFTER_FIX.txt",
     "PYTHON_TEST_RESULTS_AFTER_FIX.xml",
     "PATHYAHEALTH_ACTUAL_READINGS.csv",
     "LH_ACCURACY_REPORT.md",
     "STRICT_REJECTION_TEST_RESULTS.csv",
     "CAPTURE_ICON_TEST_RESULTS.csv",
     "CAMERA_WORKFLOW_TEST_RESULTS.csv",
     "BACKEND_STARTUP_TEST_RESULTS.csv",
     "FINAL_RUNTIME_TEST_REPORT.md",
])

# Show what will be committed
run(["git", "status", "--short"])

# Commit
rc = run(["git", "commit", "-m",
    "Fix test_J01: add noise+correct control-line to cassette fixture; add .gitignore\n\n"
    "Root cause: uniform cassette image (all pixels = 220) gives every pixel\n"
    "identical Lab L value. np.percentile(white,pct) == cassette whiteness for\n"
    "any pct > 15%, so strict `white > t` selects zero pixels -> no candidates\n"
    "-> fallback. Fix: add +-6 DN noise to cassette body + 1-row pinkish-red\n"
    "control line at 40% from top (within C-zone 33-47%). Same root cause and\n"
    "fix as confirmed in ml-service working copy diagnostics (see CASSETTE_\n"
    "EXTRACTION_RUNTIME_DIAG.txt).\n\n"
    "Test results after fix: 183 passed, 0 failed (was 182/1).\n"
    "Previous: test_J01 'fallback' because no cassette-shaped white region found.\n\n"
    "Also add .gitignore: excludes __pycache__, .env, *.pyc, venv, temp files."
])

if rc == 0:
    # Push
    rc_push = run(["git", "push", "origin", "main"])
    if rc_push == 0:
        print("PUSHED OK")
    else:
        print("PUSH FAILED — credentials may be needed")
else:
    print("COMMIT FAILED or NOTHING TO COMMIT")

run(["git", "log", "--oneline", "-3"])
