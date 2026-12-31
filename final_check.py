"""
Final release check script.
Runs all tests, collects git status, checks for syntax/import errors,
and writes evidence files.  Run from ml-service root.
"""
import subprocess, sys, os, json, time

ROOT_ML  = r"c:\Users\Lenovo\Documents\PathyaHealth 2\Sample code by Claude\ml-service"
ROOT_FE  = r"c:\Users\Lenovo\Documents\PathyaHealth 2\Sample code by Claude\cycleiq-web"
ROOT_BE2 = r"c:\Users\Lenovo\Documents\PathyaHealth 2\Project Test Strip Analyser\Project Test Strip Analyser\apps\ml-service"
OUT      = ROOT_ML

def run(cmd, cwd=ROOT_ML, timeout=600):
    r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=timeout)
    return r.returncode, r.stdout + r.stderr

def save(name, content):
    with open(os.path.join(OUT, name), "w", encoding="utf-8") as f:
        f.write(content)
    print(f"  → {name}")

print("=== 1. Python import check ===")
rc, out = run([sys.executable, "-c",
    "from app.main import app; from app.models.color_detector import ColorDetector; "
    "from app.models.cassette_extractor import extract_cassette; "
    "from app.models.strict_gate import StrictGate; "
    "from app.schemas.analysis import AnalysisResponse; print('ALL_IMPORTS_OK')"])
save("FC_01_import_check.txt", out)
print(out.strip())

print("\n=== 2. Python syntax check (py_compile) ===")
rc2, out2 = run([sys.executable, "-m", "py_compile",
    "app/main.py", "app/models/color_detector.py",
    "app/models/cassette_extractor.py", "app/models/strict_gate.py",
    "app/models/cassette_validator.py", "app/schemas/analysis.py"])
save("FC_02_syntax_check.txt", out2 or "SYNTAX_OK")
print("SYNTAX_OK" if rc2 == 0 else out2)

print("\n=== 3. Full pytest run (tests + tests/unit) ===")
rc3, out3 = run([sys.executable, "-m", "pytest", "tests", "tests/unit",
    "-v", "--tb=short", "--no-header",
    "--junit-xml=FC_03_pytest_results.xml"], timeout=600)
save("FC_03_pytest_results.txt", out3)
# extract summary line
for line in reversed(out3.splitlines()):
    if "passed" in line or "failed" in line or "error" in line:
        print(f"  SUMMARY: {line.strip()}")
        break

print("\n=== 4. hormone-type edge-case runtime ===")
rc4, out4 = run([sys.executable, "diag_hormone_type.py"])
save("FC_04_hormone_type_diag.txt", out4)
for line in out4.splitlines():
    if "PASS" in line or "FAIL" in line or "Overall" in line:
        print(f"  {line}")

print("\n=== 5. Reference strip analysis ===")
rc5, out5 = run([sys.executable, "diag_strips.py"])
save("FC_05_strip_analysis.txt", out5)
for line in out5.splitlines()[:25]:
    print(f"  {line}")

print("\n=== 6. Cassette extraction diagnostics ===")
rc6, out6 = run([sys.executable, "diag_extraction.py"])
save("FC_06_extraction_diag.txt", out6)
for line in out6.splitlines()[:30]:
    print(f"  {line}")

print("\n=== 7. Git status — ml-service ===")
rc7, out7 = run(["git", "status", "--porcelain"], cwd=ROOT_ML)
rc7b, out7b = run(["git", "log", "--oneline", "-5"], cwd=ROOT_ML)
rc7c, out7c = run(["git", "remote", "-v"], cwd=ROOT_ML)
rc7d, out7d = run(["git", "branch", "--show-current"], cwd=ROOT_ML)
rc7e, out7e = run(["git", "diff", "--stat", "HEAD"], cwd=ROOT_ML)
git_ml = f"STATUS:\n{out7}\nLOG:\n{out7b}\nREMOTE:\n{out7c}\nBRANCH:\n{out7d}\nDIFF STAT:\n{out7e}"
save("FC_07_git_ml_service.txt", git_ml)
print(f"  Branch: {out7d.strip()}  Remote: {out7c.strip()[:60]}")
print(f"  Modified files:\n{out7.strip()[:300]}")

print("\n=== 8. Git status — cycleiq-web frontend ===")
rc8, out8   = run(["git", "status", "--porcelain"],   cwd=ROOT_FE)
rc8b, out8b = run(["git", "log", "--oneline", "-5"],  cwd=ROOT_FE)
rc8c, out8c = run(["git", "remote", "-v"],            cwd=ROOT_FE)
rc8d, out8d = run(["git", "branch", "--show-current"],cwd=ROOT_FE)
rc8e, out8e = run(["git", "diff", "--stat", "HEAD"],  cwd=ROOT_FE)
git_fe = f"STATUS:\n{out8}\nLOG:\n{out8b}\nREMOTE:\n{out8c}\nBRANCH:\n{out8d}\nDIFF STAT:\n{out8e}"
save("FC_08_git_frontend.txt", git_fe)
print(f"  Branch: {out8d.strip()}  Remote: {out8c.strip()[:60]}")
print(f"  Modified files:\n{out8.strip()[:300]}")

