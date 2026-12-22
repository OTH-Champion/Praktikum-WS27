"""Einzelne Karriereseiten bedienen und die Datenabrufe dahinter protokollieren."""
import os, re, sys, json
from pathlib import Path
from scraper.run import Browser
from scraper.common import Http
from scraper.harvest import dismiss_cookies, _settle
from probe.probe import redact
T = int(os.environ.get("TEIL", 0)); L = os.environ.get("LAUF", "0")
OUT = Path(__file__).parent / "out" / L / f"klick_{T}.txt"
OUT.parent.mkdir(parents=True, exist_ok=True)
out = []
def p(*a):
    out.append(" ".join(str(x) for x in a)); OUT.write_text(redact("\n".join(out)), encoding="utf-8"); print(out[-1][:300], flush=True)
br, h = Browser(), Http()
def seite(u, muster):
    pg = br.page()
    pg.on("response", lambda r: p("  XHR", r.request.method, r.url[:500], "BODY", (r.request.post_data or "")[:800], "->", r.status, (r.text()[:1500] if r.request.resource_type in ("xhr", "fetch") else "")) if re.search(muster, r.url) else None)
    pg.goto(u, wait_until="domcontentloaded", timeout=60000); _settle(pg); dismiss_cookies(pg); _settle(pg, 1500)
    return pg
def audi():
    pg = seite("https://careers.audi.com/desktop.html#/SEARCH/SIMPLE", r"zaudi_ui_open_srv/(?!Location|Hier|Lang|Contract|Func|Company|Salut)")
    p("INPUTS", pg.evaluate("[...document.querySelectorAll('input,button,[role=button]')].map(e=>e.tagName+'#'+e.id+' '+(e.placeholder||e.innerText||'').slice(0,40)).slice(0,60)"))
    pg.locator("input").first.fill("Praktikum"); pg.keyboard.press("Enter"); pg.wait_for_timeout(8000)
    p("URL", pg.url, pg.evaluate("document.body.innerText")[:1500])
    r = h.get("https://careers.audi.com/EREC_OPEN_DESTINATION/sap/opu/odata/sap/zaudi_ui_open_srv/$metadata?sap-client=200")
    p("META", re.findall(r'EntitySet Name="([^"]+)"', r.text), r.text[:200])
    i = r.text.find('EntityType Name="Job'); p(r.text[i:i+5000])
def bmw():
    u = "https://www.bmwgroup.jobs/de/de/jobs/_jcr_content/main/layoutcontainer_copy_565949652/jobfinder30_copy.jobfinder_table.content.html?filterSearch=location_DE&rowIndex=0&blockCount=200"
    try:
        r = h.get(u); p("HTTP", r.status_code, len(r.text), len(re.findall(r"job-description", r.text))); p(r.text[:6000])
    except Exception as e: p("HTTP", e)
    pg = seite("https://www.bmwgroup.jobs/en/locations-worldwide.html", r"jobfinder_table")
    p("LINKS", pg.evaluate("[...new Set([...document.querySelectorAll('a[href]')].map(a=>a.innerText.trim().slice(0,30)+' '+a.href))].filter(x=>/bmwgroup.jobs|career|job/.test(x)).slice(0,80)"))
    for c in ("https://www.bmwgroup.jobs/en.html", "https://www.bmwgroup.jobs/at/de.html", "https://www.bmwgroup.jobs/uk/en/jobs.html", "https://www.bmwgroup.jobs/gb/en/jobs.html"):
        q = seite(c, r"jobfinder_table"); p("SEITE", c, q.url, q.title())
def fresenius():
    pg = seite("https://karriere.fresenius.de/job-suche", r"_rsc|api")
    for t in ("Karrierelevel", "Praktikum", "Praktikanten", "Studierende"):
        try:
            pg.get_by_text(re.compile(t)).first.click(timeout=4000); pg.wait_for_timeout(3000); p("KLICK", t, pg.url)
        except Exception as e: p("KLICK", t, str(e)[:100])
    p(pg.evaluate("document.body.innerText")[600:2500])
def kpmguk():
    pg = seite("https://www.kpmgcareers.co.uk/search/", r"kpmgcareers.co.uk/.*(api|search|umbraco)|kpmg.*job")
    p(pg.evaluate("[...document.querySelectorAll('form,input,select,button')].map(e=>e.outerHTML.slice(0,200)).join('\\n')")[:4000])
    for b in ("Search", "Apply filters"):
        try: pg.get_by_role("button", name=re.compile(b)).last.click(timeout=4000); pg.wait_for_timeout(5000)
        except Exception as e: p(str(e)[:100])
    p(pg.url, pg.evaluate("[...document.querySelectorAll('a[href]')].map(a=>a.innerText.trim().slice(0,50)+' '+a.href).join('\\n')")[-5000:])
def telekom():
    for stufe in ("studentisches Praktikum", "Student Internship", "Internship", "internship"):
        for loc in ("de", "en"):
            try:
                d = h.json(f"https://careers.telekom.com/api/jobs-proxy/search?page=1&experience_level={stufe}", method="POST", json={"user_query": "", "locale": loc})
                p(stufe, loc, d.get("pagination_info"), [(j.get("title"), j.get("city"), j.get("country")) for j in d.get("data", [])[:4]])
            except Exception as e: p(stufe, loc, str(e)[:100])
    d = h.json("https://careers.telekom.com/api/jobs-proxy/search?page=1", method="POST", json={"user_query": "intern", "locale": "en"})
    p({k: str(v)[:3000] for k, v in d.items() if k != "data"}); p(json.dumps(d["data"][0], ensure_ascii=False)[:1500])
def puma():
    d = h.json("https://about.puma.com/dd_job_search", method="POST", json={"q": "intern", "area": "all", "location": [], "from": 0})
    p(json.dumps(d, ensure_ascii=False)[:5000])
for i, f in enumerate((audi, bmw, fresenius, kpmguk, telekom, puma)):
    if i % 6 == T:
        try: f()
        except Exception as e: p("FEHLER", f.__name__, repr(e)[:500])
br.close()
