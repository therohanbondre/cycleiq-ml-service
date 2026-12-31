import subprocess, os

FE  = r"c:\Users\Lenovo\Documents\PathyaHealth 2\Sample code by Claude\cycleiq-web"
OUT = r"c:\Users\Lenovo\Documents\PathyaHealth 2\Sample code by Claude\ml-service"

# node --check on scanner-state.js first
r = subprocess.run(["node", "--check", "scanner-state.js"], cwd=FE, capture_output=True)
print("syntax:", "OK" if r.returncode == 0 else r.stderr.decode("utf-8", errors="replace")[:200])

# Run strict gate tests
r2 = subprocess.run(["node", "tests/unit/test_strict_gate_unit.js"], cwd=FE, capture_output=True, timeout=60)
out = (r2.stdout or b"").decode("utf-8", errors="replace")
summary = next((l for l in reversed(out.splitlines()) if "passed" in l or "failed" in l), "?")
print("strict gate:", summary)

# Save output
with open(os.path.join(OUT, "VERIFY_SG.txt"), "w", encoding="utf-8") as f:
    f.write(out)

# Run duplicate check too
import re
FILES = ["config.js", "validator.js", "events.js", "scanner-state.js", "app.js"]
DECL_RE = re.compile(r'^(const|let|var|class|function)\s+([A-Za-z_$][A-Za-z0-9_$]*)', re.MULTILINE)
all_decls = {}
for fname in FILES:
    path = os.path.join(FE, fname)
    try:
        src = open(path, encoding="utf-8").read()
    except FileNotFoundError:
        continue
    for m in DECL_RE.finditer(src):
        all_decls.setdefault(m.group(2), []).append((fname, m.group(1)))

dupes = {k: v for k, v in all_decls.items() if len(v) > 1}
print("duplicates:", "NONE" if not dupes else str(dupes))
