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
    r = h.json("https://careers.audi.com/EREC_OPEN_DESTINATION/sap/opu/odata/sap/zaudi_ui_open_srv/JobSet?sap-client=200&sap-language=de&$select=JobID,Title,Location,ContractType,Company,HierarchyLevel,Posting&$expand=Location,ContractType,Company,HierarchyLevel&$format=json")["d"]["results"]
    p("ANZAHL", len(r)); 
    from collections import Counter
    p(Counter(str((x.get("ContractType") or {}).get("Text")) for x in r), Counter(str((x.get("HierarchyLevel") or {}).get("Text")) for x in r), Counter(str((x.get("Company") or {}).get("Text")) for x in r))
    p(json.dumps(r[0], ensure_ascii=False)[:2500])
    d = h.json(f"https://careers.audi.com/EREC_OPEN_DESTINATION/sap/opu/odata/sap/zaudi_ui_open_srv/JobSet('{r[0]['JobID']}')?sap-client=200&sap-language=de&$format=json")
    p("DETAIL", json.dumps(d, ensure_ascii=False)[:5000])
    pg = seite("https://careers.audi.com/desktop.html#/SEARCH/SIMPLE", r"zaudi_ui_open_srv/Job")
    t = r[0]["Title"][:25]
    try:
        pg.get_by_text(re.compile("Praktikum|Internship")).nth(3).click(timeout=8000); pg.wait_for_timeout(6000)
    except Exception as e: p(str(e)[:200])
    p("URL", pg.url, pg.evaluate("document.body.innerText")[:3000])
    p(pg.evaluate("[...document.querySelectorAll('a[href]')].map(a=>a.innerText.trim().slice(0,50)+' '+a.href).join('\\n')")[:3000])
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
def audi3():
    pg = seite("https://careers.audi.com/desktop.html#/SEARCH/SIMPLE", r"zaudi_ui_open_srv/JobSet.'|download_na")
    p("KLASSEN", pg.evaluate("[...document.querySelectorAll('.title')].slice(0,3).map(e=>{let o='';let x=e;for(let i=0;i<5&&x;i++){o+=x.outerHTML.slice(0,300)+' ^ ';x=x.parentElement}return o}).join('\\n')")[:4000])
    vis = pg.locator(".title:visible")
    p("SICHTBAR", vis.count())
    for i in range(min(vis.count(), 6)):
        t = vis.nth(i).inner_text()
        if "raktikum" in t or "ntern" in t:
            vis.nth(i).click(force=True, timeout=5000); pg.wait_for_timeout(5000); p("KLICK", t, pg.url, pg.evaluate("document.body.innerText")[-2500:]); break
    base = pg.url
    q = br.page(); q.goto(base, wait_until="domcontentloaded"); q.wait_for_timeout(9000); p("NEU GELADEN", q.url, q.evaluate("document.body.innerText")[:1200])
def audi4():
    for f in ("desktop/sap/erecruiting/view/pages/Index.controller.js", "commons/sap/erecruiting/view/AbstractViewController.js", "desktop/sap/erecruiting/Component.js", "desktop/sap/erecruiting/controller/NavigationController.js"):
        try:
            t = h.get("https://careers.audi.com/" + f).text
            p(f, len(t), sorted(set(re.findall(r"['\"#/]{1,3}[A-Z_]{4,}[A-Z_/{}a-z]*", t)))[:60])
        except Exception as e: p(f, repr(e)[:100])
    r = h.json("https://careers.audi.com/EREC_OPEN_DESTINATION/sap/opu/odata/sap/zaudi_ui_open_srv/JobSet?sap-client=200&sap-language=de&$select=JobID,Title,Posting,JobDetailsUrl&$format=json")["d"]["results"][0]
    for u in ("https://careers.audi.com/EREC_OPEN_DESTINATION" + r["JobDetailsUrl"], "https://careers.audi.com" + r["JobDetailsUrl"]):
        try:
            x = h.s.get(u, timeout=30); p(u[:150], x.status_code, x.headers.get("content-type"), len(x.content))
        except Exception as e: p(repr(e)[:100])
    for z in (f"#/SEARCH/JOB/{r['JobID']}", f"#/DETAILS/{r['JobID']}", f"#/JOB/{r['JobID']}", f"#/JOBDETAILS/{r['JobID']}", f"#/SEARCH/RESULTS/{r['JobID']}", f"#/DETAIL/{r['Posting']}"):
        q = br.page(); q.goto("https://careers.audi.com/desktop.html" + z, wait_until="domcontentloaded"); q.wait_for_timeout(8000); t = q.evaluate("document.body.innerText"); p(z, q.url, "TITEL DA" if r["Title"][:30] in t[:3000] and "Jobs found" not in t[:3000] else "-", len(t))
    pg = seite("https://careers.audi.com/desktop.html#/SEARCH/SIMPLE", r"zaudi_ui_open_srv/JobSet.'|download_na")
    n = pg.evaluate("(()=>{const e=[...document.querySelectorAll('*')].filter(x=>x.children.length==0&&/Praktikum/.test(x.textContent)&&x.offsetParent)[0]; if(!e) return 'nichts'; let o='';let x=e;for(let i=0;i<4&&x;i++){o+=x.outerHTML.slice(0,250)+' ^ ';x=x.parentElement} e.click(); e.dispatchEvent(new MouseEvent('mousedown',{bubbles:true})); e.dispatchEvent(new MouseEvent('mouseup',{bubbles:true})); if(window.jQuery){jQuery(e).trigger('tap').trigger('click'); jQuery(e).parent().trigger('tap')} return o})()")
    pg.wait_for_timeout(6000); p("NACH KLICK", n, pg.url)
