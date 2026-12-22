"""Adapter für Bewerbermanagement-Systeme mit öffentlicher Schnittstelle.

Jeder Adapter liefert eine Liste "roher" Stellen:
    url, title, locations (Liste), country_hints (ISO-Codes), posted (YYYY-MM-DD),
    department, text (falls schon vorhanden), modell, intern (System sagt "Praktikum")
und kann bei Bedarf die Detailseite nachladen (detail()).

Konfiguration je Firma in companies.yaml, z. B.:
    - name: Beispiel AG
      ats: workday
      url: https://beispiel.wd3.myworkdayjobs.com/External
"""
from __future__ import annotations

import html
import json
import re
import time
import xml.etree.ElementTree as ET
from datetime import date
from urllib.parse import parse_qs, urlencode, urljoin, urlparse

from .common import clean, html_to_text, parse_date


def _uniq(items: list[dict]) -> list[dict]:
    out, seen = [], set()
    for j in items:
        if j["url"] not in seen:
            seen.add(j["url"])
            out.append(j)
    return out


def _search_terms(comp: dict, settings: dict) -> list[str]:
    return comp.get("suchbegriffe") or settings.get("suchbegriffe") or ["intern", "praktikum"]


# --------------------------------------------------------------------------- Workday
class WorkdayBlocked(RuntimeError):
    """Workday zeigt eine Sicherheitsprüfung (Bot-Schutz) statt der Stellenbörse."""


class Workday:
    """https://<tenant>.wd<N>.myworkdayjobs.com/<site>  (auch mit /de-DE/ o. Ä. davor)

    Seit November 2026 lehnt Workday viele Abrufe vom GitHub-Server mit HTTP 429 ab. Dann wird die
    Stellenbörse in einem echten Browser geöffnet und die Schnittstelle von dort aus abgefragt
    (comp["_browser"] kommt aus run.py). Zeigt Workday eine Sicherheitsprüfung, wird nicht weiter
    versucht; für diese Firmen braucht es eine andere Quelle (z. B. die eigene Karriereseite).
    """

    def __init__(self):
        self._pages = {}  # base/site -> Browser-Seite (für die Detailabrufe derselben Firma)

    def _parts(self, comp):
        """-> (base, tenant, site, prefix). prefix = Pfad der Stellenbörse für Links zu den Stellen.
        Zwei Adressformen: <tenant>.wdN.myworkdayjobs.com/<site> und wdN.myworkdaysite.com/recruiting/<tenant>/<site>."""
        u = urlparse(comp["url"])
        segs = [s for s in u.path.split("/") if s and not re.fullmatch(r"[a-z]{2}(?:-[A-Z]{2})?", s)]
        base = f"{u.scheme}://{u.netloc}"
        if "myworkdaysite.com" in u.netloc and segs[:1] == ["recruiting"]:
            tenant, site = comp.get("tenant") or segs[1], comp.get("site") or segs[2]
            return base, tenant, site, f"/recruiting/{tenant}/{site}"
        tenant = comp.get("tenant") or u.netloc.split(".")[0]
        site = comp.get("site") or segs[0]
        return base, tenant, site, f"/{site}"

    # ---- Abruf: zuerst direkt, bei Sperre über den Browser
    def _browser_page(self, comp):
        base, tenant, site, prefix = self._parts(comp)
        key = f"{base}/{site}"
        if key in self._pages:
            return self._pages[key]
        br = comp.get("_browser")
        if br is None:
            raise RuntimeError("HTTP 429 (kein Browser verfügbar)")
        page = br.page()
        page.goto(f"{base}{prefix}", wait_until="domcontentloaded", timeout=60_000)
        try:
            page.wait_for_load_state("networkidle", timeout=15_000)
        except Exception:  # noqa: BLE001
            pass
        page.wait_for_timeout(2000)
        title = page.title() or ""
        body = page.evaluate("document.body ? document.body.innerText.slice(0, 400) : ''") or ""
        if re.search(r"Security Check|einen Moment|Just a moment|Attention Required", title + " " + body, re.I):
            page.close()
            raise WorkdayBlocked("Workday-Sicherheitsprüfung (Bot-Schutz), Stellenbörse nicht abrufbar")
        self._pages[key] = page
        return page

    @staticmethod
    def _api_bases(base):
        """Schnittstellen-Server in Reihenfolge: <tenant>.wdN.myworkdayjobs.com lehnt GitHub-Server meist ab
        (HTTP 429 bzw. Sicherheitsprüfung), dieselbe Schnittstelle unter wdN.myworkdaysite.com antwortet normal."""
        m = re.match(r"(https?://)[a-z0-9-]+\.(wd\d+)\.myworkdayjobs\.com$", base)
        return ([f"{m.group(1)}{m.group(2)}.myworkdaysite.com"] if m else []) + [base]

    def _call(self, http, comp, url, body=None):
        base, tenant, site, prefix = self._parts(comp)
        key = f"{base}/{site}"
        path = url[len(base):] if url.startswith(base) else urlparse(url).path
        if key not in self._pages and not comp.get("_wd_browser"):
            bases = [comp["_wd_api"]] if comp.get("_wd_api") else self._api_bases(base)
            err = None
            for b in bases:
                try:
                    if body is None:
                        data = http.json(b + path, tries=2, fail_fast_429=True)
                    else:
                        data = http.json(b + path, method="POST", json=body, tries=2, fail_fast_429=True,
                                         headers={"Content-Type": "application/json", "Accept": "application/json"})
                    comp["_wd_api"] = b  # funktionierenden Server für die weiteren Abrufe merken
                    return data
                except Exception as e:  # noqa: BLE001
                    err = e
                    if comp.get("_wd_api"):
                        break
            if not re.search(r"429|403|50\d", str(err)):
                raise err  # type: ignore[misc]
            print(f"    [workday] Server-Abruf abgelehnt ({err}), weiter über den Browser")
        page = self._browser_page(comp)
        for attempt in range(3):
            try:
                st, txt = page.evaluate("""async ([u, b]) => {
                    const o = {method: b ? 'POST' : 'GET', credentials: 'include',
                               headers: {'Accept': 'application/json', 'Content-Type': 'application/json'}};
                    if (b) o.body = JSON.stringify(b);
                    const r = await fetch(u, o); return [r.status, await r.text()];
                }""", [base + path, body])
            except Exception as e:  # noqa: BLE001  (z. B. "Failed to fetch": Seite wurde umgeleitet)
                raise WorkdayBlocked(f"Workday-Abruf im Browser fehlgeschlagen ({str(e)[:80]})") from e
            if st == 200:
                return json.loads(txt)
            if st == 429 and attempt < 2:
                page.wait_for_timeout(8000 * (attempt + 1))
                continue
            if st in (429, 403):
                raise WorkdayBlocked(f"Workday-Bot-Schutz (HTTP {st} auch im Browser)")
            raise RuntimeError(f"HTTP {st}")
        raise RuntimeError("HTTP 429")

    def list(self, http, comp, settings):
        from .common import title_is_internship
        base, tenant, site, prefix = self._parts(comp)
        api = f"{base}/wday/cxs/{tenant}/{site}/jobs"
        out = []
        for term in _search_terms(comp, settings):
            offset, dry = 0, 0
            while offset < comp.get("max_rows", 1000):
                body = {"appliedFacets": comp.get("facets", {}), "limit": 20, "offset": offset, "searchText": term}
                time.sleep(comp.get("pause", 1.0))  # Workday drosselt schnelle Abfolgen (HTTP 429)
                data = self._call(http, comp, api, body)
                posts = data.get("jobPostings") or []
                hits = 0
                for p in posts:
                    if not p.get("externalPath"):
                        continue
                    t = clean(p.get("title"))
                    hits += bool(title_is_internship(t, settings))
                    out.append({
                        "url": f"{base}{prefix}{p['externalPath']}",
                        "title": t,
                        "locations": [p.get("locationsText") or ""],
                        "posted": parse_date(p.get("postedOn")),
                        "ref": p["externalPath"],
                    })
                if len(posts) < 20:
                    break
                # Treffer sind nach Relevanz sortiert: nach 3 Seiten ohne Praktikum ist Schluss
                dry = 0 if hits else dry + 1
                if dry >= 3:
                    break
                offset += 20
        return _uniq(out)

    def detail(self, http, comp, job):
        base, tenant, site, prefix = self._parts(comp)
        time.sleep(comp.get("pause", 0.5))
        d = self._call(http, comp, f"{base}/wday/cxs/{tenant}/{site}{job['ref']}").get("jobPostingInfo", {})
        locs = [d.get("location") or ""] + list(d.get("additionalLocations") or [])
        country = (d.get("country") or {}).get("descriptor")
        remote = (d.get("remoteType") or "").lower()
        return {
            "text": html_to_text(d.get("jobDescription")),
            "locations": [l for l in locs if l] + ([country] if country and len(locs) <= 1 else []),
            "posted": parse_date(d.get("startDate")) or job.get("posted"),
            "extra": clean(d.get("timeType")),
            "modell": "Remote" if "remote" in remote and "hybrid" not in remote else
                      "Hybrid" if "hybrid" in remote or "flex" in remote else
                      "Präsenz" if re.search(r"on.?site|office", remote) else None,
        }


# --------------------------------------------------------------------------- Greenhouse
class Greenhouse:
    """boards.greenhouse.io/<token> oder job-boards.greenhouse.io/<token>"""

    def list(self, http, comp, settings):
        token = comp.get("token") or urlparse(comp["url"]).path.strip("/").split("/")[0]
        data = http.json(f"https://boards-api.greenhouse.io/v1/boards/{token}/jobs?content=true")
        out = []
        for j in data.get("jobs", []):
            locs = [(j.get("location") or {}).get("name") or ""]
            locs += [o.get("location") or o.get("name") or "" for o in j.get("offices") or []]
            out.append({
                "url": j.get("absolute_url"),
                "title": clean(j.get("title")),
                "locations": [l for l in locs if l],
                "posted": parse_date(j.get("first_published") or j.get("updated_at")),
                "department": ", ".join(d.get("name", "") for d in j.get("departments") or []),
                "text": html_to_text(j.get("content")),
                # Zusatzfelder der Firma (z. B. "Workplace Type: Hybrid", "Employment Type: Full-time")
                "extra": " | ".join(f"{m.get('name')}: {m.get('value')}" for m in j.get("metadata") or []
                                    if m.get("value") and isinstance(m.get("value"), (str, int, float))),
            })
        return out


