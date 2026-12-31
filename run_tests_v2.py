import subprocess, sys, os
ROOT = os.path.dirname(os.path.abspath(__file__))
result = subprocess.run(
    [sys.executable, "-m", "pytest", "tests", "tests/unit",
     "-v", "--tb=short", "--no-header",
     "--junit-xml=PYTHON_FINAL_RUNTIME_RESULTS.xml"],
    cwd=ROOT, capture_output=True, text=True, timeout=600
)
out = result.stdout + result.stderr
with open(os.path.join(ROOT, "PYTHON_FINAL_RUNTIME_RESULTS.txt"), "w", encoding="utf-8") as f:
    f.write(out)
print(f"Exit={result.returncode}")
# Print last 60 lines for quick check
lines = out.splitlines()
for l in lines[-60:]:
    print(l)
