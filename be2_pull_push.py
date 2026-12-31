"""
Pull remote changes then push backend commit.
"""
import subprocess, sys

REPO = r"c:\Users\Lenovo\Documents\PathyaHealth 2\Project Test Strip Analyser\Project Test Strip Analyser\apps\ml-service"

def run(cmd):
    r = subprocess.run(cmd, cwd=REPO, capture_output=True, text=True)
    print(f"CMD: {' '.join(str(x) for x in cmd[:6])}")
    if r.stdout: print("OUT:", r.stdout.strip()[:600])
    if r.stderr: print("ERR:", r.stderr.strip()[:600])
    return r.returncode

# Pull remote first (no fast-forward to see what comes in)
rc_pull = run(["git", "pull", "--rebase", "origin", "main"])
if rc_pull != 0:
    print("PULL/REBASE FAILED")
    # Show what happened
    run(["git", "status"])
    run(["git", "log", "--oneline", "-5"])
else:
    # Push the rebased commit
    rc_push = run(["git", "push", "origin", "main"])
    if rc_push == 0:
        print("PUSH OK")
    else:
        print("PUSH FAILED")

run(["git", "log", "--oneline", "-5"])
run(["git", "status", "--short"])