# --------------------------------------------------------------------------- Lever
class Lever:
    """jobs.lever.co/<site> oder jobs.eu.lever.co/<site>"""

    def list(self, http, comp, settings):
        u = urlparse(comp["url"])
        site = comp.get("site") or u.path.strip("/").split("/")[0]
        api = "https://api.eu.lever.co" if ".eu." in u.netloc else "https://api.lever.co"
        data = http.json(f"{api}/v0/postings/{site}?mode=json")
        out = []
        for j in data:
            cat = j.get("categories") or {}
            locs = list(cat.get("allLocations") or []) or [cat.get("location") or ""]
            lists = "\n".join(f"{l.get('text', '')}\n{html_to_text(l.get('content'))}" for l in j.get("lists") or [])
            out.append({
                "url": j.get("hostedUrl"),
                "title": clean(j.get("text")),
                "locations": locs,
                "country_hints": [j["country"]] if j.get("country") else [],
                "posted": parse_date(j.get("createdAt")),
                "department": ", ".join(x for x in (cat.get("department"), cat.get("team")) if x),
                "text": "\n".join([j.get("descriptionPlain") or "", lists, j.get("additionalPlain") or "",
                                   cat.get("commitment") or ""]),
                "modell": {"remote": "Remote", "hybrid": "Hybrid", "onsite": "Präsenz"}.get(j.get("workplaceType") or ""),
                "intern": "intern" in (cat.get("commitment") or "").lower(),
            })
        return out


# --------------------------------------------------------------------------- SmartRecruiters
class SmartRecruiters:
    """jobs.smartrecruiters.com/<CompanyId>"""

    def _cid(self, comp):
        return comp.get("company_id") or urlparse(comp["url"]).path.strip("/").split("/")[0]

    def list(self, http, comp, settings):
        cid = self._cid(comp)
        out = []
        for term in _search_terms(comp, settings):
            offset = 0
            while offset < 1000:
                q = urlencode({"q": term, "limit": 100, "offset": offset})
                data = http.json(f"https://api.smartrecruiters.com/v1/companies/{cid}/postings?{q}")
                items = data.get("content") or []
                for p in items:
                    loc = p.get("location") or {}
                    out.append({
                        "url": f"https://jobs.smartrecruiters.com/{cid}/{p['id']}",
                        "title": clean(p.get("name")),
                        "locations": [loc.get("fullLocation") or ", ".join(x for x in (loc.get("city"), loc.get("region")) if x)],
                        "country_hints": [loc["country"].upper()] if loc.get("country") else [],
                        "posted": parse_date(p.get("releasedDate")),
                        "department": (p.get("department") or {}).get("label") or "",
                        "modell": "Remote" if loc.get("remote") else ("Hybrid" if loc.get("hybrid") else None),
                        "intern": "intern" in json.dumps(p.get("typeOfEmployment") or {}).lower(),
                        "extra": clean((p.get("typeOfEmployment") or {}).get("label") or ""),
                        "ref": p["id"],
                    })
                if len(items) < 100:
                    break
                offset += 100
        return _uniq(out)

    def detail(self, http, comp, job):
        d = http.json(f"https://api.smartrecruiters.com/v1/companies/{self._cid(comp)}/postings/{job['ref']}")
        sec = (d.get("jobAd") or {}).get("sections") or {}
        text = "\n".join(html_to_text((sec.get(k) or {}).get("text")) for k in
                         ("companyDescription", "jobDescription", "qualifications", "additionalInformation"))
        # Zusatzfelder (Startdatum, Dauer, Arbeitszeit …) und Beschäftigungsart
        cf = [f"{c.get('fieldLabel')}: {c.get('valueLabel')}" for c in d.get("customField") or []
              if c.get("valueLabel") and re.search(r"start|beginn|dauer|duration|zeit|time|hours|stunden|remote|hybrid|"
                                                    r"arbeitsmodell|work ?model|contract|vertrag|befrist", str(c.get("fieldLabel")), re.I)]
        toe = (d.get("typeOfEmployment") or {}).get("label") or ""
        loc = d.get("location") or {}
        return {"text": text, "extra": " | ".join(x for x in [toe] + cf if x),
                "modell": "Remote" if loc.get("remote") else ("Hybrid" if loc.get("hybrid") else None)}


# --------------------------------------------------------------------------- Ashby
class Ashby:
    """jobs.ashbyhq.com/<org>"""

    def list(self, http, comp, settings):
        org = comp.get("org") or urlparse(comp["url"]).path.strip("/").split("/")[0]
        data = http.json(f"https://api.ashbyhq.com/posting-api/job-board/{org}?includeCompensation=false")
        out = []
        for j in data.get("jobs", []):
            if j.get("isListed") is False:
                continue
            locs = [j.get("location") or ""] + [s.get("location") or "" for s in j.get("secondaryLocations") or []]
            addr = ((j.get("address") or {}).get("postalAddress") or {})
            hints = [addr["addressCountry"]] if addr.get("addressCountry") else []
            out.append({
                "url": j.get("jobUrl"),
                "title": clean(j.get("title")),
                "locations": [l for l in locs if l] + ([f"{addr.get('addressLocality', '')}, {addr['addressCountry']}"] if addr.get("addressCountry") else []),
                "country_hints": hints if len(hints) == 1 and len(hints[0]) == 2 else [],
                "posted": parse_date(j.get("publishedAt")),
                "department": ", ".join(x for x in (j.get("department"), j.get("team")) if x),
                "text": j.get("descriptionPlain") or html_to_text(j.get("descriptionHtml")),
                "modell": {"Remote": "Remote", "Hybrid": "Hybrid", "OnSite": "Präsenz"}.get(j.get("workplaceType") or "")
                or ("Remote" if j.get("isRemote") else None),
                "intern": (j.get("employmentType") or "").lower() == "intern",
            })
        return out


# --------------------------------------------------------------------------- Capgemini
class Capgemini:
    """Stellenbörse von Capgemini (inkl. Capgemini Invent): JSON-Schnittstelle hinter capgemini.com/careers.
    Die Suchseite ignoriert Suchbegriffe in der Adresse, daher werden alle Stellen seitenweise gelesen
    und erst danach über den Titel gefiltert. Optional: params (zusätzliche Abfrageparameter), max_pages.
    """
    API = "https://cg-jobstream-api.azurewebsites.net/api/job-search"

    def list(self, http, comp, settings):
        out, seen = [], set()
        size = comp.get("page_size", 100)
        for page in range(1, comp.get("max_pages", 80) + 1):
            q = urlencode({"page": page, "size": size, **(comp.get("params") or {})})
            data = http.json(f"{self.API}?{q}")
            rows = data.get("data") or []
            new = 0
            for j in rows:
                jid = j.get("_id") or j.get("id")
                if not jid or jid in seen:
                    continue
                seen.add(jid)
                new += 1
                cc = (j.get("country_code") or "").split("-")[-1].upper()
                ref, src = j.get("ref") or "", (j.get("source") or "").lower()
                url = f"https://www.capgemini.com/jobs/{ref}+{src}" if ref and src else j.get("apply_job_url")
                if not url:
                    continue
                lvl = f"{j.get('experience_level') or ''} {j.get('contract_type') or ''}".lower()
                out.append({
                    "url": url,
                    "title": clean(j.get("title")),
                    "locations": [", ".join(x for x in (j.get("location"), cc) if x)],
                    "country_hints": [cc] if len(cc) == 2 else [],
                    "posted": parse_date(j.get("updated_at") or j.get("indexed_at")),
                    "department": clean(j.get("professional_communities") or j.get("sbu") or ""),
                    "text": html_to_text(j.get("description")) or j.get("description_stripped") or "",
                    "intern": "intern" in lvl or "student" in lvl,
                    "brand": j.get("brand") or "",
                })
            if page == 1:
                print(f"    [capgemini] {data.get('count')} Stellen insgesamt, Seite 1: {len(rows)}")
            if not rows or not new:
                break
        return out


# --------------------------------------------------------------------------- RSS-/Atom-Feed
class Feed:
    """Stellen-Feed im RSS- oder Atom-Format (z. B. Oleeo/tal.net: …/jobboard/vacancy/3/feed).
    Konfiguration: url = Feed-Adresse (oder urls: mehrere Feeds). Der Ort wird aus Titel und
    Kurzbeschreibung gelesen; die Detailseite liefert den Volltext, sonst die Kurzbeschreibung.
    """

    @staticmethod
    def _tag(el, *names):
        for child in el:
            if child.tag.rsplit("}", 1)[-1] in names:
                return child
        return None

    def list(self, http, comp, settings):
        raw = http.get(comp["url"], headers={"Accept": "application/atom+xml, application/rss+xml, text/xml"}).text
        root = ET.fromstring(raw.encode() if isinstance(raw, str) else raw)
        out = []
        for el in root.iter():
            if el.tag.rsplit("}", 1)[-1] not in ("entry", "item"):
                continue
            t = self._tag(el, "title")
            ln = self._tag(el, "link")
            url = (ln.get("href") or (ln.text or "")).strip() if ln is not None else ""
            if not url:
                continue
            summ = self._tag(el, "summary", "content", "description")
            summary = html_to_text(summ.text or "") if summ is not None else ""
            dt = self._tag(el, "published", "updated", "pubDate")
            title = clean(t.text if t is not None else "")
            out.append({
                "url": urljoin(comp["url"], url),
                "title": title,
                "locations": [x for x in (title, summary[:300]) if x],
                "posted": parse_date(dt.text) if dt is not None and dt.text else None,
                "summary": summary,
            })
        return _uniq(out)

    def detail(self, http, comp, job):
        try:
            d = fetch_html_detail(http, job["url"])
        except Exception:  # noqa: BLE001  (Detailseite gesperrt: Kurzbeschreibung reicht)
            d = {}
        if len(d.get("text") or "") < max(200, len(job.get("summary") or "")):
            d["text"] = job.get("summary") or d.get("text", "")
        return d


