"""Länderprüfung: Welche Länder- und Sprachportale hat eine Firma, und welche davon liest der Scraper nicht?

Je Firma: Grundabruf wie im echten Lauf, danach je Bewerbersystem alle erkennbaren weiteren Portale
(Workday-Sites, SuccessFactors-Sprachen, Phenom-/Radancy-Länderpfade, Oracle-Sites, Personio-Sprachen) und
die Karriereseite im Browser (Links zu weiteren Stellenbörsen). Ergebnis: out/<teil>.json
"""
import json
import os
import re
import sys
import time
import traceback
from collections import Counter
from pathlib import Path
from urllib.parse import urljoin, urlparse

from scraper import adapters as A
from scraper.common import Http, clean, load_companies, load_settings, load_yaml, title_is_internship
from scraper.geo import Geo
from scraper.run import Browser, collect_http
from probe.probe import SIGS, BLOCK, HOP, redact

TEIL, TEILE = int(os.environ.get("TEIL", 0)), int(os.environ.get("TEILE", 1))
OUT = Path(__file__).parent / "out" / os.environ.get("LAUF", "0") / f"{TEIL}.json"
S = load_settings()
GEO = Geo(load_yaml("laender.yaml"))
KURZ = {**S, "suchbegriffe": ["intern", "praktikum"]}
LOKAL = re.compile(r"/([a-z]{2}(?:[-_][a-zA-Z]{2})?)(?=/|$)")


def laender(raw):
    c = Counter()
    for r in raw:
        try:
            orte, st = GEO.resolve(r.get("locations") or [], r.get("country_hints"))
        except Exception:  # noqa: BLE001
            orte, st = [], "fehler"
        for l in {o["land"] for o in orte} or {st}:
            c[l] += 1
    return dict(c.most_common())


def praktika(raw):
    return [r for r in raw if r.get("title") and (title_is_internship(r["title"], S) or r.get("intern"))]


def kennung(url):
    """Stellen-Nummer aus der Adresse: gleiche Stelle in anderer Sprache = gleiche Nummer."""
    n = re.findall(r"\d{4,}", urlparse(url).path)
    return n[-1] if n else url


def vergleich(basis_ids, raw):
    p = praktika(raw)
    neu = [r for r in p if kennung(r["url"]) not in basis_ids]
    return {"stellen": len(raw), "praktika": len(p), "neu": len(neu),
            "neu_laender": laender(neu), "bsp": [f"{r['title'][:60]} | {'; '.join(r.get('locations') or [])[:40]}" for r in neu[:4]]}


def versuch(fn, *a):
    try:
        return fn(*a)
    except Exception as e:  # noqa: BLE001
        return {"fehler": f"{e.__class__.__name__}: {str(e)[:120]}"}


def workday(http, comp, ids, sigs):
    ad = A.Workday()
    base, tenant, site, prefix = ad._parts(comp)
    m = re.search(r"\.?(wd\d+)\.", base)
    api = f"https://{m.group(1)}.myworkdaysite.com" if m else base
    sites, quelle = set(), []
    for u in (f"{base}/robots.txt", f"{api}/{tenant}/robots.txt", f"{api}/recruiting/{tenant}/robots.txt"):
        try:
            t = http.get(u, tries=1).text
            f = set(re.findall(r"(?:myworkdayjobs\.com|/recruiting/%s)/(?:[a-z]{2}-[A-Z]{2}/)?([A-Za-z0-9_-]+)/" % re.escape(tenant), t))
            if f:
                sites |= f
                quelle.append("robots")
                break
        except Exception as e:  # noqa: BLE001
            quelle.append(str(e)[:40])
    for s in sigs.get("workday", []):
        p = s.split("/")
        if p[0] == tenant or tenant in s:
            sites.add(p[-1])
    if "robots" not in quelle:
        cap = tenant.capitalize()
        sites |= {"External", "Careers", "careers", "External_Careers", "ExternalCareers", "External_Career_Site", "Students", "Student",
                  "Campus", "Early_Careers", "EarlyCareers", "University", "Internships", "Interns", "Graduates", "Global", "Germany", "Europe",
                  tenant, cap, tenant.upper(), f"{cap}Careers", f"{cap}_Careers", f"{tenant}careers"}
    res = {"quelle": quelle, "aktiv": site, "sites": {}}

    def abfrage(s, term, off=0):
        time.sleep(0.6)
        return http.json(f"{api}/wday/cxs/{tenant}/{s}/jobs", method="POST", tries=1,
                         json={"appliedFacets": {}, "limit": 20, "offset": off, "searchText": term})
    try:
        d = abfrage(site, "")
        res["gesamt"] = d.get("total")
        fs = []

        def fac(x, par=""):
            for f in x or []:
                k = f.get("facetParameter") or par
                if f.get("values"):
                    fac(f["values"], k)
                elif "ountry" in k and f.get("descriptor"):
                    fs.append(f"{f['descriptor']}={f.get('count')}")
        fac(d.get("facets"))
        res["laender_facette"] = fs[:80]
    except Exception as e:  # noqa: BLE001
        res["fehler"] = str(e)[:100]
    for s in sorted(sites - {site, "wday", "recruiting", "robots"})[:40]:
        try:
            raw = []
            tot = {}
            for term in ("intern", "praktikum"):
                for off in range(0, 100, 20):
                    d = abfrage(s, term, off)
                    if off == 0:
                        tot[term] = d.get("total")
                    posts = d.get("jobPostings") or []
                    raw += [{"url": f"{base}/{s}{p['externalPath']}", "title": p.get("title") or "", "ref": p["externalPath"].rsplit("_", 1)[-1],
                             "locations": [p.get("locationsText") or ""]} for p in posts if p.get("externalPath")]
                    if len(posts) < 20:
                        break
            p = praktika(A._uniq(raw))
            neu = [r for r in p if r["ref"].split("-")[0] not in ids]
            res["sites"][s] = {"treffer": tot, "praktika": len(p), "neu": len(neu), "neu_laender": laender(neu),
                               "bsp": [f"{r['title'][:60]} | {r['locations'][0][:40]}" for r in neu[:4]]}
        except Exception as e:  # noqa: BLE001
            if not re.search(r"404|422|400|403|406|500", str(e)):
                res["sites"][s] = {"fehler": str(e)[:80]}
    return res


