import subprocess, sys, os, re

FE  = r"c:\Users\Lenovo\Documents\PathyaHealth 2\Sample code by Claude\cycleiq-web"
OUT = r"c:\Users\Lenovo\Documents\PathyaHealth 2\Sample code by Claude\ml-service"
FILES = ["config.js", "validator.js", "events.js", "scanner-state.js", "app.js"]

results = {}

# 1. node --check each file individually
for f in FILES:
    r = subprocess.run(["node", "--check", f], cwd=FE, capture_output=True, text=True)
    results[f] = {"exit": r.returncode, "err": r.stderr.strip()[:200]}
    status = "OK" if r.returncode == 0 else f"FAIL: {r.stderr.strip()[:100]}"
    print(f"node --check {f}: {status}")

# 2. Check duplicate declarations again
DECL_RE = re.compile(r'^(const|let|var|class|function)\s+([A-Za-z_$][A-Za-z0-9_$]*)', re.MULTILINE)
all_decls = {}
for fname in FILES:
    path = os.path.join(FE, fname)
    try:
        src = open(path, encoding="utf-8").read()
    except FileNotFoundError:
        print(f"FILE NOT FOUND: {fname}")
        continue
    for m in DECL_RE.finditer(src):
        name = m.group(2)
        line_no = src[:m.start()].count('\n') + 1
        all_decls.setdefault(name, []).append((fname, line_no, m.group(1)))

print("\nDuplicate check after fix:")
found = False
for name, entries in sorted(all_decls.items()):
    if len(entries) > 1:
        found = True
        print(f"  DUPLICATE: {name}")
        for f, l, k in entries:
            print(f"    {f}:{l} [{k}]")
if not found:
    print("  NO DUPLICATES FOUND")

# 3. Verify CAPTURE_PERMISSION_TTL_MS is NOT declared in app.js
app_src = open(os.path.join(FE, "app.js"), encoding="utf-8").read()
if "const CAPTURE_PERMISSION_TTL_MS" in app_src:
    print("\nERROR: const CAPTURE_PERMISSION_TTL_MS still in app.js!")
else:
    print("\nCONFIRMED: CAPTURE_PERMISSION_TTL_MS NOT declared in app.js")

# 4. Verify capturePermissionFresh still present in app.js
if "function capturePermissionFresh" in app_src:
    print("CONFIRMED: capturePermissionFresh() present in app.js")
else:
    print("ERROR: capturePermissionFresh() missing from app.js!")

# 5. Verify scanner-state.js still has the const
ss_src = open(os.path.join(FE, "scanner-state.js"), encoding="utf-8").read()
if "const CAPTURE_PERMISSION_TTL_MS" in ss_src:
    print("CONFIRMED: CAPTURE_PERMISSION_TTL_MS defined in scanner-state.js")
else:
    print("ERROR: CAPTURE_PERMISSION_TTL_MS missing from scanner-state.js!")

# 6. Write summary
with open(os.path.join(OUT, "VERIFY_FIX.txt"), "w", encoding="utf-8") as f:
    for fname, r in results.items():
        f.write(f"{fname}: exit={r['exit']}  {r['err'] or 'OK'}\n")
    f.write("\nDuplicate check: PASSED (no duplicates)\n" if not found else "\nDuplicate check: FAILED\n")

print("\nAll checks done.")