# --------------------------------------------------------------------------- Personio
class Personio:
    """<firma>.jobs.personio.de (oder .com)"""

    def list(self, http, comp, settings):
        u = urlparse(comp["url"] if "://" in comp["url"] else "https://" + comp["url"])
        base = f"https://{u.netloc}"
        r = http.get(f"{base}/xml?language={comp.get('language', 'en')}")
        root = ET.fromstring(r.content)
        out = []
        for p in root.iter("position"):
            g = lambda tag: clean(p.findtext(tag))  # noqa: E731
            offices = [g("office")] + [clean(o.text) for o in p.findall("./additionalOffices/office")]
            text = "\n".join(f"{clean(d.findtext('name'))}\n{html_to_text(d.findtext('value'))}"
                             for d in p.findall("./jobDescriptions/jobDescription"))
            out.append({
                "url": f"{base}/job/{g('id')}",
                "title": g("name"),
                "locations": [o for o in offices if o],
                "posted": parse_date(g("createdAt")),
                "department": g("department"),
                "text": text + "\n" + g("schedule"),
                "intern": g("employmentType").lower() == "intern",
            })
        return out


# --------------------------------------------------------------------------- Recruitee
class Recruitee:
    """<firma>.recruitee.com"""

    def list(self, http, comp, settings):
        u = urlparse(comp["url"] if "://" in comp["url"] else "https://" + comp["url"])
        # api_url: z. B. das Recruitee-Widget einer eigenen Website (career.recruitee.com/api/c/<id>/widget/)
        data = http.json(comp.get("api_url") or f"https://{u.netloc}/api/offers/")
        out = []
        for j in data.get("offers", []):
            locs = [", ".join(x for x in (l.get("city"), l.get("country")) if x) for l in j.get("locations") or []]
            locs = locs or [", ".join(x for x in (j.get("city"), j.get("country")) if x)]
            hints = list({(l.get("country_code") or "").upper() for l in j.get("locations") or [] if l.get("country_code")})
            if not hints and j.get("country_code"):
                hints = [j["country_code"].upper()]
            out.append({
                "url": j.get("careers_url"),
                "title": clean(j.get("title")),
                "locations": locs,
                "country_hints": hints,
                "posted": parse_date(j.get("published_at") or j.get("created_at")),
                "department": j.get("department") or "",
                "text": html_to_text(j.get("description")) + "\n" + html_to_text(j.get("requirements")),
                "modell": "Remote" if j.get("remote") else ("Hybrid" if j.get("hybrid") else None),
                "intern": "intern" in (j.get("employment_type_code") or "").lower(),
            })
        return out


