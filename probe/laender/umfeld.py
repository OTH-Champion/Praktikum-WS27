"""Zeigt das HTML hinter dem letzten Stellenlink (nur Hilfslauf). Auftrag: Name|URL|Regex"""
import os, re, sys
from pathlib import Path
from scraper.run import Browser
from scraper.harvest import dismiss_cookies, _settle
if os.environ.get("TEIL") != "0": sys.exit()
br = Browser()
for l in [l for l in (Path(__file__).parent / "auftrag.txt").read_text(encoding="utf-8").splitlines()[1:] if "|" in l]:
    n, u, rx = l.split("|", 2); p = br.page()
    p.goto(u, wait_until="domcontentloaded", timeout=60000); _settle(p); dismiss_cookies(p); _settle(p, 1500)
    h = p.content(); m = [x.end() for x in re.finditer(rx, h)]
    print("##", n, len(m)); print(re.sub(r"\s+", " ", h[m[-1]:m[-1] + 5000]) if m else ""); print("SKRIPTE", re.findall(r'[^"\'\s]{0,80}(?:jobsearch|job-search|jobs?\.json|/api/)[^"\'\s]{0,120}', h)[:20])
br.close()
