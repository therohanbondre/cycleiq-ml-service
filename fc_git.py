import subprocess, sys, os, json

ROOT_ML  = r"c:\Users\Lenovo\Documents\PathyaHealth 2\Sample code by Claude\ml-service"
ROOT_FE  = r"c:\Users\Lenovo\Documents\PathyaHealth 2\Sample code by Claude\cycleiq-web"
ROOT_BE2 = r"c:\Users\Lenovo\Documents\PathyaHealth 2\Project Test Strip Analyser\Project Test Strip Analyser\apps\ml-service"

def run(cmd, cwd, timeout=30):
    r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=timeout)
    return r.returncode, (r.stdout + r.stderr).strip()

def w(path, content):
    with open(path, "w", encoding="utf-8") as f:
        f.write(content)

# --- Syntax check ---
rc, out = run([sys.executable, "-m", "py_compile",
    "app/main.py","app/models/color_detector.py",
    "app/models/cassette_extractor.py","app/models/strict_gate.py",
    "app/schemas/analysis.py"], ROOT_ML)
w(ROOT_ML+r"\FC_02_syntax_check.txt", f"exit={rc}\n{out or 'SYNTAX_OK'}")

# --- Git ML service ---
parts = {}
for label, cmd in [
    ("status",  ["git","status","--porcelain"]),
    ("log",     ["git","log","--oneline","-5"]),
    ("remote",  ["git","remote","-v"]),
    ("branch",  ["git","branch","--show-current"]),
    ("diff",    ["git","diff","--stat","HEAD"]),
    ("hash",    ["git","rev-parse","HEAD"]),
]:
    rc2, out2 = run(cmd, ROOT_ML)
    parts[label] = out2
w(ROOT_ML+r"\FC_07_git_ml_service.txt", json.dumps(parts, indent=2))

# --- Git Frontend ---
fe_parts = {}
for label, cmd in [
    ("status",  ["git","status","--porcelain"]),
    ("log",     ["git","log","--oneline","-5"]),
    ("remote",  ["git","remote","-v"]),
    ("branch",  ["git","branch","--show-current"]),
    ("diff",    ["git","diff","--stat","HEAD"]),
    ("hash",    ["git","rev-parse","HEAD"]),
]:
    rc3, out3 = run(cmd, ROOT_FE)
    fe_parts[label] = out3
w(ROOT_ML+r"\FC_08_git_frontend.txt", json.dumps(fe_parts, indent=2))

# --- Git apps/ml-service ---
be2_parts = {}
for label, cmd in [
    ("status",  ["git","status","--porcelain"]),
    ("log",     ["git","log","--oneline","-5"]),
    ("remote",  ["git","remote","-v"]),
    ("branch",  ["git","branch","--show-current"]),
    ("hash",    ["git","rev-parse","HEAD"]),
]:
    rc4, out4 = run(cmd, ROOT_BE2)
    be2_parts[label] = out4
w(ROOT_ML+r"\FC_08b_git_be2.txt", json.dumps(be2_parts, indent=2))

# --- Security scan for localhost / secrets in frontend ---
issues = []
for root, dirs, files in os.walk(ROOT_FE):
    dirs[:] = [d for d in dirs if d not in ("node_modules",".git")]
    for f in files:
        if not f.endswith((".js",".html",".json",".css")): continue
        if f.startswith("."): continue
        path = os.path.join(root, f)
        try:
            content = open(path, encoding="utf-8", errors="ignore").read()
            fname = os.path.relpath(path, ROOT_FE)
            if "localhost" in content and not any(x in fname for x in ("test_","package","vercel")):
                issues.append(f"LOCALHOST in {fname}")
            for kw in ("API_KEY","SECRET","PASSWORD","sk-","pk-live"):
                if kw in content:
                    issues.append(f"POSSIBLE_SECRET({kw}) in {fname}")
        except Exception as e:
            issues.append(f"READ_ERROR: {f}: {e}")
w(ROOT_ML+r"\FC_12_security_scan.txt", "\n".join(issues) if issues else "NO_ISSUES_FOUND")

# --- Deployment health check ---
import urllib.request, ssl, time
health = {}
urls = [
    "https://cycleiq-ml-service-1.onrender.com/health",
    "https://cycleiq-ml-service-1.onrender.com/",
]
ctx = ssl.create_default_context()
for url in urls:
    t0 = time.time()
    try:
        req = urllib.request.Request(url, headers={"User-Agent":"CycleIQ-Check/1.0"})
        resp = urllib.request.urlopen(req, timeout=35, context=ctx)
        body = resp.read(4096).decode("utf-8", errors="replace")
        health[url] = {"http": resp.status, "ms": round((time.time()-t0)*1000), "body": body[:600]}
    except Exception as e:
        health[url] = {"http": "ERROR", "ms": round((time.time()-t0)*1000), "error": str(e)}
w(ROOT_ML+r"\FC_15_deployment_health.txt", json.dumps(health, indent=2))

print("git_ml_branch:", parts.get("branch"))
print("git_fe_branch:", fe_parts.get("branch"))
print("git_ml_hash:", parts.get("hash","?")[:12])
print("git_fe_hash:", fe_parts.get("hash","?")[:12])
print("git_ml_status:", parts.get("status","(clean)") or "(clean)")
print("git_fe_status:", fe_parts.get("status","(clean)") or "(clean)")
print("syntax_check:", "OK" if "SYNTAX_OK" in open(ROOT_ML+r"\FC_02_syntax_check.txt").read() else "ERRORS")
print("security:", "CLEAN" if "NO_ISSUES" in open(ROOT_ML+r"\FC_12_security_scan.txt").read() else "ISSUES")
print("deployment:", json.dumps({k: v.get("http") for k, v in health.items()}))
