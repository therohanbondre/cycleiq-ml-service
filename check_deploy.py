import urllib.request, ssl, json, time

urls = [
    "https://cycleiq-web-theta.vercel.app/",
    "https://cycleiq-web-theta.vercel.app/app.js",
    "https://cycleiq-web-theta.vercel.app/scanner-state.js",
    "https://cycleiq-ml-service-1.onrender.com/",
]
ctx = ssl.create_default_context()
results = {}
for url in urls:
    t0 = time.time()
    try:
        resp = urllib.request.urlopen(
            urllib.request.Request(url, headers={"User-Agent": "CycleIQ-Check/3"}),
            timeout=35, context=ctx)
        body = resp.read(8192).decode("utf-8", errors="replace")
        ms = round((time.time()-t0)*1000)
        results[url] = {"http": resp.status, "ms": ms, "body_len": len(body), "snippet": body[:300]}
        print(f"[{resp.status}] {url}  ({ms}ms, {len(body)} bytes)")
        if "app.js" in url or "scanner-state.js" in url:
            # Check for the duplicate const
            if "const CAPTURE_PERMISSION_TTL_MS" in body:
                occurrences = body.count("const CAPTURE_PERMISSION_TTL_MS")
                print(f"  WARN: 'const CAPTURE_PERMISSION_TTL_MS' appears {occurrences}x")
                # Show context
                idx = body.find("const CAPTURE_PERMISSION_TTL_MS")
                print(f"  Context: ...{body[max(0,idx-30):idx+60]}...")
            else:
                if "scanner-state.js" in url:
                    print(f"  OK: scanner-state.js contains the declaration (expected)")
                else:
                    print(f"  OK: app.js does NOT redeclare CAPTURE_PERMISSION_TTL_MS")
    except Exception as e:
        ms = round((time.time()-t0)*1000)
        results[url] = {"http": "ERR", "ms": ms, "error": str(e)[:200]}
        print(f"[ERR] {url}  ({ms}ms): {e}")

with open(r"c:\Users\Lenovo\Documents\PathyaHealth 2\Sample code by Claude\ml-service\DEPLOY_CHECK.txt",
          "w", encoding="utf-8") as f:
    f.write(json.dumps(results, indent=2))