def fres3():
    for q in ("limit=20&offset=20", "limit=50&offset=0", "limit=100", "limit=20&page=2"):
        r = h.s.get("https://api.careers.fresenius.com/job-search?termIds=%7E%28%7E%27fdfe488f-befc-5ac9-be80-ea59356f3a73%29&includeTermCounts=true&" + q, timeout=30)
        try: d = r.json()["data"]; p(q, r.status_code, d["count"], len(d["jobAds"]), d["jobAds"][0])
        except Exception: p(q, r.status_code, r.text[:300])
def enel():
    pg = seite("https://jobs.enel.com/en_US/careers", r"SearchJobs|api")
    p(pg.evaluate("[...new Set([...document.querySelectorAll('a[href],form')].map(a=>(a.innerText||'').trim().slice(0,30)+' '+(a.href||a.action)))].filter(x=>/jobs.enel/.test(x)).slice(0,60).join('\\n')"))
def zebj():
    pg = seite("https://zeb-career.com/de/jobs", r"api|jobs\?")
    p(pg.evaluate("[...new Set([...document.querySelectorAll('a[href*=\"/jobs/\"]')].map(a=>a.innerText.trim().slice(0,60)+' '+a.href))].join('\\n')")[:6000]); p(pg.evaluate("document.body.innerText")[:800])
def karten():
    from scraper.common import html_to_text
    from scraper.adapters import Avature
    for u in ("https://careers.unicredit.eu/en_GB/jobsearch", "https://careers.unicredit.eu/de_DE/jobsearch", "https://jobs.siemens.com/en_US/externaljobs", "https://jobs.totalenergies.com/en_US/careers",
              "https://recruitment.macquarie.com/en_US/careers", "https://jobs.lenovo.com/en_US/careers", "https://apply.deloitte.ch/CHCareers", "https://deloittecm.avature.net/en_US/careers",
              "https://deloittebe.avature.net/en_US/careers", "https://apply.deloittece.com/en_US/careers", "https://apply.deloitte.co.uk/UKEarlyCareers", "https://careers.fonterra.com/careers"):
        try:
            raw = h.get(f"{u}/SearchJobs/internship/").text
            t = re.split(r"<article[\\s>]", raw)[1:3]
            p("##", u)
            for x in t: p("  KARTE", repr(html_to_text(x[:x.find("</article>")])[:500]))
            r = Avature()._treffer(raw, u)
            if r:
                d = html_to_text(h.get(r[0]["url"]).text); i = d.find(r[0]["title"][:20]); p("  DETAIL", r[0]["url"], repr(d[max(0, i-200):i+900]))
        except Exception as e: p(u, repr(e)[:200])
def fresenius2():
    par = json.dumps({"language": "de-DE", "limit": 100, "offset": 0, "include_term_counts": True, "term_ids": ["fdfe488f-befc-5ac9-be80-ea59356f3a73"]}, separators=(",", ":")).encode().hex()
    pg = seite("https://karriere.fresenius.de/job-suche?encodedParameters=" + par, r"api.careers")
    p(len(pg.evaluate("[...new Set([...document.querySelectorAll('a[href*=job-detail]')].map(a=>a.href))]")))
    r = h.get("https://api.careers.fresenius.com/job-search?termIds=~(~'fdfe488f-befc-5ac9-be80-ea59356f3a73)&limit=100"); p(r.status_code, r.text[:300])
def bmw2():
    for u in ("https://www.bmwgroup.jobs/de/de/jobs/_jcr_content/main/layoutcontainer_copy_565949652/jobfinder30_copy.jobfinder_table.content.html?filterSearch=location_DE&rowIndex=0&blockCount=300",
              "https://www.bmwgroup.jobs/de/de/jobs/_jcr_content/main/layoutcontainer_copy_565949652/jobfinder30_copy.jobfinder_table.content.html?rowIndex=0&blockCount=1000"):
        try:
            r = h.get(u); p("HTTP", r.status_code, len(r.text), len(re.findall(r"job-description", r.text))); p(r.text[:4000])
        except Exception as e: p("HTTP", repr(e)[:200])
    pg = br.page(); pg.goto("https://www.bmwgroup.jobs/en/locations-worldwide.html", wait_until="domcontentloaded", timeout=60000); pg.wait_for_timeout(4000)
    p("LINKS", pg.evaluate("[...new Set([...document.querySelectorAll('a[href]')].map(a=>a.innerText.trim().slice(0,30)+' '+a.href))].filter(x=>/bmwgroup.jobs|career|job/.test(x)).slice(0,80)"))
    for u in ("https://www.bmwgroup.jobs/de/de/jobs/_jcr_content/main/layoutcontainer_copy_565949652/jobfinder30_copy.jobfinder_table.content.html?rowIndex=0&blockCount=1000",):
        pg.goto(u, timeout=60000); t = pg.content(); p("BROWSER", len(t), len(set(re.findall(r"job-description[^\"]+", t)))); p(t[:3000])
for i, f in enumerate((karten,)):
    if i % 6 == T:
        try: f()
        except Exception as e: p("FEHLER", f.__name__, repr(e)[:500])
br.close()
