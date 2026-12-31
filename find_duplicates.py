"""
Find every top-level const/let/var/class/function declaration in the five
frontend JS files and report any identifier declared more than once.
"""
import re, os

FE = r"c:\Users\Lenovo\Documents\PathyaHealth 2\Sample code by Claude\cycleiq-web"
# Script loading order matches index.html
FILES = ["config.js", "validator.js", "events.js", "scanner-state.js", "app.js"]

# Match top-level declarations (not inside functions/blocks — simple heuristic:
# lines that start with const/let/var/class/function at column 0)
DECL_RE = re.compile(
    r'^(const|let|var|class|function)\s+([A-Za-z_$][A-Za-z0-9_$]*)',
    re.MULTILINE
)

all_decls = {}   # name -> [(file, line_no, kind, snippet)]

for fname in FILES:
    path = os.path.join(FE, fname)
    try:
        src = open(path, encoding="utf-8").read()
    except FileNotFoundError:
        print(f"FILE NOT FOUND: {fname}")
        continue
    for m in DECL_RE.finditer(src):
        kind = m.group(1)
        name = m.group(2)
        line_no = src[:m.start()].count('\n') + 1
        snippet = src[m.start():m.start()+60].replace('\n', ' ')
        entry = (fname, line_no, kind, snippet)
        all_decls.setdefault(name, []).append(entry)

print("=" * 70)
print("DUPLICATE TOP-LEVEL DECLARATIONS (declared in 2+ files)")
print("=" * 70)
found_any = False
for name, entries in sorted(all_decls.items()):
    if len(entries) > 1:
        found_any = True
        print(f"\nIDENTIFIER: {name}  ({len(entries)} declarations)")
        for fname, lno, kind, snip in entries:
            print(f"  {fname}:{lno}  [{kind}]  {snip[:60]}")

if not found_any:
    print("No duplicates found.")

print("\n" + "=" * 70)
print("SINGLE DECLARATIONS (for reference)")
print("=" * 70)
for name, entries in sorted(all_decls.items()):
    if len(entries) == 1:
        fname, lno, kind, snip = entries[0]
        # Only print if it might conflict (defined in scanner-state or app)
        if fname in ("scanner-state.js", "app.js"):
            pass  # could add filtering here if needed