def successfactors(http, comp, ids, sigs):
    ad = A.SuccessFactors()
    u = urlparse(comp["url"])
    raw = http.get(f"{u.scheme}://{u.netloc}{u.path.rstrip('/')}/", headers={"Accept": "text/html"}).text
    raw += http.get(f"{u.scheme}://{u.netloc}{u.path.rstrip('/')}/search/?q=", headers={"Accept": "text/html"}).text
    loc = sorted(set(re.findall(r"\b([a-z]{2}_[A-Z]{2})\b", raw)))
    aktiv = comp.get("locales") or [comp.get("locale", "en_US")]
    res = {"aktiv": aktiv, "sprachen": loc, "weitere": {}, "links": sorted(set(
        h for h in re.findall(r'href="(https?://[^"]+)"', raw) if re.search(r"job|career|karriere|recruit", h) and u.netloc not in h))[:25]}
    for l in [x for x in loc if x not in aktiv][:30]:
        r = versuch(ad.list, http, {**comp, "locales": [l], "max_rows": 150}, KURZ)
        res["weitere"][l] = r if isinstance(r, dict) else vergleich(ids, r)
    return res


def pfade(http, comp):
    """Andere Länder-/Sprachpfade der gleichen Karriereseite aus hreflang und Links."""
    u = urlparse(comp["url"])
    raw = http.get(comp["url"], headers={"Accept": "text/html"}).text
    hs = {urljoin(comp["url"], h.replace("\\/", "/")) for h in re.findall(r'(?:href|content|value)=[\\"\']+([^"\'\\]+(?:\\/[^"\'\\]*)*)', raw)}
    hs |= {h.replace("\\/", "/") for h in re.findall(r'https?:\\?/\\?/[^"\'\s<>]+', raw)}
    return u, hs


def phenom(http, comp, ids, sigs):
    u, hs = pfade(http, comp)
    akt = "/".join(u.path.strip("/").split("/")[:2])
    f = Counter()
    for h in hs:
        p = urlparse(h)
        if p.netloc == u.netloc:
            m = re.match(r"^/([a-z]{2,8})/([a-z]{2})(?:/|$)", p.path)
            if m:
                f[f"{m.group(1)}/{m.group(2)}"] += 1
    res = {"aktiv": akt, "pfade": dict(f.most_common(60)), "weitere": {}}
    for k in [k for k, _ in f.most_common(30) if k != akt]:
        r = versuch(A.Phenom().list, http, {**comp, "url": f"{u.scheme}://{u.netloc}/{k}/search-results", "max_rows": 150}, KURZ)
        res["weitere"][k] = r if isinstance(r, dict) else vergleich(ids, r)
    return res