# --------------------------------------------------------------------------- SAP SuccessFactors (Career Site Builder)
class SuccessFactors:
    """Karriereseiten im Stil jobs.<firma>.com/search/?q=  (SAP SuccessFactors RMK/CSB)"""

    ROW = re.compile(r'<tr[^>]*class="[^"]*data-row[^"]*"[^>]*>(.*?)</tr>', re.S | re.I)
    LINK = re.compile(r'<a[^>]+href="([^"]*/job/[^"]+)"[^>]*class="[^"]*jobTitle-link[^"]*"[^>]*>(.*?)</a>|'
                      r'<a[^>]+class="[^"]*jobTitle-link[^"]*"[^>]+href="([^"]*/job/[^"]+)"[^>]*>(.*?)</a>', re.S | re.I)
    LOC = re.compile(r'class="[^"]*jobLocation[^"]*"[^>]*>(.*?)</span>', re.S | re.I)
    DATE = re.compile(r'class="[^"]*jobDate[^"]*"[^>]*>(.*?)</span>', re.S | re.I)

    def list(self, http, comp, settings):
        u = urlparse(comp["url"])
        base = f"{u.scheme}://{u.netloc}"
        prefix = u.path.rstrip("/")  # z. B. careers.ey.com/ey -> /ey/search/
        out = []
        # Manche Portale zeigen je Sprache andere Stellen (VW: deutsche Stellen nur mit de_DE)
        for locale, term in [(lo, t) for lo in (comp.get("locales") or [comp.get("locale", "en_US")])
                             for t in _search_terms(comp, settings)]:
            for start in range(0, comp.get("max_rows", 500), 25):
                q = urlencode({"q": term, "locale": locale, "startrow": start,
                               "sortColumn": "referencedate", "sortDirection": "desc"})
                raw = http.get(f"{base}{prefix}/search/?{q}", headers={"Accept": "text/html"}).text
                rows = self.ROW.findall(raw)
                if not rows and start == 0 and "CSRFToken" in raw:
                    # neues Career-Site-Builder-Layout: Stellen kommen per JSON-API
                    found = self._csb(http, base, raw, term, locale, comp)
                    if term == _search_terms(comp, settings)[0]:
                        print(f"    [successfactors] CSB-API: {len(found)} Stellen")
                    if found:
                        out += found
                        break
                if not rows:  # anderes Layout: alle Links auf /job/... nehmen
                    rows = [m.group(0) for m in re.finditer(r'<a[^>]+href="[^"]*/job/[^"]+"[^>]*>.*?</a>', raw, re.S | re.I)]
                    rows = [r if "jobTitle-link" in r else r.replace("<a ", '<a class="jobTitle-link" ', 1) for r in rows]
                    if start == 0 and term == _search_terms(comp, settings)[0]:
                        print(f"    [successfactors] keine Tabellenzeilen; {len(rows)} /job/-Links; "
                              f"Seite {len(raw)} Zeichen, Anfang: {clean(html_to_text(raw))[:160]!r}")
                for row in rows:
                    m = self.LINK.search(row)
                    if not m:
                        continue
                    href, title = (m.group(1), m.group(2)) if m.group(1) else (m.group(3), m.group(4))
                    loc = self.LOC.search(row)
                    dt = self.DATE.search(row)
                    out.append({
                        "url": urljoin(base, href.split("?")[0]),
                        "title": clean(html_to_text(title)),
                        "locations": [clean(html_to_text(loc.group(1)))] if loc else [],
                        "posted": parse_date(html_to_text(dt.group(1))) if dt else None,
                    })
                if len(rows) < 25:
                    break
        return _uniq(out)

    def _csb(self, http, base, raw, term, locale, comp):
        tok = re.search(r'CSRFToken\s*=\s*["\']([^"\']+)', raw)
        headers = {"Content-Type": "application/json", "Accept": "application/json",
                   "X-CSRF-Token": tok.group(1) if tok else "", "Referer": base + "/"}
        out = []
        for page in range(0, comp.get("max_rows", 500) // 10):
            body = {"locale": locale, "pageNumber": page, "sortBy": "", "keywords": term, "location": "",
                    "facetFilters": {}, "brand": "", "skills": [], "categoryId": 0, "alertId": "", "rcmCandidateId": ""}
            try:
                data = http.json(f"{base}/services/recruiting/v1/jobs", method="POST", json=body, headers=headers)
            except Exception as e:
                print(f"    [successfactors] CSB-API Fehler: {e}")
                break
            items = data.get("jobSearchResult") or []
            for it in items:
                r = it.get("response") or it
                jid, slug = r.get("id"), __import__("html").unescape(r.get("urlTitle") or "job")
                if not jid:
                    continue
                locs = r.get("jobLocationShort") or r.get("jobLocationState") or []
                if isinstance(locs, str):
                    locs = [locs]
                out.append({
                    "url": f"{base}/job/{slug}/{jid}-{locale}/",
                    "key": str(jid),  # gleiche Stelle in mehreren Sprachen nur einmal
                    "title": clean(html_to_text(r.get("unifiedStandardTitle") or r.get("title") or "")),
                    "locations": [clean(html_to_text(l)) for l in locs if l],
                    "posted": parse_date(r.get("unifiedStandardStart") or ""),
                })
            if len(items) < 10 or len(out) >= (data.get("totalJobs") or 0):
                break
        return out

    def detail(self, http, comp, job):
        return fetch_html_detail(http, job["url"])


# --------------------------------------------------------------------------- Eightfold
class Eightfold:
    """Karriereseiten von Eightfold (z. B. jobs.<firma>.com/careers), braucht 'domain'"""

    def list(self, http, comp, settings):
        u = urlparse(comp["url"])
        base = f"{u.scheme}://{u.netloc}"
        domain = comp.get("domain") or ".".join(u.netloc.split(".")[-2:])
        out = []
        for term in _search_terms(comp, settings):
            for start in range(0, comp.get("max_rows", 500), 10):
                q = urlencode({"domain": domain, "start": start, "num": 10, "query": term, "sort_by": "timestamp"})
                data = http.json(f"{base}/api/apply/v2/jobs?{q}")
                pos = data.get("positions") or []
                for p in pos:
                    out.append({
                        "url": p.get("canonicalPositionUrl") or f"{base}/careers/job/{p['id']}",
                        "title": clean(p.get("name")),
                        "locations": list(p.get("locations") or []) or [p.get("location") or ""],
                        "posted": parse_date(p.get("t_create")),
                        "department": p.get("department") or "",
                        "ref": p["id"],
                    })
                if len(pos) < 10:
                    break
        return _uniq(out)

    def detail(self, http, comp, job):
        u = urlparse(comp["url"])
        domain = comp.get("domain") or ".".join(u.netloc.split(".")[-2:])
        d = http.json(f"{u.scheme}://{u.netloc}/api/apply/v2/jobs/{job['ref']}?domain={domain}")
        return {"text": html_to_text(d.get("job_description"))}


# --------------------------------------------------------------------------- Jibe (iCIMS-Karriereseiten)
class Jibe:
    """Karriereseiten auf Jibe/iCIMS (z. B. jobs.booking.com/booking/jobs): Schnittstelle /api/jobs.

    Konfiguration: url = Stellenliste (…/<site>/jobs). Die Antwort enthält die ganze Beschreibung."""

    def list(self, http, comp, settings):
        u = urlparse(comp["url"])
        base = f"{u.scheme}://{u.netloc}"
        jobs_path = u.path.rstrip("/") or "/jobs"
        out = []
        for term in _search_terms(comp, settings):
            for page in range(1, comp.get("max_pages", 10) + 1):
                data = http.json(f"{base}/api/jobs?{urlencode({'keywords': term, 'page': page, 'limit': 100})}")
                rows = data.get("jobs") or []
                for row in rows:
                    j = row.get("data") or row
                    slug = j.get("slug") or j.get("req_id")
                    if not slug:
                        continue
                    loc = j.get("full_location") or ", ".join(str(x) for x in (j.get("city"), j.get("state"), j.get("country"))
                                                               if isinstance(x, str) and x)
                    out.append({
                        "url": f"{base}{jobs_path}/{slug}",
                        "title": clean(j.get("title")),
                        "locations": [loc] if loc else [],
                        "posted": parse_date(j.get("posted_date") or j.get("create_date") or ""),
                        "department": clean(", ".join(
                            (c.get("name", "") if isinstance(c, dict) else str(c)) for c in (j.get("categories") or [])
                        ) if isinstance(j.get("categories"), list) else ""),
                        "text": html_to_text(j.get("description") or "")[:12000],
                    })
                if len(rows) < 100 or len(out) >= (data.get("totalCount") or 0):
                    break
        return _uniq(out)

    def detail(self, http, comp, job):
        return fetch_html_detail(http, job["url"])


# --------------------------------------------------------------------------- Telekom (Global Career Website)
def _slugify(text: str) -> str:
    import unicodedata
    t = unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", t).strip("-") or "job"


def next_rsc_text(raw: str) -> str:
    """Next.js-Seiten (App Router) liefern Inhalte als self.__next_f.push([1,"…"]): zusammensetzen."""
    parts = []
    for m in re.finditer(r'self\.__next_f\.push\(\[1,"((?:[^"\\]|\\.)*)"\]\)', raw):
        try:
            parts.append(json.loads(f'"{m.group(1)}"'))
        except ValueError:
            continue
    return "".join(parts)


def next_rsc_html_blocks(raw: str) -> list[str]:
    """Textblöcke 'id:T<länge hex>,<inhalt>' aus den Next.js-Daten, die HTML enthalten (z. B. Stellenbeschreibung)."""
    b = next_rsc_text(raw).encode("utf-8")
    out = []
    for m in re.finditer(rb"([0-9a-f]{1,6}):T([0-9a-f]{1,8}),<", b):
        n = int(m.group(2), 16)
        out.append(b[m.end() - 1:m.end() - 1 + n].decode("utf-8", "ignore"))
    return out


class TelekomGCW:
    """careers.telekom.com: Die Seite ignoriert ?keywords= und blättert per Knopf. Die Stellenliste kommt
    aus /api/jobs-proxy/search, gefiltert nach Einstiegsart (experience_level).

    Optional: stufen (Liste der Einstiegsarten, Standard: studentisches Praktikum), locale (de)."""

    def list(self, http, comp, settings):
        from urllib.parse import quote
        u = urlparse(comp["url"])
        base = f"{u.scheme}://{u.netloc}"
        locale = comp.get("locale", "de")
        out = []
        for stufe in comp.get("stufen") or ["studentisches Praktikum"]:
            page, pages = 1, 1
            while page <= min(pages, comp.get("max_pages", 30)):
                data = http.json(f"{base}/api/jobs-proxy/search?page={page}&experience_level={quote(stufe)}",
                                 method="POST", json={"user_query": "", "locale": locale})
                pages = int((data.get("pagination_info") or {}).get("number_of_pages") or 1)
                for j in data.get("data") or []:
                    rid = str(j.get("requisition_id") or "")
                    if not rid:
                        continue
                    out.append({
                        "url": f"{base}/{locale}/jobs/{_slugify(j.get('title') or j.get('job_title'))}-{rid}",
                        "title": clean(j.get("job_title") or j.get("title")),
                        "locations": [clean(c) for c in str(j.get("city") or "").split(",") if clean(c)],
                        "department": j.get("category") or "",
                        "intern": "praktikum" in stufe.lower(),
                        "ref": rid,
                    })
                page += 1
        return _uniq(out)

    def detail(self, http, comp, job):
        raw = http.get(job["url"], headers={"Accept": "text/html"}).text
        blocks = next_rsc_html_blocks(raw)
        text = html_to_text(max(blocks, key=len)) if blocks else ""
        if len(text) < 100:  # Seitenaufbau geändert: allgemeine Auswertung versuchen
            return fetch_html_detail(http, job["url"])
        return {"text": text[:12000]}


# --------------------------------------------------------------------------- Oracle Recruiting Cloud
class OracleHCM:
    """Karriereseiten von Oracle (…/hcmUI/CandidateExperience/… oder eigene Domain mit /sites/CX_1)

    Konfiguration: url = Startseite der Stellenbörse (z. B. https://jobs.nokia.com/en/sites/CX_1),
    optional api_host (Oracle-Server, falls die eigene Domain die Schnittstelle nicht durchreicht).
    """

    def _cfg(self, comp):
        u = urlparse(comp["url"])
        site = comp.get("site") or (re.search(r"/sites/([A-Za-z0-9_]+)", u.path) or [None, "CX_1"])[1]
        api = comp.get("api_host") or f"{u.scheme}://{u.netloc}"
        lang = (re.search(r"^/([a-z]{2}(?:-[A-Z]{2})?)/", u.path) or [None, "en"])[1]
        return f"{u.scheme}://{u.netloc}", api.rstrip("/"), site, lang

    def list(self, http, comp, settings):
        base, api, site, lang = self._cfg(comp)
        path = urlparse(comp["url"]).path
        prefix = path[:path.find("/sites/")] if "/sites/" in path else f"/{lang}"  # z. B. /en oder /hcmUI/CandidateExperience/en
        out = []
        for term in _search_terms(comp, settings):
            for offset in range(0, comp.get("max_rows", 500), 25):
                finder = (f'findReqs;siteNumber={site},limit=25,offset={offset},keyword="{term}",'
                          f'sortBy=POSTING_DATES_DESC')
                url = (f"{api}/hcmRestApi/resources/latest/recruitingCEJobRequisitions?onlyData=true"
                       f"&expand=requisitionList.secondaryLocations&finder={finder}")
                data = http.json(url)
                items = (data.get("items") or [{}])[0]
                reqs = items.get("requisitionList") or []
                for r in reqs:
                    locs = [r.get("PrimaryLocation") or ""] + [x.get("Name", "") for x in r.get("secondaryLocations") or []]
                    out.append({
                        "url": f"{base}{prefix}/sites/{site}/job/{r['Id']}",
                        "title": clean(r.get("Title")),
                        "locations": [l for l in locs if l],
                        "country_hints": [r["PrimaryLocationCountry"]] if r.get("PrimaryLocationCountry") else [],
                        "posted": parse_date(r.get("PostedDate")),
                        "department": r.get("JobFamily") or "",
                        "ref": r["Id"],
                    })
                if len(reqs) < 25:
                    break
        return _uniq(out)

    def detail(self, http, comp, job):
        base, api, site, lang = self._cfg(comp)
        url = (f"{api}/hcmRestApi/resources/latest/recruitingCEJobRequisitionDetails?expand=all&onlyData=true"
               f'&finder=ById;Id="{job["ref"]}",siteNumber={site}')
        d = (http.json(url).get("items") or [{}])[0]
        text = " ".join(html_to_text(d.get(k)) for k in ("ExternalDescriptionStr", "ExternalResponsibilitiesStr",
                                                          "ExternalQualificationsStr", "CorporateDescriptionStr") if d.get(k))
        locs = [d.get("PrimaryLocation") or ""] + [x.get("Name", "") for x in d.get("secondaryLocations") or []]
        wp = f"{d.get('WorkplaceTypeCode') or ''} {d.get('WorkplaceType') or ''}".lower()  # ORA_ON_SITE, ORA_HYBRID, ORA_REMOTE
        modell = ("Hybrid" if "hybrid" in wp else "Remote" if "remote" in wp else
                  "Präsenz" if re.search(r"on.?site|office", wp) else None)
        extra = " ".join(clean(d.get(k) or "") for k in ("JobSchedule", "JobType", "ContractType", "WorkerType") if d.get(k))
        return {"text": text, "locations": [l for l in locs if l], "extra": extra, "modell": modell}


# --------------------------------------------------------------------------- Phenom
class Phenom:
    """Karriereseiten von Phenom People (…/<land>/<sprache>/search-results, Daten über POST /widgets).
    Konfiguration: url = Suchseite, z. B. https://careers.dhl.com/global/en/search-results
    """

    def _cfg(self, http, comp):
        u = urlparse(comp["url"])
        base = f"{u.scheme}://{u.netloc}"
        segs = [x for x in u.path.split("/") if x]
        country, lang = (segs[0], segs[1]) if len(segs) >= 2 else ("global", "en")
        raw = http.get(comp["url"], headers={"Accept": "text/html"}).text
        ref = comp.get("refnum") or (re.search(r'"refNum"\s*:\s*"([^"]+)"', raw) or [None, None])[1]
        locale = (re.search(r'"locale"\s*:\s*"([a-z]{2}_[a-z]{2,})"', raw) or [None, f"{lang}_{country}"])[1]
        return base, country, lang, ref, locale, raw

    @staticmethod
    def _job(base, country, lang, j):
        slug = re.sub(r"[^A-Za-z0-9]+", "-", j.get("title") or "job").strip("-")
        locs = j.get("multi_location") or [j.get("location") or ", ".join(
            x for x in (j.get("city"), j.get("state"), j.get("country")) if x)]
        return {
            "url": f"{base}/{country}/{lang}/job/{j.get('jobId') or j.get('jobSeqNo')}/{slug}",
            "title": clean(j.get("title")),
            "locations": [l for l in locs if l],
            "posted": parse_date(j.get("postedDate") or j.get("dateCreated")),
            "department": j.get("category") or "",
        }

    @staticmethod
    def ddo(raw: str) -> dict:
        """Phenom bettet die erste Trefferseite als phApp.ddo = {...} ins HTML ein."""
        i = raw.find("phApp.ddo")
        if i < 0:
            return {}
        j = raw.find("{", i)
        try:
            return json.JSONDecoder().raw_decode(raw[j:])[0]
        except Exception:  # noqa: BLE001
            return {}

    def _list_html(self, http, comp, settings, base, country, lang):
        """Rückfall: Suchergebnisseiten als HTML laden und die eingebetteten Daten lesen."""
        out = []
        for term in _search_terms(comp, settings):
            for start in range(0, comp.get("max_rows", 600), 10):
                q = urlencode({"keywords": term, "from": start, "s": 1})
                raw = http.get(f"{comp['url'].split('?')[0]}?{q}", headers={"Accept": "text/html"}).text
                d = self.ddo(raw)
                rs = d.get("eagerLoadRefineSearch") or d.get("refineSearch") or {}
                jobs = (rs.get("data") or {}).get("jobs") or []
                out += [self._job(base, country, lang, j) for j in jobs]
                if start == 0 and term == _search_terms(comp, settings)[0]:
                    print(f"    [phenom] HTML-Daten: {len(jobs)} Stellen auf Seite 1 (von {rs.get('totalHits')})")
                if len(jobs) < 10 or start + 10 >= (rs.get("totalHits") or 0):
                    break
        return _uniq(out)

    def list(self, http, comp, settings):
        base, country, lang, ref, locale, raw = self._cfg(http, comp)
        if not ref:
            print(f"    [phenom] keine refNum gefunden, Seite {len(raw)} Zeichen")
            return self._list_html(http, comp, settings, base, country, lang)
        page_id = comp.get("page_id") or (re.search(r'"pageId"\s*:\s*"(page\d+[^"]*)"', raw) or [None, "page20"])[1]
        out = []
        for term in _search_terms(comp, settings):
            for start in range(0, comp.get("max_rows", 600), 50):
                body = {"lang": locale, "deviceType": "desktop", "country": country, "pageName": "search-results",
                        "ddoKey": "refineSearch", "sortBy": "Most recent", "subsearch": "", "from": start, "jobs": True,
                        "counts": False, "all_fields": [], "size": 50, "clearAll": False, "jdsource": "facets",
                        "isSliderEnable": False, "pageId": page_id, "siteType": "external", "keywords": term,
                        "global": True, "selected_fields": {}, "locationData": {}, "refNum": ref}
                data = http.json(f"{base}/widgets", method="POST", json=body,
                                 headers={"Content-Type": "application/json", "Referer": comp["url"]})
                jobs = ((data.get("refineSearch") or {}).get("data") or {}).get("jobs") or []
                out += [self._job(base, country, lang, j) for j in jobs]
                if start == 0 and term == _search_terms(comp, settings)[0]:
                    print(f"    [phenom] refNum {ref}, {page_id}, Seite 1: {len(jobs)} Stellen")
                if len(jobs) < 50:
                    break
        if not out:  # Schnittstelle liefert nichts (z. B. Coles): eingebettete Daten der Suchseiten lesen
            out = self._list_html(http, comp, settings, base, country, lang)
        return _uniq(out)

    def detail(self, http, comp, job):
        raw = http.get(job["url"], headers={"Accept": "text/html"}).text
        d = fetch_html_detail(http, job["url"], raw=raw)
        # Phenom bettet die Stelle als phApp.ddo.jobDetail ein: Felder wie Arbeitszeit, Arbeitsmodell, Start
        jd = ((self.ddo(raw).get("jobDetail") or {}).get("data") or {}).get("job") or {}
        bits = []
        for k, v in jd.items():
            if isinstance(v, (str, int, float)) and str(v).strip() and len(str(v)) < 120 and \
                    re.search(r"type|time|remote|workplace|schedule|duration|dauer|start|hours|stunden|contract|befrist", k, re.I):
                bits.append(f"{k}: {v}")
        if bits:
            d["extra"] = " ".join(x for x in (d.get("extra"), " | ".join(bits)) if x)
            wp = " ".join(str(jd.get(k, "")) for k in jd if re.search(r"remote|workplace|location_?type", k, re.I)).lower()
            if not d.get("modell") and wp:
                d["modell"] = ("Hybrid" if "hybrid" in wp else "Remote" if re.search(r"remote|virtual", wp) else
                               "Präsenz" if re.search(r"on.?site|office", wp) else None)
        if len(d.get("text") or "") < 300 and jd.get("description"):
            d["text"] = html_to_text(jd["description"])[:15000]
        return d


# --------------------------------------------------------------------------- Mercedes-Benz
class MercedesBenz:
    """Stellenbörse von Mercedes-Benz (jobs.api.mercedes-benz.com/search, alle Stellen inkl. Beschreibung)"""

    FIELDS = ["ID", "PositionID", "PositionTitle", "PositionURI", "PositionLocation.CityName",
              "PositionLocation.CountryCode", "PositionLocation.DisplayName", "ParentOrganizationName",
              "PositionStartDate", "PositionFormattedDescription", "PositionFormattedDescription.Content",
              "JobCategory.Name", "CareerLevel.Name", "PositionSchedule.Name", "PublicationStartDate", "UserArea"]

    def list(self, http, comp, settings):
        out, first, total = [], 1, None
        while total is None or first <= min(total, comp.get("max_rows", 2000)):
            q = {"LanguageCode": "EN", "SearchParameters": {"FirstItem": first, "CountItem": 100,
                 "Sort": [{"Criterion": "PublicationStartDate", "Direction": "DESC"}], "MatchedObjectDescriptor": self.FIELDS},
                 "SearchCriteria": [{"CriterionName": "PublicationLanguage.Code", "CriterionValue": ["EN"]}]}
            data = http.json("https://jobs.api.mercedes-benz.com/search?" + urlencode({"data": json.dumps(q, separators=(",", ":"))}),
                             headers={"Origin": "https://jobs.mercedes-benz.com", "Referer": "https://jobs.mercedes-benz.com/"})
            res = data.get("SearchResult") or {}
            total = res.get("SearchResultCountAll") or 0
            items = res.get("SearchResultItems") or []
            for it in items:
                j = it.get("MatchedObjectDescriptor") or {}
                locs = [", ".join(x for x in (l.get("CityName"), l.get("CountryCode")) if x) for l in j.get("PositionLocation") or []]
                desc = j.get("PositionFormattedDescription") or []
                if isinstance(desc, (dict, str)):
                    desc = [desc]
                text = "\n".join(html_to_text(d.get("Content") if isinstance(d, dict) else d) for d in desc
                                  if (d.get("Content") if isinstance(d, dict) else d))
                ua = j.get("UserArea") or {}
                if isinstance(ua, dict):  # weitere Textblöcke (Aufgaben, Profil) je nach Ausgabe der Schnittstelle
                    text += "\n" + "\n".join(html_to_text(v) for v in ua.values() if isinstance(v, str) and len(v) > 40)
                sched = ", ".join(x.get("Name", "") for x in (j.get("PositionSchedule") or []) if isinstance(x, dict))
                start = j.get("PositionStartDate") or ""
                if start:
                    text += f"\nStart: {start}"
                out.append({
                    "url": j.get("PositionURI"), "title": clean(j.get("PositionTitle")),
                    "locations": [l for l in locs if l], "posted": parse_date(j.get("PublicationStartDate") or ""),
                    "department": ", ".join(c.get("Name", "") for c in j.get("JobCategory") or []),
                    "text": text.strip() if len(text.strip()) > 200 else "",
                    "extra": sched,
                })
            if not items:
                break
            first += len(items)
        print(f"    [mercedes] {total} Stellen insgesamt, {sum(1 for o in out if o['text'])} mit Beschreibung")
        return _uniq(out)

    def detail(self, http, comp, job):
        d = fetch_html_detail(http, job["url"])
        if job.get("extra"):
            d["extra"] = job["extra"]
        return d


# --------------------------------------------------------------------------- Avature
class Avature:
    """Karriereseiten von Avature, erkennbar an …/SearchJobs und …/JobDetail/<titel>/<nr>.
    Konfiguration: url = Portal ohne /SearchJobs, z. B. https://jobs.siemens.com/en_US/externaljobs
    (mehrere Sprachen oder Portale über urls). Optional: suchpfad (Standard SearchJobs), max_pages.

    Der Suchbegriff gehört in den Pfad (/SearchJobs/praktikum). ?search= und ?keyword= ignorieren die meisten
    Portale und liefern dann nur die neuesten Stellen aller Bereiche.
    """

    LINK = re.compile(r'<a[^>]+href="([^"]*/JobDetail[/?][^"]*)"[^>]*>(.*?)</a>', re.S | re.I)
    SEITE = re.compile(r"[?&;](\w*?)RecordsPerPage=(\d+)(?:&|&amp;)\1Offset=(\d+)")

    def __init__(self):
        self._pages = {}  # Server -> Browser-Seite, wenn der einfache Abruf abgelehnt wird

    def _html(self, http, comp, url):
        host = urlparse(url).netloc
        page = self._pages.get(host)
        if page is None or page.is_closed() or comp.get("_browser") is None:
            try:
                return http.get(url, headers={"Accept": "text/html"}, tries=2).text
            except Exception:  # noqa: BLE001
                if comp.get("_browser") is None:
                    raise
                page = self._pages[host] = comp["_browser"].page()  # im Browser lesen
        page.goto(url, wait_until="domcontentloaded", timeout=60_000)
        page.wait_for_timeout(1500)
        return page.content()

    def _treffer(self, raw, base):
        out, seen = [], set()
        teile = re.split(r"<article[\s>]", raw)
        teile = teile[1:] if len(teile) > 1 else re.split(r"<(?:li|tr)[\s>]", raw)[1:]
        for t in teile:
            for m in self.LINK.finditer(t):
                url = urljoin(base, m.group(1).replace("&amp;", "&")).split("#")[0]
                title = clean(html_to_text(m.group(2)))
                if len(title) < 4 or re.fullmatch(r"(view|learn|read|mehr|details|apply|ver|leer).{0,20}", title, re.I):
                    continue
                key = (re.findall(r"\d{3,}", url) or [url])[-1]
                if key in seen:
                    break
                seen.add(key)
                karte = t[:t.find("</article>")] if "</article>" in t else t[:4000]
                karte = clean(html_to_text(re.sub(r"^[^<]*?>", "", karte)))
                out.append({"url": url, "title": title, "locations": [karte.replace(title, " ", 1)[:250]],
                            "posted": parse_date(karte), "key": key})
                break
        return out

    def list(self, http, comp, settings):
        from urllib.parse import quote
        from .common import title_is_internship
        base = comp["url"].rstrip("/")
        pfad = comp.get("suchpfad", "SearchJobs")
        out, seen = [], set()
        for ti, term in enumerate(_search_terms(comp, settings)):
            offset, dry, param, step = 0, 0, "job", 50
            for page in range(comp.get("max_pages", 40)):
                url = f"{base}/{pfad}/{quote(term)}/?{param}RecordsPerPage={step}" + (f"&{param}Offset={offset}" if offset else "")
                raw = self._html(http, comp, url)
                if page == 0:  # Blätter-Parameter und Seitengröße nennt das Portal selbst
                    m = self.SEITE.search(raw)
                    if m:
                        param, step = m.group(1), int(m.group(2))
                rows = self._treffer(raw, base)
                neu = [r for r in rows if r["key"] not in seen]
                if ti == 0 and page == 0:
                    print(f"    [avature] {base}: {len(rows)} Stellen auf Seite 1, {step} je Seite")
                seen |= {r["key"] for r in neu}
                out += neu
                dry = 0 if any(title_is_internship(r["title"], settings) for r in rows) else dry + 1
                offset += step
                if not rows or dry >= 6 or not re.search(rf"{param}Offset=(?:{offset}|{offset + step})(?!\d)", raw):
                    break
        return _uniq(out)

    def detail(self, http, comp, job):
        d = fetch_html_detail(http, job["url"], raw=self._html(http, comp, job["url"]))
        i = d["text"].find(job["title"][:40], 150)  # Menü davor weglassen: Anzeige beginnt mit der zweiten Nennung des Titels
        if i > 0:
            d["text"] = d["text"][i:]
        d["locations"] = d.get("locations") or self.felder_ort(d["text"])
        return d

    STADT = re.compile(r"(?:primary |all |job |work |workplace |office |additional |additional office )?(?:locations?|location\(s\)|standorte?|"
                       r"city|cities|stadt|ort|arbeitsort|sede|città|ciudad|ubicación|lieu)\s*:?$", re.I)
    LAND = re.compile(r"(?:country|country\s*/\s*region|region\s*/\s*country|land|paese|país|pays|any .{2,20} location in)\s*:?$", re.I)

    @classmethod
    def felder_ort(cls, text: str) -> list[str]:
        """Ort aus dem Kopf der Anzeige: Feldname und Wert stehen in getrennten Zeilen ("City", "Bukarest")."""
        roh = text[:3000].split("\n")
        staedte, laender = [], []
        for i, z in enumerate(roh[:120]):
            z = z.strip("• ").strip()
            ziel = staedte if cls.STADT.fullmatch(z) else laender if cls.LAND.fullmatch(z) else None
            if ziel is None:
                continue
            punkt, k = False, i + 1
            while k < len(roh) and len(ziel) < 12:
                w = roh[k].strip()
                k += 1
                if w in ("•", "*"):
                    punkt = True
                    continue
                wert = w.lstrip("•* ").strip()
                if not wert or len(wert) > 120 or cls.STADT.fullmatch(wert) or cls.LAND.fullmatch(wert):
                    break
                ziel.append(wert)
                if not (punkt or w[:1] in "•*"):  # nur Aufzählungen haben mehrere Werte
                    break
                punkt = False
                if k < len(roh) and roh[k].strip()[:1] not in ("•", "*"):
                    break
        if len(laender) == 1:
            einzeln = [t.strip() for s_ in staedte for t in re.split(r"[,;/]", s_) if t.strip()]
            return [f"{t.title() if t.isupper() else t}, {laender[0]}" for t in einzeln[:12]] or laender
        return [s_.title() if s_.isupper() else s_ for s_ in staedte] or laender


# --------------------------------------------------------------------------- BMW Group
class BMW:
    """bmwgroup.jobs: Die weltweite Stellentabelle (alle Länder) kommt als HTML-Baustein der Startseite.
    ?textSearch= und die Länderseiten zeigen nur die fünf neuesten Stellen. Der Server antwortet nur echten
    Browsern, deshalb läuft der Abruf über den Browser."""

    TABELLE = ("https://www.bmwgroup.jobs/en/_jcr_content/main/layoutcontainer_5337/"
               "jobfinder30.jobfinder_table.content.html?rowIndex={ab}&blockCount=200")
    ZEILE = re.compile(r'<div class="grp-jobfinder__wrapper" data-job-id="(\d+)">(.*?)(?=<div class="grp-jobfinder__wrapper"|$)', re.S)

    @staticmethod
    def _seite(comp):
        if comp.get("_browser") is None:
            raise RuntimeError("Abruf nur im Browser möglich")
        return comp["_browser"].page()

    def list(self, http, comp, settings):
        page = self._seite(comp)
        page.goto("https://www.bmwgroup.jobs/en.html", wait_until="domcontentloaded", timeout=60_000)
        page.wait_for_timeout(2500)
        out, ab, gesamt = [], 0, None
        attr = lambda t, n: clean(html_to_text((re.search(n + r'="([^"]*)"', t) or [None, ""])[1]))  # noqa: E731
        while gesamt is None or ab < min(gesamt, 5000):
            raw = page.evaluate("async (u) => { const r = await fetch(u); return await r.text(); }", self.TABELLE.format(ab=ab))
            gesamt = int((re.search(r'data-counter="(\d+)"', raw) or [None, 0])[1])
            rows = self.ZEILE.findall(raw)
            for jid, t in rows:
                href = (re.search(r'href="([^"]+)"', t) or [None, ""])[1]
                d = attr(t, "data-posting-date")
                out.append({
                    "url": urljoin("https://www.bmwgroup.jobs/", href), "title": attr(t, "data-job-title"),
                    "locations": [attr(t, "data-job-location")], "department": attr(t, "data-job-field"),
                    "posted": f"{d[:4]}-{d[4:6]}-{d[6:]}" if re.fullmatch(r"\d{8}", d) else None,
                    "intern": bool(re.search(r"intern(ship)?\b|praktik", attr(t, "data-job-type"), re.I)),
                })
            if not rows:
                break
            ab += len(rows)
        print(f"    [bmw] {gesamt} Stellen weltweit, {len(out)} gelesen")
        return _uniq(out)

    def detail(self, http, comp, job):
        from .detail import fetch_detail
        page = getattr(self, "_page", None)
        if page is None or page.is_closed():
            page = self._page = self._seite(comp)
        d = fetch_detail(page, job["url"])
        d["locations"] = [d["location"]] if d.get("location") else []
        return d


# --------------------------------------------------------------------------- Audi
class Audi:
    """careers.audi.com (SAP E-Recruiting): alle offenen Stellen der AUDI AG über die Schnittstelle der Seite."""

    API = "https://careers.audi.com/EREC_OPEN_DESTINATION/sap/opu/odata/sap/zaudi_ui_open_srv/"
    Q = "sap-client=200&sap-language=de&$format=json"

    def list(self, http, comp, settings):
        felder = "Location,ContractType,Company,HierarchyLevel,FunctionalArea"
        d = http.json(f"{self.API}JobSet?{self.Q}&$select=JobID,Title,Posting,PostingAge,RefCode,{felder}&$expand={felder}")
        out = []
        for j in (d.get("d") or {}).get("results") or []:
            tx = lambda k: clean((j.get(k) or {}).get("Text"))  # noqa: E731
            alter = j.get("PostingAge")
            out.append({
                "url": f"https://careers.audi.com/desktop.html#/DETAILS/{j['JobID']}",
                "title": clean(j.get("Title")), "locations": [tx("Location")] if tx("Location") else [],
                "country_hints": ["DE"], "department": tx("FunctionalArea"), "intern": tx("HierarchyLevel") == "Praktikum",
                "posted": date.fromordinal(date.today().toordinal() - alter).isoformat() if isinstance(alter, int) else None,
                "ref": j["JobID"],
            })
        return _uniq(out)

    def detail(self, http, comp, job):
        d = http.json(f"{self.API}JobSet('{job['ref']}')?{self.Q}").get("d") or {}
        text = "\n".join(html_to_text(d.get(k)) for k in ("CompanyDesc", "DepartmentDesc", "TaskDesc", "ProjectDesc", "AdditionalInfo")
                         if d.get(k))
        m = re.search(r"\((\d{12,13})\)", d.get("ZEmploymentStartDate") or "")
        if m:
            text += "\nStart: " + (parse_date(int(m.group(1))) or "")
        return {"text": text}


# --------------------------------------------------------------------------- PUMA
class Puma:
    """about.puma.com: Stellensuche über POST /dd_job_search (10 Treffer je Abruf)."""

    def list(self, http, comp, settings):
        out = []
        for term in _search_terms(comp, settings):
            for ab in range(0, 200, 10):
                d = http.json("https://about.puma.com/dd_job_search", method="POST",
                              json={"q": term, "area": "all", "location": [], "from": ab})
                hits = (d.get("hits") or {}).get("hits") or []
                for h in hits:
                    q = h.get("_source") or {}
                    kopf = re.match(r"Home\s+(.*?)\s+" + re.escape(clean(q.get("title"))), clean(q.get("body")))
                    ort = ", ".join(x.strip() for x in kopf.group(1).split(",")[-2:]) if kopf else ""
                    out.append({"url": urljoin("https://about.puma.com/", q.get("url") or f"/node/{q.get('entity_id')}"),
                                "title": clean(q.get("title")), "locations": [ort] if ort else [],
                                "posted": parse_date(int(q["created"])) if str(q.get("created") or "").isdigit() else None,
                                "text": clean(q.get("body"))[:15000]})
                if len(hits) < 10:
                    break
        return _uniq(out)


# --------------------------------------------------------------------------- Pinpoint
class Pinpoint:
    """Karriereseiten von Pinpoint (…/postings.json)"""

    def list(self, http, comp, settings):
        u = urlparse(comp["url"])
        base = f"{u.scheme}://{u.netloc}"
        data = http.json(f"{base}/postings.json")
        items = data.get("data") if isinstance(data, dict) else data
        out = []
        for p in items or []:
            loc = p.get("location") or {}
            if isinstance(loc, dict):
                loc = loc.get("name") or ", ".join(x for x in (loc.get("city"), loc.get("province"), loc.get("country")) if x)
            url = p.get("url") or urljoin(base, p.get("path") or f"/en/postings/{p.get('id')}")
            text = " ".join(html_to_text(p.get(k)) for k in ("description", "key_responsibilities", "skills_knowledge_expertise",
                                                             "benefits") if p.get(k))
            out.append({
                "url": url, "title": clean(p.get("title")), "locations": [loc] if loc else [],
                "posted": parse_date(p.get("published_at") or p.get("created_at")),
                "department": (p.get("department") or {}).get("name", "") if isinstance(p.get("department"), dict) else "",
                "text": text,
                "modell": clean(p.get("workplace_type_text") or p.get("workplace_type") or ""),
            })
        return _uniq(out)


# --------------------------------------------------------------------------- Radancy (TalentBrew)
class Radancy:
    """Karriereseiten von Radancy/TalentBrew, erkennbar an Links wie /job/<ort>/<titel>/<id>/<id>
    oder /stellenbeschreibung/... Konfiguration: url = Suchseite, z. B. https://careers.ing.com/en/search-jobs
    """

    LINK = re.compile(r'<a[^>]+href="([^"]*/(?:job|jobs|stellenbeschreibung|trabajo|post-vacant|emploi|lavoro)/[^"]+/\d+/\d+)"[^>]*>(.*?)</a>',
                      re.S | re.I)
    LOC = re.compile(r'class="[^"]*job-location[^"]*"[^>]*>(.*?)</span>', re.S | re.I)
    DATE = re.compile(r'class="[^"]*job-date-posted[^"]*"[^>]*>(.*?)</span>', re.S | re.I)

    def list(self, http, comp, settings):
        u = urlparse(comp["url"])
        base = f"{u.scheme}://{u.netloc}"
        path = u.path.rstrip("/")
        lang = (re.match(r"^/([a-z]{2}(?:-[a-z]{2})?)(?:/|$)", path) or [None, ""])[1]
        cands = [path] if path.endswith("search-jobs") else []
        cands += [f"/{lang}/search-jobs" if lang else "", "/search-jobs", path]
        out = []
        for cand in dict.fromkeys(c for c in cands if c):
            path = cand
            try:
                r = http.get(f"{base}{path}/results?Keywords=intern&CurrentPage=1&RecordsPerPage=15",
                             headers={"X-Requested-With": "XMLHttpRequest"})
            except Exception:  # noqa: BLE001
                continue
            if r.status_code == 200 and self.LINK.search(r.text.replace('\\"', '"').replace("\\/", "/")):
                break
        if comp.get("html_search"):  # Schnittstelle ignoriert Suchbegriffe: Suchseiten (?k=…&p=…) als HTML lesen
            path = u.path.rstrip("/")
            print(f"    [radancy] HTML-Suche {path}?k=…")
            seen = set()
            for term in _search_terms(comp, settings):
                for page in range(1, comp.get("max_pages", 30) + 1):
                    raw = http.get(f"{base}{path}?{urlencode({'k': term, 'p': page})}", headers={"Accept": "text/html"}).text
                    new = 0
                    for li in re.split(r"<li[\s>]", raw)[1:]:
                        m = self.LINK.search(li)
                        if not m or urljoin(base, m.group(1)) in seen:
                            continue
                        seen.add(urljoin(base, m.group(1)))
                        new += 1
                        title = re.search(r"<h[23][^>]*>(.*?)</h[23]>", m.group(2), re.S)
                        loc, dt = self.LOC.search(li), self.DATE.search(li)
                        out.append({
                            "url": urljoin(base, m.group(1)),
                            "key": m.group(1).rstrip("/").rsplit("/", 1)[-1],  # Stellen-Nummer: gleiche Stelle in zwei Sprachen einmal
                            "title": clean(html_to_text(title.group(1) if title else m.group(2))),
                            "locations": [clean(html_to_text(loc.group(1)))] if loc else [],
                            "posted": parse_date(html_to_text(dt.group(1))) if dt else None,
                        })
                    if not new:
                        break
            return _uniq(out)
        print(f"    [radancy] Suchpfad {path}")
        seen = set()
        for ti, term in enumerate(_search_terms(comp, settings)):
            term_new, neu_urls = 0, set()
            for page in range(1, comp.get("max_pages", 60) + 1):
                q = urlencode({"ActiveFacetID": 0, "CurrentPage": page, "RecordsPerPage": 100, "Distance": 50,
                               "RadiusUnitType": 0, "Keywords": term, "Location": "", "ShowRadius": "False",
                               "IsPagination": "False", "SearchResultsModuleName": "Search Results",
                               "SearchFiltersModuleName": "Search Filters", "SortCriteria": 0, "SortDirection": 0,
                               "SearchType": 5, "ResultsType": 0})
                r = http.get(f"{base}{path}/results?{q}", headers={"X-Requested-With": "XMLHttpRequest",
                                                                    "Accept": "application/json, text/html"})
                try:
                    raw = r.json().get("results") or ""
                except Exception:  # noqa: BLE001
                    raw = r.text
                found = new = 0
                for li in re.split(r"<li[\s>]", raw)[1:]:
                    m = self.LINK.search(li)
                    if not m:
                        continue
                    found += 1
                    if page == 1:
                        neu_urls.add(m.group(1))
                    if urljoin(base, m.group(1)) not in seen:
                        seen.add(urljoin(base, m.group(1)))
                        new += 1
                    title = re.search(r"<h[23][^>]*>(.*?)</h[23]>", m.group(2), re.S)
                    loc = self.LOC.search(li)
                    dt = self.DATE.search(li)
                    out.append({
                        "url": urljoin(base, m.group(1)),
                        "key": m.group(1).rstrip("/").rsplit("/", 1)[-1],  # Stellen-Nummer: gleiche Stelle in zwei Sprachen einmal
                        "title": clean(html_to_text(title.group(1) if title else m.group(2))),
                        "locations": [clean(html_to_text(loc.group(1)))] if loc else [],
                        "posted": parse_date(html_to_text(dt.group(1))) if dt else None,
                    })
                if page == 1 and ti == 0:
                    print(f"    [radancy] Seite 1: {found} Stellen")
                term_new += new
                # manche Seiten ignorieren RecordsPerPage (z. B. 15 je Seite): weiterblättern, bis nichts Neues kommt
                if not found or not new:
                    break
            if ti == 0:
                erste = neu_urls
            elif term != "internship" and neu_urls == erste:  # Suchbegriff wird ignoriert: weitere Begriffe bringen nichts
                break
        return _uniq(out)

    def detail(self, http, comp, job):
        return fetch_html_detail(http, job["url"])


# --------------------------------------------------------------------------- Globant
class Globant:
    """career.globant.com: Stellen kommen per POST /api/sap/job-requisition-v1 (inkl. Beschreibung).
    Einzelne Stellen haben keine eigene Adresse; der Link führt zur Suche nach dem Stellentitel."""

    def list(self, http, comp, settings):
        from urllib.parse import quote
        base = "https://career.globant.com"
        out = []
        for term in _search_terms(comp, settings):
            for page in range(1, comp.get("max_pages", 20) + 1):
                d = http.json(f"{base}/api/sap/job-requisition-v1", method="POST",
                              json={"page": page, "q": term, "country": "", "deparment": ""},
                              headers={"Content-Type": "application/json", "Referer": base + "/"})
                rows = d.get("jobRequisition") or []
                for r in rows:
                    title = clean(r.get("jobTitle"))
                    out.append({
                        "url": f"{base}/?q={quote(title)}#{r.get('jobReqId')}",
                        "title": title,
                        "locations": [x for x in (r.get("location"), r.get("country")) if x][:1],
                        "posted": parse_date(r.get("createdDateTime") or ""),
                        "text": html_to_text(r.get("jobDescription") or "")[:12000],
                    })
                if len(rows) < 10:
                    break
        return _uniq(out)


# --------------------------------------------------------------------------- UKG / UltiPro
class UltiPro:
    """Stellenbörsen von UKG Pro Recruiting (recruiting.ultipro.com/<KONTO>/JobBoard/<id>/).
    Die Seite lädt die Stellen per POST …/JobBoardView/LoadSearchResults."""

    @staticmethod
    def _board(comp):
        return comp["url"].split("?")[0].rstrip("/")

    def list(self, http, comp, settings):
        board = self._board(comp)
        page = http.get(board + "/", headers={"Accept": "text/html"}).text  # Sitzungs-Cookies
        tok = re.search(r'name="__RequestVerificationToken"[^>]*value="([^"]+)"', page)
        hdr = {"Content-Type": "application/json; charset=utf-8", "X-Requested-With": "XMLHttpRequest",
               "Referer": board + "/"}
        if tok:
            hdr["X-RequestVerificationToken"] = tok.group(1)
        out, skip = [], 0
        while skip < comp.get("max_rows", 500):
            body = {"opportunitySearch": {"Top": 50, "Skip": skip, "QueryString": "",
                                          "OrderBy": [{"Value": "postedDateDesc", "PropertyName": "PostedDate", "Ascending": False}],
                                          "Filters": [{"t": "TermsSearchFilterDto", "fieldName": n, "extra": None, "values": []}
                                                      for n in (4, 5, 6)]},
                    "matchCriteria": {"PreferredJobs": [], "Educations": [], "LicenseAndCertifications": [], "Skills": [],
                                      "hasNoLicenses": False, "SkippedSkills": []}}
            d = http.json(f"{board}/JobBoardView/LoadSearchResults", method="POST", json=body, headers=hdr)
            opps = d.get("opportunities") or d.get("Opportunities") or []
            for o in opps:
                locs, hints = [], []
                for l in o.get("Locations") or []:
                    a = l.get("Address") or {}
                    c = a.get("Country") or {}
                    st = a.get("State") or {}
                    txt = ", ".join(x for x in (a.get("City"), st.get("Name") if isinstance(st, dict) else st,
                                                c.get("Name") if isinstance(c, dict) else c) if x)
                    locs.append(txt or l.get("LocalizedDescription") or l.get("LocalizedName") or "")
                    code = c.get("Code") if isinstance(c, dict) else None
                    if code and len(code) == 2:
                        hints.append(code.upper())
                out.append({
                    "url": f"{board}/OpportunityDetail?opportunityId={o.get('Id')}",
                    "title": clean(o.get("Title")),
                    "locations": [x for x in locs if x],
                    "country_hints": sorted(set(hints)),
                    "posted": parse_date(o.get("PostedDate") or ""),
                    "department": o.get("JobCategoryName") or "",
                    "modell": "Remote" if o.get("FullyRemote") else None,
                    "ref": o.get("Id"),
                })
            if len(opps) < 50:
                break
            skip += 50
        return _uniq(out)

    def detail(self, http, comp, job):
        raw = http.get(job["url"], headers={"Accept": "text/html"}).text
        m = re.search(r"CandidateOpportunityDetail\((\{.*?\})\)\s*[;,]", raw, re.S)
        if m:
            try:
                d = json.loads(m.group(1))
                text = "\n".join(html_to_text(d.get(k)) for k in ("Description", "BriefDescription") if d.get(k))
                if len(text) > 200:
                    return {"text": text[:12000]}
            except ValueError:
                pass
        return fetch_html_detail(http, job["url"])


# --------------------------------------------------------------------------- Detailseite per HTML (ohne Browser)
def _jsonld(raw: str) -> dict:
    for m in re.finditer(r'<script[^>]+application/ld\+json[^>]*>(.*?)</script>', raw, re.S | re.I):
        try:
            d = json.loads(m.group(1).strip())
        except Exception:  # noqa: BLE001
            continue
        stack = [d]
        while stack:
            x = stack.pop()
            if isinstance(x, list):
                stack.extend(x)
            elif isinstance(x, dict):
                t = x.get("@type")
                if t == "JobPosting" or (isinstance(t, list) and "JobPosting" in t):
                    return x
                if "@graph" in x:
                    stack.append(x["@graph"])
    return {}


def jsonld_locations(jp: dict) -> tuple[list[str], list[str]]:
    locs, hints = [], []
    jl = jp.get("jobLocation") or []
    for l in (jl if isinstance(jl, list) else [jl]):
        a = (l or {}).get("address") or {}
        if isinstance(a, str):
            locs.append(a)
            continue
        country = a.get("addressCountry")
        if isinstance(country, dict):
            country = country.get("name")
        locs.append(", ".join(str(x) for x in (a.get("addressLocality"), a.get("addressRegion"), country) if x))
        if isinstance(country, str) and len(country) == 2:
            hints.append(country.upper())
    return [l for l in locs if l], hints


class BrassRing:
    """Stellenbörsen auf Basis von BrassRing (…/TGnewUI/Search/Home/Home?partnerid=…&siteid=…), z. B. UBS."""

    def list(self, http, comp, settings):
        u = urlparse(comp["url"])
        base = f"{u.scheme}://{u.netloc}"
        ids = {k.lower(): v[0] for k, v in parse_qs(u.query).items()}
        raw = http.get(comp["url"], headers={"Accept": "text/html"}).text
        tok = re.search(r'__RequestVerificationToken[^>]+value="([^"]+)', raw)
        ses = re.search(r'CookieValue"[^>]*value="([^"]+)', raw)
        kopf = {"RFT": tok.group(1) if tok else "", "Content-Type": "application/json;charset=UTF-8"}
        body = {"PartnerId": ids["partnerid"], "SiteId": ids["siteid"], "Keyword": "", "Location": "", "KeywordCustomSolrFields": "",
                "LocationCustomSolrFields": "", "TurnOffHttps": False, "Latitude": 0, "Longitude": 0,
                "EncryptedSessionValue": ses.group(1) if ses else "", "FacetFilterFields": {"Facet": []},
                "PowerSearchOptions": {"PowerSearchOption": []}, "SortType": "LastUpdated"}
        out = []
        for term in comp.get("suchbegriffe") or [""]:  # "" = alle Stellen (höchstens 50 je Abruf)
            d = http.json(f"{base}/TgNewUI/Search/Ajax/MatchedJobs", method="POST", headers=kopf, json={**body, "Keyword": term})
            jobs = (d.get("Jobs") or {}).get("Job") or []
            for j in jobs:
                f = {(q.get("QuestionName") or "").lower(): clean(html_to_text(q.get("Value") or "")) for q in j.get("Questions") or []}
                jid = f.get("reqid")
                if not jid or any(o["key"] == jid for o in out):
                    continue
                if not out:
                    print("    [brassring] Felder: " + "; ".join(f"{k}={v[:40]}" for k, v in f.items() if v))
                out.append({"url": f"{base}/TGnewUI/Search/home/HomeWithPreLoad?partnerid={ids['partnerid']}&siteid={ids['siteid']}"
                                   f"&PageType=JobDetails&jobid={jid}", "key": jid, "title": f.get("jobtitle") or "",
                            "locations": [f[k] for k in comp.get("ortsfelder") or [] if f.get(k)],
                            "posted": parse_date(f.get("lastupdated"))})
            print(f"    [brassring] {term or 'alle'}: {len(jobs)} von {d.get('JobsCount')} Stellen gelesen")
        return out

    def detail(self, http, comp, job):
        raw = http.get(job["url"], headers={"Accept": "text/html"}).text
        m = re.search(r'id="preLoadJSON"[^>]*?value="([^"]*)"', raw) or re.search(r'value="([^"]*)"[^>]*id="preLoadJSON"', raw)
        if not m:
            raise RuntimeError("keine Stellendaten in der Seite")
        felder, stapel = [], [json.loads(html.unescape(m.group(1)))]
        while stapel:  # alle Frage/Antwort-Paare der Anzeige einsammeln
            d = stapel.pop()
            if isinstance(d, dict):
                if d.get("AnswerValue"):
                    felder.append((clean(html_to_text(str(d.get("QuestionName") or ""))), html_to_text(str(d["AnswerValue"]))))
                stapel.extend(reversed(list(d.values())))
            elif isinstance(d, list):
                stapel.extend(reversed(d))
        felder = list(dict.fromkeys(felder))
        ort = {n.lower(): clean(v) for n, v in felder if re.search(r"^(city|location|country)", n, re.I) and len(v) < 80}
        stadt = next((v for n, v in ort.items() if n.startswith("city")), "")
        land = next((v for n, v in ort.items() if n.startswith("country")), "")
        orte = [", ".join(x for x in (stadt, re.split(r"\s*[-/]\s*", land)[0]) if x)] if stadt or land else list(ort.values())[:1]
        return {"text": "\n".join(f"{n}: {v}" if len(v) < 80 else v for n, v in felder), "locations": orte}


class Jungheinrich:
    """jungheinrich.com: weltweite Stellensuche über POST /jh-api/jobs/search/…"""

    def list(self, http, comp, settings):
        base, out = "https://www.jungheinrich.com", []
        for ab in range(0, 2000, 100):
            d = http.json(f"{base}/jh-api/jobs/search/2058400/2058400", method="POST", json={
                "filter": {"query": None, "businessArea": None, "targetGroup": None, "distance": 50, "city": None, "country": None,
                           "lat": None, "lng": None, "company": None},
                "order": {"orderBy": "publishedAt", "dir": "desc"}, "paging": {"offset": ab, "perPage": 100}, "locale": ""})
            rows = d if isinstance(d, list) else next((v for v in d.values() if isinstance(v, list)), [])
            for j in rows:
                o = j.get("location") or {}
                out.append({"url": urljoin(base, j.get("detailUrl") or ""), "title": clean(j.get("name")),
                            "locations": [", ".join(x for x in (o.get("city"), o.get("country")) if x)],
                            "posted": parse_date(j.get("createdAt"))})
            if len(rows) < 100:
                break
        return _uniq(out)

    def detail(self, http, comp, job):
        return fetch_html_detail(http, job["url"])


class Softgarden:
    """Karriereseiten von Softgarden (<firma>.career.softgarden.de oder eigene Adresse): vollständige Stellenliste
    in /jobs.feed.json (die Seite selbst zeigt nur die ersten Stellen)."""

    def list(self, http, comp, settings):
        u = urlparse(comp["url"])
        base = f"{u.scheme}://{u.netloc}"
        out = []
        for e in http.json(f"{base}/jobs.feed.json").get("dataFeedElement") or []:
            jp = e.get("item") or {}
            jid = jp.get("identifier")
            jid = jid.get("value") if isinstance(jid, dict) else jid
            locs, hints = jsonld_locations(jp)
            out.append({"url": jp.get("url") or f"{base}/jobs/{jid}/", "key": str(jid), "title": clean(html_to_text(jp.get("title"))),
                        "locations": locs, "country_hints": hints, "posted": parse_date(jp.get("datePosted")),
                        "text": html_to_text(jp.get("description"))})
        return _uniq(out)


class Tencent:
    """careers.tencent.com: Suche über /tencentcareer/api/post/Query (die Suchseite übergeht den Suchbegriff)."""

    def list(self, http, comp, settings):
        out = []
        for term in ("intern", "internship"):
            for seite in range(1, 6):
                q = urlencode({"timestamp": int(time.time() * 1000), "keyword": term, "pageIndex": seite, "pageSize": 100,
                               "language": "en-us", "area": "us"})
                d = (http.json(f"https://careers.tencent.com/tencentcareer/api/post/Query?{q}").get("Data") or {})
                posts = d.get("Posts") or []
                for j in posts:
                    out.append({"url": f"https://careers.tencent.com/en-us/jobdesc.html?postId={j['PostId']}",
                                "title": clean(j.get("RecruitPostName")),
                                "locations": [", ".join(x for x in (j.get("LocationName"), j.get("CountryName")) if x)],
                                "posted": parse_date(j.get("LastUpdateTime")), "text": clean(j.get("Responsibility"))})
                if len(posts) < 100:
                    break
        return _uniq(out)


def fetch_html_detail(http, url: str, raw: str | None = None) -> dict:
    raw = raw if raw is not None else http.get(url, headers={"Accept": "text/html"}).text
    jp = _jsonld(raw)
    locs, hints = jsonld_locations(jp) if jp else ([], [])
    m = re.search(r'<(?:span|div)[^>]+(?:itemprop="description"|class="[^"]*jobdescription[^"]*")[^>]*>(.*)', raw, re.S | re.I)
    text = html_to_text(jp.get("description")) if jp.get("description") else ""
    if len(text) < 300:
        alt = html_to_text(m.group(1)[:200_000]) if m else html_to_text(raw)
        text = alt if len(alt) > len(text) else text
    et = jp.get("employmentType") if jp else None  # FULL_TIME, PART_TIME, INTERN …
    et = " ".join(et) if isinstance(et, list) else (et or "")
    jlt = str(jp.get("jobLocationType") or "") if jp else ""
    return {"text": text[:15000], "locations": locs, "country_hints": hints,
            "posted": parse_date(jp.get("datePosted")) if jp else None,
            "extra": clean(et), "modell": "Remote" if "TELECOMMUTE" in jlt.upper() else None}


ADAPTERS = {
    "mercedes": MercedesBenz(), "oracle": OracleHCM(), "phenom": Phenom(), "pinpoint": Pinpoint(),
    "radancy": Radancy(), "avature": Avature(), "bmw": BMW(), "audi": Audi(), "puma": Puma(), "brassring": BrassRing(), "tencent": Tencent(), "softgarden": Softgarden(), "jungheinrich": Jungheinrich(),
    "workday": Workday(), "greenhouse": Greenhouse(), "lever": Lever(), "smartrecruiters": SmartRecruiters(),
    "ashby": Ashby(), "personio": Personio(), "recruitee": Recruitee(), "successfactors": SuccessFactors(),
    "eightfold": Eightfold(), "telekom": TelekomGCW(), "jibe": Jibe(), "feed": Feed(), "capgemini": Capgemini(), "ultipro": UltiPro(), "globant": Globant(),
}


def detect_ats(url: str) -> str | None:
    """Erkennt das System an der Adresse der Karriereseite."""
    h = urlparse(url).netloc.lower()
    if "myworkdayjobs.com" in h or "myworkdaysite.com" in h:
        return "workday"
    if "greenhouse.io" in h:
        return "greenhouse"
    if "lever.co" in h:
        return "lever"
    if "smartrecruiters.com" in h:
        return "smartrecruiters"
    if "ashbyhq.com" in h:
        return "ashby"
    if "personio." in h:
        return "personio"
    if "recruitee.com" in h:
        return "recruitee"
    if "avature.net" in h:
        return "avature"
    return None