print("\n=== 9. Node.js tests — strict gate ===")
rc9, out9 = run(["node", "tests/unit/test_strict_gate_unit.js"], cwd=ROOT_FE, timeout=60)
save("FC_09_node_sg.txt", out9)
for line in out9.splitlines()[-5:]:
    print(f"  {line}")

print("\n=== 10. Node.js tests — event system ===")
rc10, out10 = run(["node", "tests/unit/test_event_system_unit.js"], cwd=ROOT_FE, timeout=60)
save("FC_10_node_events.txt", out10)
for line in out10.splitlines()[-5:]:
    print(f"  {line}")

print("\n=== 11. Node.js tests — validator ===")
rc11, out11 = run(["node", "tests/unit/test_validator_unit.js"], cwd=ROOT_FE, timeout=60)
save("FC_11_node_validator.txt", out11)
for line in out11.splitlines()[-5:]:
    print(f"  {line}")

print("\n=== 12. Check for hardcoded localhost / secrets in frontend ===")
js_files = []
for root, dirs, files in os.walk(ROOT_FE):
    dirs[:] = [d for d in dirs if d not in ("node_modules", ".git")]
    for f in files:
        if f.endswith((".js", ".html", ".css", ".json")) and not f.startswith("."):
            js_files.append(os.path.join(root, f))

issues = []
for fpath in js_files:
    try:
        content = open(fpath, encoding="utf-8", errors="ignore").read()
        fname = os.path.relpath(fpath, ROOT_FE)
        if "localhost" in content and "localhost" not in fname:
            # skip config/test files that may legitimately mention localhost
            if not any(x in fname for x in ("test_", "node_modules", ".json")):
                issues.append(f"LOCALHOST in {fname}")
        for secret_kw in ("API_KEY", "SECRET", "PASSWORD", "TOKEN", "sk-", "pk-"):
            if secret_kw in content and "example" not in content.lower()[:200]:
                issues.append(f"POSSIBLE SECRET ({secret_kw}) in {fname}")
    except Exception:
        pass

save("FC_12_security_scan.txt", "\n".join(issues) if issues else "NO_ISSUES_FOUND")
print(f"  Security scan: {len(issues)} issues found")
for i in issues[:10]:
    print(f"    {i}")

print("\n=== 13. Check for hardcoded localhost in backend ===")
py_files = []
for root, dirs, files in os.walk(ROOT_ML):
    dirs[:] = [d for d in dirs if d not in (".git", "__pycache__", ".pytest_cache", "venv", ".venv")]
    for f in files:
        if f.endswith(".py"):
            py_files.append(os.path.join(root, f))
py_issues = []
for fpath in py_files:
    try:
        content = open(fpath, encoding="utf-8", errors="ignore").read()
        fname = os.path.relpath(fpath, ROOT_ML)
        for kw in ("localhost:8000", "localhost:3000", "API_KEY =", "SECRET ="):
            if kw in content and "test" not in fname.lower():
                py_issues.append(f"{kw} in {fname}")
    except Exception:
        pass
save("FC_13_py_security_scan.txt", "\n".join(py_issues) if py_issues else "NO_ISSUES_FOUND")
print(f"  Python security scan: {len(py_issues)} issues")

print("\n=== 14. Check production API URL in frontend ===")
config_path = os.path.join(ROOT_FE, "config.js")
if os.path.exists(config_path):
    cfg = open(config_path, encoding="utf-8").read()
    save("FC_14_config_js.txt", cfg)
    print(f"  config.js ({len(cfg)} chars):")
    for line in cfg.splitlines():
        print(f"    {line}")
else:
    save("FC_14_config_js.txt", "FILE_NOT_FOUND")
    print("  config.js not found")

print("\n=== 15. Deployment health check (live API) ===")
import urllib.request, ssl
urls = [
    "https://cycleiq-ml-service-1.onrender.com/health",
    "https://cycleiq-ml-service-1.onrender.com/",
]
health_results = {}
ctx = ssl.create_default_context()
for url in urls:
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "CycleIQ-FinalCheck/1.0"})
        resp = urllib.request.urlopen(req, timeout=30, context=ctx)
        body = resp.read(4096).decode("utf-8", errors="replace")
        health_results[url] = {"status": resp.status, "body": body[:500]}
        print(f"  {url} → HTTP {resp.status}")
        print(f"    {body[:200]}")
    except Exception as e:
        health_results[url] = {"status": "ERROR", "body": str(e)}
        print(f"  {url} → ERROR: {e}")

save("FC_15_deployment_health.txt", json.dumps(health_results, indent=2))

print("\n=== DONE ===")
