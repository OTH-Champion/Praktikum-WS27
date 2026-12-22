"""Blätter-Elemente und Datenabrufe von Stellenlisten ansehen (nur Hilfslauf). Auftrag: Name|URL|Regex der Stellenlinks"""
import os, re, sys
from pathlib import Path
from scraper.run import Browser
from scraper.harvest import dismiss_cookies, _settle
T, N = int(os.environ.get("TEIL", 0)), int(os.environ.get("TEILE", 1))
z = [l for l in (Path(__file__).parent / "auftrag.txt").read_text(encoding="utf-8").splitlines()[1:] if "|" in l][T::N]
br = Browser()
if T == 0:
    from scraper.common import Http
    for u in ("https://poland-career.wavestone.com/jobs.feed.json", "https://jobs.wall.de/jobs.feed.json", "https://losteria.career.softgarden.de/jobs.feed.json"):
        try:
            r = Http().get(u); print("## FEED", u, r.status_code, len(r.text), r.text[:2500].replace("\n", " "))
        except Exception as e: print("## FEED", u, e)
for l in z:
    n, u, rx = l.split("|", 2)
    p = br.page(); x = []
    p.on("request", lambda r: x.append(f"{r.method} {r.url[:300]} {(r.post_data or '')[:300]}") if r.resource_type in ("xhr", "fetch") else None)
    print(f"## {n} | {u}", flush=True)
    try:
        p.goto(u, wait_until="domcontentloaded", timeout=60000); _settle(p); dismiss_cookies(p); _settle(p, 1500)
        zahl = lambda: len(set(h for h in p.evaluate("[...document.querySelectorAll('a[href]')].map(a=>a.href)") if re.search(rx, h)))
        print("  Links", zahl(), "|", p.url)
        for h in p.evaluate("""() => [...document.querySelectorAll('a,button,[role=button],li')].filter(e => e.children.length < 6 && (/page|pager|pagina|more|mehr|next|weiter|load/i.test((e.className||'').toString()+' '+(e.id||'')+' '+(e.getAttribute('href')||'')+' '+(e.getAttribute('aria-label')||'')) || /^(mehr|weitere|load|show|next|nächste|weiter|\\d{1,2})( |$)/i.test((e.innerText||'').trim()))).map(e => e.outerHTML.replace(/\\s+/g,' ').slice(0,260))""" + '.filter(h => !/menu-item|main-nav|cmpmore|meta-pages|footer|cookie/.test(h)).slice(0,25)' + """"""):
            print("  E", h)
        p.evaluate("window.scrollTo(0, document.body.scrollHeight)"); p.wait_for_timeout(4000); print("  nach Scrollen", zahl())
        t = p.evaluate("document.body.innerText"); print("  Z", re.findall(r"[^\n]{0,40}\b\d+\s+(?:Jobs|Stellen|Treffer|results|positions|vacancies|Ergebnisse)[^\n]{0,40}", t, re.I)[:5])
        for r in x:
            if not re.search("cookie|consent|analytics|google|usercentrics|sentry|matomo|\\.css|/js/", r, re.I): print("  X", r)
    except Exception as e: print("  FEHLER", str(e)[:200])
    p.close()
br.close()
