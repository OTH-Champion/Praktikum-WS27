"""Karriereseiten kompakt ansehen: Linkmuster mit Beispielen, JSON-Antworten mit Beispieldatensatz. Auftrag: Name|URL[|Regex für Links]"""
import json, os, re, sys
from collections import Counter
from pathlib import Path
from urllib.parse import urlparse
from scraper.run import Browser
from scraper.harvest import dismiss_cookies, _walk_json, _settle
from probe.probe import SIGS, redact
T, N = int(os.environ.get("TEIL", 0)), int(os.environ.get("TEILE", 1))
HERE = Path(__file__).parent
z = [l for l in (HERE / "auftrag.txt").read_text(encoding="utf-8").splitlines()[1:] if "|" in l][T::N]
out = []
br = Browser()
for l in z:
    n, u, *rx = l.split("|", 2)
    page = br.page(); js = []
    def on(r, js=js):
        try:
            if r.request.resource_type in ("xhr", "fetch"):
                b = r.text()
                if b.lstrip()[:1] in "{[":
                    f = []; _walk_json(json.loads(b), f)
                    if f: js.append((len(f), r.request.method, r.url, (r.request.post_data or "")[:300], f[0]))
        except Exception: pass
    xhr = []
    page.on("request", lambda r, xhr=xhr: xhr.append(f'{r.method} {r.url[:260]} {(r.post_data or "")[:500]}') if r.resource_type in ('xhr','fetch') else None)
    page.on("response", on)
    out.append(f"\n## {n} | {u}")
    try:
        resp = page.goto(u, wait_until="domcontentloaded", timeout=60000)
        _settle(page); dismiss_cookies(page); _settle(page, 1500)
        out.append(f"  -> {page.url} {resp.status if resp else ''} {page.title()[:70]}")
        html = page.content()
        L = []
        for fr in page.frames:
            try: L += fr.evaluate("[...document.querySelectorAll('a[href],[data-href]')].map(a=>[a.href||a.getAttribute('data-href'),(a.innerText||a.getAttribute('aria-label')||'').trim().replace(/\\s+/g,' ').slice(0,90)])")
            except Exception: pass
        for f in page.frames[1:]: out.append(f"  FRAME {f.url[:160]}")
        blob = html + "\n".join(h for h, _ in L)
        for k, r in SIGS.items():
            s = sorted({m if isinstance(m, str) else "/".join(m) for m in r.findall(blob)})
            if s: out.append(f"  SIG {k}: {s[:6]}")
        if rx and rx[0] == 'XHR':
            out += [f'  X {x}' for x in xhr if not re.search('sprinklr|usercentrics|cookie|analytics|google|sentry|adobe|demdex', x)][:25]
            out.append('  T ' + re.sub(r'\s+', ' ', page.evaluate('document.body.innerText'))[:700])
        if rx:
            hit = [(h, t) for h, t in L if re.search(rx[0], h + " " + t, re.I)]
            for h, t in list(dict.fromkeys(hit))[:25]: out.append(f"  L {t[:70]} -> {h[:170]}")
        c, ex = Counter(), {}
        for h, t in L:
            p = urlparse(h or ""); pat = p.netloc + re.sub(r"[^/]*\d{3,}[^/]*", "#", re.sub(r"/[^/]*-[^/]*-[^/]*", "/~", p.path)) + ("?" + re.sub(r"=[^&]*", "", p.query)[:40] if p.query else "")
            c[pat] += 1; ex.setdefault(pat, (h, t))
        for p, k in c.most_common(6):
            if k >= 3: out.append(f"  P {k}x {p[:90]} | {ex[p][1][:50]} -> {ex[p][0][:150]}")
        for k, m, uu, pd, rec in sorted(js, key=lambda x: -x[0])[:3]:
            out.append(f"  J {k} {m} {uu[:220]} BODY {pd} REC {json.dumps(rec, ensure_ascii=False)[:700]}")
        if not js and c.total() < 40: out.append("  T " + re.sub(r"\s+", " ", page.evaluate("document.body.innerText"))[:400])
    except Exception as e:
        out.append(f"  FEHLER {str(e)[:150]}")
    page.close()
    (HERE / "out" / os.environ.get("LAUF", "0")).mkdir(parents=True, exist_ok=True)
    (HERE / "out" / os.environ.get("LAUF", "0") / f"schau_{T}.txt").write_text(redact("\n".join(out)), encoding="utf-8")
    print("\n".join(out[-3:]), flush=True)
br.close()
