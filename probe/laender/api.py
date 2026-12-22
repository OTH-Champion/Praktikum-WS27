"""Schnittstellen einzelner Portale ansehen (nur Hilfslauf)"""
import html, os, re, sys
from scraper.common import Http
from scraper.run import Browser
if os.environ.get("TEIL") != "0": sys.exit()
u = "https://jobs.ubs.com/TGnewUI/Search/home/HomeWithPreLoad?partnerid=25008&siteid=5176&PageType=JobDetails&jobid=355436"
t = Http().get(u, headers={"Accept": "text/html"}).text
i = t.find("preLoadJSON"); print("HTTP", len(t), t[max(0, i-300):i+1500])
m = re.search(r'id="preLoadJSON"[^>]*value="([^"]*)"', t) or re.search(r'value="([^"]*)"[^>]*id="preLoadJSON"', t)
if m: v = html.unescape(m.group(1)); print("WERT", len(v), repr(v[:300]), v.count("AnswerValue")); j = v.find("City"); print(v[j-500:j+800])
p = Browser().page(); p.goto(u, wait_until="domcontentloaded"); p.wait_for_timeout(7000)
print("TEXT", p.evaluate("document.body.innerText")[:2500])
