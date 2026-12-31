import subprocess, sys, os
ROOT = r"c:\Users\Lenovo\Documents\PathyaHealth 2\Project Test Strip Analyser\Project Test Strip Analyser\apps\ml-service"
OUT  = r"c:\Users\Lenovo\Documents\PathyaHealth 2\Sample code by Claude\ml-service"
result = subprocess.run(
    [sys.executable, "-m", "pytest", "tests", "-v", "--tb=short", "--no-header",
     "--junit-xml=" + os.path.join(OUT, "BE2_PYTEST_FINAL.xml")],
    cwd=ROOT, capture_output=True, text=True, timeout=300
)
out = result.stdout + result.stderr
with open(os.path.join(OUT, "BE2_PYTEST_FINAL.txt"), "w", encoding="utf-8") as f:
    f.write(out)
print(f"exit={result.returncode}")
for line in out.splitlines()[-15:]:
    print(line)