def radancy(http, comp, ids, sigs):
    u, hs = pfade(http, comp)
    f = Counter()
    for h in hs:
        p = urlparse(h)
        if p.netloc == u.netloc:
            m = re.match(r"^/([a-z]{2}(?:-[a-z]{2})?)(?:/|$)", p.path)
            if m:
                f[m.group(1)] += 1
    res = {"aktiv": u.path, "pfade": dict(f.most_common(60)), "weitere": {}}
    for k in [k for k, _ in f.most_common(20) if not u.path.startswith(f"/{k}/")]:
        r = versuch(A.Radancy().list, http, {**comp, "url": f"{u.scheme}://{u.netloc}/{k}/search-jobs", "max_pages": 5}, KURZ)
        res["weitere"][k] = r if isinstance(r, dict) else vergleich(ids, r)
    return res


def oracle(http, comp, ids, sigs):
    ad = A.OracleHCM()
    base, api, site, lang = ad._cfg(comp)
    res = {"aktiv": site, "weitere": {}}
    kand = [f"CX_{i}" for i in list(range(1, 13)) + list(range(1001, 1011)) + [2001, 2002, 3001, 3002, 4001, 5001, 6001]] + ["CX"]
    for s in [k for k in kand if k != site]:
        try:
            d = http.json(f"{api}/hcmRestApi/resources/latest/recruitingCEJobRequisitions?onlyData=true&expand=requisitionList"
                          f"&finder=findReqs;siteNumber={s},limit=25,offset=0,keyword=\"intern\"", tries=1)
            it = (d.get("items") or [{}])[0]
            rq = it.get("requisitionList") or []
            if rq:
                raw = [{"url": f"/{r['Id']}", "title": r.get("Title"), "locations": [r.get("PrimaryLocation") or ""]} for r in rq]
                p = praktika(raw)
                neu = [r for r in p if r["url"].strip("/") not in ids]
                res["weitere"][s] = {"treffer": it.get("TotalJobsCount"), "praktika": len(p), "neu": len(neu), "neu_laender": laender(neu),
                                     "bsp": [f"{r['title'][:60]} | {r['locations'][0][:40]}" for r in neu[:4]]}
        except Exception:  # noqa: BLE001
            pass
    return res


def personio(http, comp, ids, sigs):
    res = {"aktiv": comp.get("language", "en"), "weitere": {}}
    for l in ("de", "en", "es", "fr", "it", "nl"):
        if l != res["aktiv"]:
            r = versuch(A.Personio().list, http, {**comp, "language": l}, S)
            res["weitere"][l] = r if isinstance(r, dict) else vergleich(ids, r)
    return res


SPEZIAL = {"workday": workday, "successfactors": successfactors, "phenom": phenom, "radancy": radancy, "oracle": oracle, "personio": personio}


def lese_seite(br, url, tief=True):
    page = br.page()
    reqs = []
    page.on("request", lambda r: reqs.append(r.url))
    try:
        resp = page.goto(url, wait_until="domcontentloaded", timeout=45_000)
        try:
            page.wait_for_load_state("networkidle", timeout=8000)
        except Exception:  # noqa: BLE001
            pass
        page.wait_for_timeout(1500)
        html = page.content()
        pairs = page.evaluate("""() => [...document.querySelectorAll('a[href], option[value], link[hreflang], [data-href], iframe[src]')].map(e =>
            [e.href || e.getAttribute('data-href') || e.src || e.value || '', (e.innerText || e.getAttribute('hreflang') || e.getAttribute('aria-label') || '').trim().slice(0, 60), e.tagName])""")
        titel, final = page.title(), page.url
        blob = "\n".join(reqs + [p[0] for p in pairs]) + "\n" + html
        sig = {}
        for k, rx in SIGS.items():
            f = sorted({m if isinstance(m, str) else "/".join(m) for m in rx.findall(blob)})
            if f:
                sig[k] = f[:12]
        body = page.evaluate("document.body ? document.body.innerText : ''")
        zahl = [clean(m.group(0))[:60] for m in ZAHL.finditer(body)][:5]
        block = BLOCK.search(html[:200000]) if len(html) < 60000 else None
        return {"final": final, "status": resp.status if resp else None, "titel": titel[:80], "sigs": sig, "block": block.group(0) if block else "",
                "links": pairs, "zahl": zahl}
    finally:
        page.close()


