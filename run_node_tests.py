import subprocess, os

FE  = r"c:\Users\Lenovo\Documents\PathyaHealth 2\Sample code by Claude\cycleiq-web"
OUT = r"c:\Users\Lenovo\Documents\PathyaHealth 2\Sample code by Claude\ml-service"

results = {}
for name, script in [
    ("strict_gate",  "tests/unit/test_strict_gate_unit.js"),
    ("events",       "tests/unit/test_event_system_unit.js"),
    ("validator",    "tests/unit/test_validator_unit.js"),
]:
    r = subprocess.run(["node", script], cwd=FE, capture_output=True, timeout=60)
    out = (r.stdout or b"").decode("utf-8", errors="replace") + (r.stderr or b"").decode("utf-8", errors="replace")
    # Extract summary line
    summary = next((l for l in reversed(out.splitlines()) if "passed" in l or "failed" in l), "?")
    results[name] = {"exit": r.returncode, "summary": summary, "out": out}
    print(f"{name}: {summary}")
    with open(os.path.join(OUT, f"NODE_FINAL_{name.upper()}.txt"), "w", encoding="utf-8") as f:
        f.write(out)

print("\nAll Node tests done.")
