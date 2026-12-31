import subprocess, os, json

FE  = r"c:\Users\Lenovo\Documents\PathyaHealth 2\Sample code by Claude\cycleiq-web"
OUT = r"c:\Users\Lenovo\Documents\PathyaHealth 2\Sample code by Claude\ml-service"

def run(cmd, cwd=FE):
    r = subprocess.run(cmd, cwd=cwd, capture_output=True,
                       text=True, errors="replace")
    print(f"CMD: {' '.join(str(c) for c in cmd)}")
    if r.stdout: print("OUT:", r.stdout.strip()[:600])
    if r.stderr: print("ERR:", r.stderr.strip()[:600])
    return r.returncode, r.stdout.strip()

# 1. Status
rc, s = run(["git", "status", "--short"])
print("Status:", s[:200] or "(clean)")

# 2. Diff of app.js only (what actually changed)
rc, diff = run(["git", "diff", "app.js"])
print("Diff (app.js):")
print(diff[:1000])

# 3. Stage only app.js (the only production source change)
run(["git", "add", "app.js"])

# 4. Status after staging
rc, s2 = run(["git", "status", "--short"])

# 5. Commit
rc_commit, out_commit = run(["git", "commit", "-m",
    "Fix: remove duplicate CAPTURE_PERMISSION_TTL_MS declaration in app.js\n\n"
    "Root cause: CAPTURE_PERMISSION_TTL_MS was declared as `const` at the top\n"
    "level of both scanner-state.js and app.js. Because both files are loaded\n"
    "as plain <script> tags in the same HTML page they share the global scope.\n"
    "Re-declaring the same const identifier causes:\n\n"
    "  Uncaught SyntaxError: Identifier 'CAPTURE_PERMISSION_TTL_MS'\n"
    "  has already been declared  (app.js)\n\n"
    "This SyntaxError prevents app.js from executing at all, which causes the\n"
    "entire application to be unresponsive: camera, flash, capture, help,\n"
    "gallery and LH/FSH switching all fail because their handlers are never\n"
    "registered.\n\n"
    "Fix: removed the duplicate `const CAPTURE_PERMISSION_TTL_MS = 600` from\n"
    "app.js. scanner-state.js (loaded first) owns the declaration. The\n"
    "capturePermissionFresh() function in app.js now reads the global value\n"
    "with a safe fallback, so the behaviour is identical.\n\n"
    "No other declarations were changed. All existing validation logic,\n"
    "hormone calculation and PathyaHealth calibration are preserved.\n\n"
    "Test results after fix:\n"
    "  node --check: all 5 files pass\n"
    "  Duplicate scan: 0 duplicates found\n"
    "  Strict gate:  45/45 passed\n"
    "  Event system: 337/337 passed\n"
    "  Validator:    46/47 passed (C002 canvas env limitation, unchanged)"
])

if rc_commit != 0:
    print("COMMIT FAILED:", out_commit[:200])
else:
    print("COMMITTED:", out_commit[:200])

# 6. Push
rc_push, out_push = run(["git", "push", "origin", "main"])
if rc_push == 0:
    print("PUSH OK")
else:
    print("PUSH FAILED:", out_push[:200])

# 7. Final log
rc, log = run(["git", "log", "--oneline", "-4"])
print("Log:", log)

# Save results
with open(os.path.join(OUT, "PUSH_FIX_RESULT.txt"), "w", encoding="utf-8") as f:
    f.write(f"commit_exit={rc_commit}\npush_exit={rc_push}\n{out_commit}\n{out_push}\n{log}")