ZAHL = re.compile(r"(?:\b(?:of|von|de|total|all)\s+)?\b\d{1,3}(?:[.,' ]?\d{3})*\+?\s*(?:offene|open|current|results?|jobs?|stellen\w*|ergebnisse?|treffer|positions?|vacanc\w+|roles?|openings|opportunit\w+|resultados|empleos|ofertas|offres)\b", re.I)
LANDWORT = re.compile(r"\b(" + "|".join(re.escape(n) for c in GEO.laender.values() for n in (c.get("namen") or []) + [c["name"]] if len(n) > 3) + r"|worldwide|weltweit|country|countries|länder|global)\b", re.I)


def karriereseite(br, comp):
    urls = [u for u in dict.fromkeys([comp.get("career_url"), comp.get("list_url") or comp.get("url")]) if u and "api." not in u]
    out = {"seiten": [], "sigs": {}, "hosts": {}, "laenderlinks": []}
    hosts, ll, hops, done = Counter(), {}, [], set()

    def nimm(u):
        done.add(u)
        d = versuch(lese_seite, br, u)
        out["seiten"].append({k: d.get(k) for k in ("final", "status", "titel", "block", "fehler", "zahl") if d.get(k)} | {"url": u})
        for k, v in (d.get("sigs") or {}).items():
            out["sigs"][k] = sorted(set(out["sigs"].get(k, [])) | set(v))[:15]
        for h, t, tag in d.get("links") or []:
            if tag == "OPTION":
                if LANDWORT.search(t):
                    ll.setdefault(f"OPT {t[:40]}", h[:80])
                continue
            if not h.startswith("http"):
                continue
            hosts[urlparse(h).netloc] += 1
            if (LANDWORT.search(t) and len(t) < 45) or tag == "LINK":
                ll.setdefault(f"{'HL ' if tag == 'LINK' else ''}{t[:40]}", h[:140])
            if HOP.search(t) and urlparse(h).netloc != urlparse(u).netloc and h.split("#")[0] not in done:
                hops.append(h.split("#")[0])
    for u in urls[:2]:
        if "myworkday" not in u:
            nimm(u)
    for h in list(dict.fromkeys(hops))[:3]:
        if h not in done and "linkedin" not in h and "myworkday" not in h:
            nimm(h)
    out["hosts"] = dict(hosts.most_common(25))
    out["laenderlinks"] = dict(list(ll.items())[:70])
    return out


def main():
    nur = [a for a in (Path(__file__).parent / "auftrag.txt").read_text(encoding="utf-8").splitlines()[1:] if a.strip() and not a.startswith("#")]
    comps = [c for c in load_companies(nur or None) if c.get("ats") != "beobachten"][TEIL::TEILE]
    http, br, res = Http(), Browser(), []
    for comp in comps:
        t0 = time.time()
        name, ats = comp["name"], comp.get("ats") or "browser"
        e = {"name": name, "ats": ats}
        print(f"== {name} ({ats})", flush=True)
        try:
            e["karriere"] = karriereseite(br, comp)
        except Exception as x:  # noqa: BLE001
            e["karriere"] = {"fehler": str(x)[:150]}
            br = Browser()
        sigs = e["karriere"].get("sigs") or {}
        raw = []
        try:
            if ats == "browser":
                from scraper.harvest import harvest
                raw = harvest(br.page(), comp)
                for r in raw:
                    r["locations"] = [x for x in (r.get("location"), r.get("card", "")[:300]) if x]
            else:
                raw, _ = collect_http(comp, http, S)
            p = praktika(raw)
            e["basis"] = {"stellen": len(raw), "praktika": len(p), "laender_alle": laender(raw), "laender_praktika": laender(p)}
        except Exception as x:  # noqa: BLE001
            e["basis"] = {"fehler": f"{x.__class__.__name__}: {str(x)[:120]}"}
        if ats == "workday":
            ids = {r["ref"].rsplit("_", 1)[-1].split("-")[0] for r in raw if r.get("ref")}
        else:
            ids = {kennung(r["url"]) for r in raw}
        if ats in SPEZIAL:
            comp = {**comp, "url": comp.get("url") or comp["urls"][0]}
            try:
                e["spezial"] = SPEZIAL[ats](http, comp, ids, sigs)
            except Exception as x:  # noqa: BLE001
                e["spezial"] = {"fehler": f"{x.__class__.__name__}: {str(x)[:150]}"}
                traceback.print_exc()
        e["sek"] = round(time.time() - t0)
        res.append(e)
        OUT.write_text(redact(json.dumps(res, ensure_ascii=False, indent=1)), encoding="utf-8")
        print(f"   {e['sek']}s {e['basis']}", flush=True)
        if br.ctx:  # offene Seiten schließen
            for pg in br.ctx.pages:
                pg.close()


if __name__ == "__main__":
    sys.exit(main())
