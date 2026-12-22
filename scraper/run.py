"""Hauptprogramm: sammelt Praktika, filtert, bewertet und schreibt docs/data/jobs.json.

Aufruf:  python -m scraper.run [--debug] [--only "Firma A" "Firma B"] [--list-only] [--reclassify]
"""
from __future__ import annotations

import argparse
import json
import re
import os
import sys
import time
import traceback
from datetime import date, datetime, timezone

from . import classify, textinfo
from .adapters import ADAPTERS, detect_ats
from .common import (DEBUG_DIR, KA, LAENDER_OUT, OUTPUT_FILE, STATE_FILE, Http, clean, companies_file,
                     fold, load_companies, load_settings, load_yaml, slug, tidy_title,
                     title_is_internship)
from .geo import Geo

MAX_DETAILS_PER_COMPANY = 800
STATE_VERSION = 1
# Bei verbesserten Lese-Regeln erhöhen: gespeicherte Stellen mit vielen fehlenden Angaben werden dann
# einmal neu gelesen (Detailseite + Bewertung). Eine Stelle wird dabei nie entfernt.
EXTRACT_VERSION = 7
TEXT_CACHE = STATE_FILE.parent / "texts.json.gz"  # Anzeigentexte für neues Lesen ohne erneuten Abruf
LOC_LABEL = re.compile(r"(?:^|\n)\s*(?:standort|standorte|arbeitsort|einsatzort|dienstort|ort|location|locations|work location|"
                       r"job location|city|ubicaci[oó]n|localizaci[oó]n|lugar de trabajo|sede)\s*[:|]\s*([^\n]{2,80})", re.I)


# --------------------------------------------------------------------------- Länderdaten
def build_laender(cfg: dict, settings: dict) -> dict:
    vorlagen = cfg.get("vorlagen") or {}
    laender = {}
    for code, c in cfg["laender"].items():
        base = dict(vorlagen.get(c.get("vorlage"), {}))
        base.update({k: v for k, v in c.items() if k not in ("namen", "staedte", "vorlage")})
        laender[code] = {
            "name": base["name"], "kontinent": base["kontinent"], "visum": bool(base.get("visum")),
            "erasmus": base.get("erasmus", False), "visum_text": clean(base.get("visum_text")),
            "links": base.get("links") or [], "foerderung": base.get("foerderung") or [],
            "hubs": list((c.get("staedte") or {}).keys()),
        }
    return {
        "stand": cfg.get("stand"), "kontinente": cfg.get("kontinente"), "laender": laender,
        "foerderungen": {k: {**v, "text": clean(v.get("text"))} for k, v in (cfg.get("foerderungen") or {}).items()},
        "allgemein": [{**a, "text": clean(a.get("text"))} for a in cfg.get("allgemein") or []],
        "pflichtstunden": settings.get("pflichtstunden", 720),
    }


# --------------------------------------------------------------------------- Zustand
def load_state() -> dict:
    if STATE_FILE.exists():
        s = json.loads(STATE_FILE.read_text(encoding="utf-8"))
        if s.get("version") == STATE_VERSION:
            return s
    return {"version": STATE_VERSION, "jobs": {}, "rejected": {}}


def previous_output() -> dict:
    try:
        return json.loads(OUTPUT_FILE.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return {}


def all_companies(company_status: list[dict], jobs_out: list[dict], prev: dict) -> list[dict]:
    status = {s["name"]: s for s in company_status}
    prev_f = {f["name"]: f for f in prev.get("firmen", [])}
    out = []
    for c in load_yaml(companies_file()) or []:
        name = c["name"]
        career = c.get("career_url") or c.get("url") or c.get("list_url")
        if name in status:
            s = status[name]
            e = {"name": name, "career_url": career, "ok": s["ok"], "note": s["note"], "aktiv": True}
            if s.get("beobachtet"):
                e["beobachtet"] = True
                e["hinweise"] = s.get("hinweise") or []
        elif c.get("enabled", True) and name in prev_f:
            e = dict(prev_f[name])
        else:
            e = {"name": name, "career_url": career, "ok": True, "aktiv": bool(c.get("enabled", True)),
                 "note": "" if c.get("enabled", True) else (c.get("hinweis") or "derzeit nicht automatisch abrufbar")}
        e["stellen"] = sum(1 for j in jobs_out if j["firma"] == name)
        out.append(e)
        for sub in (c.get("unterfirmen") or {}):
            se = dict(e, name=sub, career_url=(c.get("unterfirmen_urls") or {}).get(sub, career))
            se["stellen"] = sum(1 for j in jobs_out if j["firma"] == sub)
            out.append(se)
    seen, uniq = set(), []
    for e in out:  # jede Firma nur einmal (Unterfirmen können sonst doppelt erscheinen)
        if e["name"] not in seen:
            seen.add(e["name"])
            uniq.append(e)
    return uniq


# --------------------------------------------------------------------------- Bewertung einer Stelle
def karten_orte(orte: list[dict], comp: dict, geo: Geo) -> list[dict]:
    """Bei Browser-Quellen ist der "Ort" der Kartentext. Steht das Land durch die Quelle fest (default_land), würde sonst
    jedes Wort der Karte als Stadt gelten ("Recht AT"). Deshalb zählen nur bekannte Städte dieses Landes."""
    from .ortsuche import _f, welt
    w, out = welt(), []
    for o in orte:
        s = o.get("stadt")
        k = _f(s or "")
        echt = s in ("Remote",) or geo.city_country.get(s) == o["land"] or (k in w and w[k][0] == o["land"])
        neu = {**o, "stadt": s if echt else (comp.get("default_stadt") if o["land"] == comp.get("default_land") else None) or KA}
        if neu not in out:
            out.append(neu)
    echte = {o["land"] for o in out if o["stadt"] != KA}
    return [o for o in out if o["stadt"] != KA or o["land"] not in echte]


def evaluate(job: dict, comp: dict, geo: Geo, settings: dict) -> tuple[dict | None, str]:
    """Prüft Ort, Sprache und BWL-Bezug und liest die Eckdaten. -> (Eintrag, Grund)"""
    hints = job.get("country_hints") or ([comp["default_land"]] if comp.get("default_land") else None)
    locs = [] if comp.get("nur_land") else (job.get("locations") or [])  # Ortstext unbrauchbar: nur default_land
    orte, status = geo.resolve(locs, hints)
    if not orte and status != "fremd" and comp.get("ort_aus_titel"):  # z. B. UNICEF: Ort steht nur im Titel
        orte, status = geo.resolve([job["title"]], None)
    text = textinfo.strip_similar(job.get("text") or "")
    if not orte and status == "unbekannt" and text and not comp.get("nur_land"):
        # Ort steht oft nur als Feld in der Anzeige ("Standort: Stuttgart", "Location: Madrid")
        labels = [m.group(1) for m in LOC_LABEL.finditer(text[:6000])][:3]
        if labels:
            o2, s2 = geo.resolve(labels, hints)
            if o2 or s2 == "fremd":
                orte, status = o2, s2
    if job.get("_ats") == "browser" and orte and (comp.get("default_land") or comp.get("orte_pruefen")):
        orte = karten_orte(orte, comp, geo)
    if not orte and status != "unbekannt":  # nur eindeutig fremde Orte schließen aus
        return None, f"Ort {status}: {'; '.join(job.get('locations') or [])[:80]}"
    # Ort nicht erkennbar: Stelle bleibt drin (orte = []), die Website zeigt "Ort unbekannt"
    ok, lang = textinfo.language_ok(f"{job['title']}\n{text}", settings["sprachen"])
    if not ok:
        return None, f"Sprache {lang}"
    a = classify.assess(job["title"], job.get("department", ""), text, ngo=bool(comp.get("ngo")))
    if not a["relevant"]:
        return None, f"kein BWL-Bezug ({a['grund']})"
    full = f"{job['title']}\n{text}\n{job.get('extra', '')}"
    dauer, wochen = textinfo.extract_duration(full)
    stunden, h = textinfo.extract_hours(full)
    posted = job.get("posted")
    if posted and posted > date.today().isoformat():  # Datum in der Zukunft ist meist die Bewerbungsfrist
        posted = None
    start, start_monat = textinfo.extract_start(f"{text}\n{job.get('extra', '')}", posted or date.today().isoformat(),
                                                title=job["title"])
    modell = job.get("modell") or textinfo.guess_modell(f"{job['title']}\n{text}\n{job.get('extra', '')}",
                                                         job.get("locations"))
    return {
        "url": job["url"], "company": company_for(job, comp), "title": clean(job["title"]),
        "posted": posted, "orte": orte, "fachbereich": a["fachbereich"], "arbeitsmodell": modell,
        "start": start, "start_monat": start_monat, "dauer": dauer, "dauer_wochen": wochen,
        "stunden": stunden, "stunden_num": h, "sprache": lang, "grund": a["grund"],
        "tl": len(text),  # Länge des gelesenen Anzeigentexts: ab ~400 Zeichen gilt eine fehlende Angabe als "nicht genannt"
    }, "ok"


# --------------------------------------------------------------------------- Abruf je Firma
def collect_http(comp: dict, http: Http, settings: dict) -> tuple[list[dict], object]:
    ats = comp.get("ats") or detect_ats(comp.get("url", "") or (comp.get("urls") or [""])[0])
    adapter = ADAPTERS[ats]
    urls = comp.get("urls") or [comp.get("url") or comp.get("career_url")]
    out, seen = [], set()
    for u in urls:  # mehrere Stellenbörsen derselben Firma (z. B. Berufserfahrene + Nachwuchs)
        for j in adapter.list(http, {**comp, "url": u}, settings):
            k = j.get("key") or j["url"]  # key: Stellen-Nummer, gleiche Stelle in zwei Sprachen zählt einmal
            if k not in seen:
                seen.add(k)
                j["_src"] = u
                out.append(j)
    return out, adapter


def quellen(comp: dict) -> list[dict]:
    """Hauptquelle der Firma plus "weitere_quellen" (z. B. Länderportale mit eigenem Bewerbersystem).
    Eine weitere Quelle ist ein eigener Block mit ats/url bzw. list_url/job_link; Name, Tochterfirmen und
    ngo kommen von der Firma. Optional land: Hinweis für das Protokoll, default_land wie sonst auch."""
    erbe = {k: comp[k] for k in ("name", "career_url", "unterfirmen", "ngo", "suchbegriffe") if k in comp}
    return [comp] + [{**erbe, **q, "_weitere": True} for q in comp.get("weitere_quellen") or []]


def ats_von(q: dict) -> str:
    return q.get("ats") or detect_ats(q.get("url", "")) or "browser"


class Vorabruf:
    """Liest die Stellenlisten aller Firmen mit Schnittstelle gleichzeitig (eigene Verbindung je Firma, höchstens
    zwei Abrufe je Server). Der Hauptlauf holt sich die Ergebnisse ab. Klappt ein Abruf hier nicht, wiederholt
    ihn der Hauptlauf wie bisher selbst (dort steht auch der Browser als Rückfall bereit)."""

    def __init__(self, companies: list[dict], settings: dict, threads: int = 10):
        from collections import defaultdict
        from concurrent.futures import ThreadPoolExecutor
        from threading import Lock, Semaphore
        self.settings, self.lock = settings, Lock()
        self.sem = defaultdict(lambda: Semaphore(2))
        self.pool = ThreadPoolExecutor(threads)
        self.fut = {}
        for c in companies:
            for i, q in enumerate(quellen(c)):
                if ats_von(q) not in ("browser", "beobachten"):
                    self.fut[(c["name"], i)] = self.pool.submit(self._lesen, dict(q))

    @staticmethod
    def _server(q: dict) -> str:
        from urllib.parse import urlparse
        host = urlparse(q.get("url") or (q.get("urls") or [q.get("career_url") or ""])[0]).netloc
        m = re.search(r"\.(wd\d+)\.myworkdayjobs\.com$", host)
        return m.group(1) if m else ats_von(q) if ats_von(q) in ("smartrecruiters", "greenhouse", "ashby", "lever") else host

    def _lesen(self, q: dict):
        with self.lock:
            sem = self.sem[self._server(q)]
        with sem:
            q.pop("_browser", None)
            return collect_http(q, Http(), self.settings)

    def holen(self, name: str, i: int):
        f = self.fut.pop((name, i), None)
        if f is None:
            return None
        try:
            return f.result()
        except Exception as e:  # noqa: BLE001
            print(f"    [vorab] {e.__class__.__name__}: {str(e)[:120]} – Abruf wird wiederholt")
            return None

    def ende(self):
        self.pool.shutdown(wait=False, cancel_futures=True)


KEEP_FAILED_RUNS = 4  # bei wöchentlichem Lauf ca. 2 Wochen (zwei Termine je Woche)

PAGE_SIZES = {10, 12, 15, 20, 24, 25, 30, 40, 50, 100}


def better_title(old: str, new: str, url: str) -> str:
    """Gespeicherten Titel bereinigen; den neu gelesenen nur nehmen, wenn er den alten kürzt
    (alter Titel = neuer Titel + Kartentext) oder der alte offensichtlich kein Titel ist."""
    old_t, new = tidy_title(old, url), clean(new)
    if new and new != old_t and (fold(old_t).startswith(fold(new)) or len(old_t) > 150):
        return new
    return old_t


def search_warnings(comp: dict, ats: str, zahlen: dict, hstats: dict | None) -> list[str]:
    """Hinweise, dass eine Firma vermutlich nicht alle Praktika liefert (Suche ignoriert, nur 1 Seite gelesen)."""
    found, prakt = zahlen.get("gefunden", 0), zahlen.get("praktika", 0)
    if not found or prakt:
        return []
    out = []
    hs = hstats or {}
    paging = comp.get("pages") or comp.get("next_click") or comp.get("follow") or hs.get("auto_next_neu")
    if ats == "browser" and hs.get("extra") and not any(hs["extra"]):
        out.append("alle Such-URLs liefern dieselben Stellen, der Suchbegriff wird vermutlich ignoriert")
    if ats == "browser" and found in PAGE_SIZES and not paging:
        out.append(f"genau {found} Stellen und kein Praktikum, vermutlich nur die erste Seite gelesen")
    return out


def posted_ok(j: dict) -> str | None:
    """Veröffentlichungsdatum, sofern plausibel (nicht in der Zukunft)."""
    p = j.get("posted")
    return p if p and p <= date.today().isoformat() else None


def needs_reread(j: dict, cached: bool = True) -> bool:
    """Gespeicherte Stelle, die mit den aktuellen Lese-Regeln noch nicht gelesen wurde (seit Version 4: alle,
    damit auch falsch gelesene Angaben korrigiert werden, nicht nur Lücken)."""
    if j.get("dauer_wochen") and j["dauer_wochen"] < 4:  # "1 Wochen", "1 Monat": vermutlich falsch gelesen
        j["dauer"], j["dauer_wochen"] = KA, None
    if j.get("rv", 1) >= 5 and not cached and j.get("rv", 1) < EXTRACT_VERSION:
        # seit Version 5 nur noch kleine Regeländerungen: ohne gespeicherten Text kein erneuter Abruf nötig
        j["rv"] = EXTRACT_VERSION
        return False
    return j.get("rv", 1) < EXTRACT_VERSION


FIELDS = ("orte", "arbeitsmodell", "start", "start_monat", "dauer", "dauer_wochen", "stunden", "stunden_num", "posted")


def sanitize(j: dict) -> None:
    """Offensichtlich falsche gespeicherte Angaben entfernen (gilt auch für Stellen, die nicht neu gelesen werden)."""
    sm = j.get("start_monat")
    if sm and j.get("start") not in ("ab sofort",):
        y, m = int(sm[:4]), int(sm[5:7])
        t = date.today()
        posted = j.get("posted") or j.get("first_seen") or t.isoformat()
        lo = int(posted[:4]) * 12 + int(posted[5:7]) - 1
        if not (lo <= y * 12 + m <= t.year * 12 + t.month + 20):  # vor der Veröffentlichung oder > 20 Monate voraus
            j["start"], j["start_monat"] = KA, None
    if j.get("dauer_wochen") and j["dauer_wochen"] < 4:
        j["dauer"], j["dauer_wochen"] = KA, None
    if j.get("stunden_num") and not (8 <= j["stunden_num"] <= 48):
        j["stunden"], j["stunden_num"] = KA, None


def load_text_cache() -> dict:
    try:
        import gzip
        return json.loads(gzip.decompress(TEXT_CACHE.read_bytes()).decode("utf-8"))
    except Exception:  # noqa: BLE001
        return {}


def save_text_cache(cache: dict, keep: set) -> None:
    import gzip
    data = {u: v for u, v in cache.items() if u in keep}
    raw = json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    TEXT_CACHE.write_bytes(gzip.compress(raw, 9, mtime=0))


def names_of(comp: dict) -> list[str]:
    """Firmenname plus Tochterfirmen, die auf derselben Stellenbörse ausgeschrieben werden."""
    return [comp["name"]] + list((comp.get("unterfirmen") or {}).keys())


def company_for(job: dict, comp: dict) -> str:
    """Ordnet eine Stelle einer Tochterfirma zu, wenn deren Name im Titel, Ort oder Text vorkommt."""
    hay = " ".join([job.get("title", ""), " ".join(job.get("locations") or []), (job.get("text") or "")[:1500]])
    for name, rx in (comp.get("unterfirmen") or {}).items():
        if re.search(rx or re.escape(name), hay, re.I):
            return name
    return comp["name"]


class Browser:
    """Startet Chromium erst, wenn eine Firma ohne Schnittstelle dran ist."""

    def __init__(self):
        self.pw = self.browser = self.ctx = None

    def page(self):
        if not self.ctx:
            from playwright.sync_api import sync_playwright
            from .common import UA
            self.pw = sync_playwright().start()
            self.browser = self.pw.chromium.launch(headless=True, executable_path=os.environ.get("CHROME_PATH") or None,
                                                   args=["--disable-blink-features=AutomationControlled"])
            self.ctx = self.browser.new_context(user_agent=UA, locale="en-US", viewport={"width": 1366, "height": 900})
            self.ctx.add_init_script("Object.defineProperty(navigator, 'webdriver', {get: () => undefined})")
        return self.ctx.new_page()

    def close(self):
        if self.browser:
            self.browser.close()
            self.pw.stop()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--debug", action="store_true", help="Rohdaten nach debug/ schreiben")
    ap.add_argument("--only", nargs="*", help="Nur diese Firmen")
    ap.add_argument("--list-only", action="store_true", help="Nur Stellenlisten lesen (Test), nichts speichern")
    ap.add_argument("--reclassify", action="store_true", help="Bereits bewertete Stellen neu bewerten")
    ap.add_argument("--recheck-rejected", action="store_true",
                    help="Nur bisher aussortierte Stellen neu bewerten (z. B. nach geänderten Regeln)")
    ap.add_argument("--dump-texts", action="store_true",
                    help="Anzeigentexte in data/texts.json.gz speichern (Prüfung und späteres Neu-Lesen ohne Abruf)")
    args = ap.parse_args()

    settings = load_settings()
    lcfg = load_yaml("laender.yaml")
    geo = Geo(lcfg)
    LAENDER_OUT.parent.mkdir(parents=True, exist_ok=True)
    LAENDER_OUT.write_text(json.dumps(build_laender(lcfg, settings), ensure_ascii=False, indent=1), encoding="utf-8")

    companies = load_companies(args.only)
    # Neu eingetragene Firmen zuerst, damit sie auch bei knappem Zeitbudget sicher abgerufen werden
    known = {f["name"] for f in previous_output().get("firmen", []) if f.get("aktiv") and f.get("ok")}
    companies.sort(key=lambda c: c["name"] in known)
    state = load_state()
    today = date.today().isoformat()
    http = Http()
    browser = Browser()
    print(f"Firmen ({len(companies)}): {', '.join(c['name'] for c in companies)}")
    texts = load_text_cache()
    print(f"Gespeicherte Anzeigentexte: {len(texts)}")

    vorab = Vorabruf(companies, settings, int(os.environ.get("RUN_THREADS", "10")))
    company_status, active_urls = [], set()
    t_start = time.time()
    budget = float(os.environ.get("RUN_BUDGET_MIN", "200")) * 60  # Workflow-Limit 240 min: Ergebnis vorher sichern
    for comp in companies:
        name = comp["name"]
        st = {"name": name, "ok": True, "found": 0, "note": "", "zahlen": {}}
        if time.time() - t_start > budget:
            # Zeitbudget erschöpft: Firma auslassen, gespeicherte Stellen bleiben (wie bei einem Abruffehler)
            st.update(ok=False, note="Zeitbudget des Laufs erreicht, nächster Lauf holt die Firma nach", seconds=0)
            company_status.append(st)
            print(f"\n== {name} == übersprungen (Zeitbudget)")
            continue
        dbg: dict = {"decisions": []} if args.debug else {}
        t0 = time.time()
        if browser.ctx:  # Seiten der vorigen Firma schließen (Speicher)
            for pg in [p for p in browser.ctx.pages if "myworkday" not in p.url]:
                pg.close()
        print(f"\n== {name} ==")
        if comp.get("ats") == "beobachten":  # Firma ohne Stellenliste: Karriereseite auf neue Stellenlinks prüfen
            from .watch import watch_company
            st = watch_company(comp, http, state)
            st["seconds"] = round(time.time() - t0)
            company_status.append(st)
            continue
        try:
            raw, page, hstats, fehler, teile = [], None, None, [], []
            alle_q = quellen(comp)
            gesehen: set[str] = set()
            for qi, q in enumerate(alle_q):
                q["_browser"] = browser  # Workday u. a.: Rückfall auf den Browser, wenn der Server-Abruf gesperrt ist
                q_ats = ats_von(q)
                try:
                    if q_ats == "browser":
                        from .detail import fetch_detail
                        from .harvest import LAST_STATS, harvest
                        page = page or browser.page()
                        teil = harvest(page, q, dbg if args.debug else None)
                        for r in teil:
                            r["locations"] = [x for x in (r.get("location"), r.get("card", "")[:300]) if x]
                            if q.get("land_url"):  # Land steht in der Stellenadresse, z. B. oaklins.com/at/en/career/…
                                m = re.search(q["land_url"], r["url"])
                                if m:
                                    r["country_hints"] = [m.group(1).upper()]
                        q_adapter = None
                        if qi == 0:
                            hstats = dict(LAST_STATS)
                    else:
                        teil, q_adapter = vorab.holen(name, qi) or collect_http(q, http, settings)
                except Exception as e:  # noqa: BLE001
                    if len(alle_q) == 1:
                        raise
                    fehler.append(e)
                    print(f"  ! Quelle {q.get('land') or q.get('url') or q.get('list_url')}: {e!r}"[:300])
                    continue
                teile.append((q.get("land") or ("Hauptportal" if qi == 0 else q_ats), len(teil)))
                for r in teil:
                    if r["url"] not in gesehen:
                        gesehen.add(r["url"])
                        r["_q"], r["_ats"], r["_adapter"] = q, q_ats, q_adapter
                        raw.append(r)
            if fehler and len(fehler) == len(alle_q):
                raise fehler[0]
            if fehler:  # Rest zählt, gespeicherte Stellen der ausgefallenen Quelle bleiben vorerst stehen
                st["teilfehler"] = True
                st["note"] = f"{len(fehler)} von {len(alle_q)} Länderportalen derzeit nicht erreichbar"
            if len(alle_q) > 1:
                print("  Quellen: " + ", ".join(f"{n} {z}" for n, z in teile))
            ats = ats_von(comp)
            st["found"] = len(raw)
            cands = [r for r in raw if r.get("title") and (title_is_internship(r["title"], settings) or
                     (r.get("intern") and not any(p.search(r["title"]) for p in settings["_exclude"])))]
            print(f"  {len(raw)} Stellen gefunden, {len(cands)} davon Praktika (Titel)")
            # Grober Ortsfilter auf Listenebene: eindeutig fremde Orte gleich raus
            pre = []
            for c in cands:
                orte, status = geo.resolve(c.get("locations") or [], c.get("country_hints"))
                if status == "fremd" and c["_ats"] not in ("browser", "avature"):  # dort ist der Ort nur Kartentext
                    continue
                pre.append(c)
            print(f"  {len(pre)} nach Ortsfilter (Liste)")
            st["zahlen"] = {"gefunden": len(raw), "praktika": len(cands), "ort_ok": len(pre)}
            st["warnungen"] = search_warnings(comp, ats, st["zahlen"], hstats)
            for h in st["warnungen"]:
                print(f"  ⚠ {h}")
            if args.list_only:
                for c in pre[:8]:
                    print(f"    · {c['title'][:70]} | {'; '.join(c.get('locations') or [])[:60]}")
                pre = []

            n_detail, added = 0, 0
            for c in pre:
                url = c["url"]
                q, adapter = c["_q"], c["_adapter"]  # Quelle, aus der die Stelle stammt
                if url in state["jobs"] and not args.reclassify and not needs_reread(state["jobs"][url], url in texts):
                    state["jobs"][url]["last_seen"] = today
                    if c["_ats"] == "browser":  # gespeicherte Titel nachträglich von Kartentext befreien
                        state["jobs"][url]["title"] = better_title(state["jobs"][url]["title"], c.get("title", ""), url)
                    active_urls.add(url)
                    continue
                if url in state["rejected"] and not (args.reclassify or args.recheck_rejected):
                    state["rejected"][url] = today
                    continue
                if n_detail >= MAX_DETAILS_PER_COMPANY:
                    if url in state["jobs"]:  # gespeicherte Stelle behalten, nur nicht neu lesen
                        state["jobs"][url]["last_seen"] = today
                        active_urls.add(url)
                    else:
                        st["note"] = "Limit für Detailseiten erreicht"
                    continue
                cached = texts.get(url) if url in state["jobs"] else None
                if not c.get("text") and cached and len(cached.get("x") or "") >= 200:
                    # gespeicherte Stelle neu lesen: Text aus dem Zwischenspeicher, kein erneuter Abruf nötig
                    c["text"] = cached["x"]
                    c["extra"] = " ".join(x for x in (c.get("extra"), cached.get("e")) if x)
                    c["locations"] = c.get("locations") or cached.get("l") or []
                    c["modell"] = c.get("modell") or cached.get("m")
                if not c.get("text"):
                    n_detail += 1
                    try:
                        if adapter is None:
                            d = fetch_detail(page, url, fast=q.get("detail_fast", False))
                            d["locations"] = [d.get("location")] if d.get("location") else []
                        elif hasattr(adapter, "detail"):
                            d = adapter.detail(http, {**q, "url": c.get("_src") or q.get("url")}, c)
                        else:
                            d = {}
                    except Exception as e:  # noqa: BLE001
                        print(f"  ! Detailseite fehlgeschlagen: {url} ({e.__class__.__name__})")
                        if url in state["jobs"]:  # gespeicherte Stelle bleibt
                            state["jobs"][url].update(last_seen=today, rv=EXTRACT_VERSION)
                            active_urls.add(url)
                        continue
                    c["text"] = d.get("text", "")
                    if d.get("locations"):  # Detailseite ist genauer als die Liste
                        c["locations"] = list(d["locations"])
                    c["country_hints"] = c.get("country_hints") or d.get("country_hints") or []
                    c["posted"] = c.get("posted") or d.get("posted")
                    et = d.get("employment_type")  # JSON-LD: FULL_TIME, PART_TIME, INTERN ...
                    et = " ".join(et) if isinstance(et, list) else (et or "")
                    c["extra"] = " ".join(x for x in (c.get("extra"), d.get("extra"), et) if x)
                    c["modell"] = c.get("modell") or d.get("modell")
                entry, why = evaluate(c, q, geo, settings)
                if c.get("text") and (args.dump_texts or url in texts):
                    texts[url] = {"t": c["title"], "x": (c.get("text") or "")[:15000], "e": c.get("extra") or "",
                                  "l": c.get("locations") or [], "m": c.get("modell") or "", "p": c.get("posted") or ""}
                old = state["jobs"].get(url)
                if old and not args.reclassify:  # Neu-Lesen einer gespeicherten Stelle: nie entfernen
                    old["rv"] = EXTRACT_VERSION
                    old["last_seen"] = today
                    active_urls.add(url)
                    if entry and len(c.get("text") or "") >= 200:
                        # voller Anzeigentext gelesen: neue Werte ersetzen die alten (korrigiert Fehllesungen);
                        # nur der Ort bleibt, wenn er jetzt nicht erkannt wird
                        for k in FIELDS:
                            if k == "orte" and not entry.get(k):
                                continue
                            if k == "posted" and not entry.get(k):
                                continue
                            old[k] = entry[k]
                        old["tl"] = entry["tl"]
                        old["fachbereich"] = entry["fachbereich"]  # verbesserte Zuordnung übernehmen
                    elif entry:
                        for k in FIELDS:
                            if entry.get(k) not in (None, "", [], KA) and old.get(k) in (None, "", [], KA):
                                old[k] = entry[k]
                    continue
                if args.debug:
                    dbg["decisions"].append({"url": url, "title": c["title"], "locations": c.get("locations"),
                                             "ergebnis": why, "text_start": (c.get("text") or "")[:600]})
                if not entry:
                    state["rejected"][url] = today
                    print(f"  – {c['title'][:70]} ({why})")
                    continue
                old = state["jobs"].get(url, {})
                entry["first_seen"] = old.get("first_seen", today)
                # genauer Zeitpunkt der ersten Erfassung (für „Letzte 24/48 Stunden“ auf der Seite)
                ts = old.get("first_seen_ts") if old else datetime.now(timezone.utc).isoformat(timespec="minutes")
                if ts:
                    entry["first_seen_ts"] = ts
                entry["last_seen"] = today
                entry["rv"] = EXTRACT_VERSION
                state["jobs"][url] = entry
                active_urls.add(url)
                added += 1
                print(f"  + {c['title'][:70]} [{', '.join(o['stadt'] + ' ' + o['land'] for o in entry['orte']) or 'Ort unbekannt'}; "
                      f"{entry['fachbereich']}; {entry['dauer']}; {entry['stunden']}; Start {entry['start']}]")
            if st["found"] == 0 and not comp.get("may_be_empty") and not comp.get("_retry"):
                comp["_retry"] = True  # leere Liste ist oft ein Ladeproblem: am Ende des Laufs noch einmal versuchen
                companies.append(comp)
                print("  ! keine Stellen – neuer Versuch am Ende des Laufs")
                continue
            if st["found"] == 0 and not comp.get("may_be_empty"):
                st["ok"] = False
                st["note"] = "Keine Stellen gefunden (Seite oder Schnittstelle evtl. geändert)"
        except Exception as e:  # noqa: BLE001
            transient = re.search(r"Timeout|ConnectionError|NameResolution|ERR_HTTP2|ERR_CONNECTION|net::|HTTP 5\d\d",
                                  f"{e.__class__.__name__} {e}")
            if (e.__class__.__name__ == "WorkdayBlocked" or transient) and not comp.get("_retry"):
                # Die Sicherheitsprüfung kommt nicht bei jedem Abruf: am Ende des Laufs noch einmal versuchen
                comp["_retry"] = True
                companies.append(comp)
                print(f"  ! {e} – neuer Versuch am Ende des Laufs")
                continue
            st["ok"] = False
            st["note"] = str(e) if e.__class__.__name__ == "WorkdayBlocked" else f"Fehler: {e.__class__.__name__}"
            tb = traceback.extract_tb(e.__traceback__)[-1]
            print(f"  ! Fehler bei {name}: {e!r} ({tb.filename.rsplit('/', 1)[-1]}:{tb.lineno} {tb.line})")
            if args.debug:
                dbg["error"] = traceback.format_exc()
        st["seconds"] = round(time.time() - t0)
        company_status.append(st)
        if args.debug:
            d = DEBUG_DIR / slug(name)
            d.mkdir(parents=True, exist_ok=True)
            (d / "decisions.json").write_text(json.dumps(dbg, ensure_ascii=False, indent=1, default=str)[:5_000_000],
                                              encoding="utf-8")
    browser.close()
    vorab.ende()

    def print_warnings():
        flagged = [s for s in company_status if s.get("warnungen")]
        if flagged:
            print(f"\nHinweise: bei {len(flagged)} Firma(en) fehlen evtl. Praktika (Konfiguration prüfen):")
            for s in flagged:
                print(f"  ⚠ {s['name']}: {'; '.join(s['warnungen'])}")

    if args.list_only:
        for s in company_status:
            print(f"  {'OK ' if s['ok'] else 'ERR'} {s['name']}: {s['zahlen']} {s['seconds']}s {s['note']}")
        print_warnings()
        return 0

    # Firmen mit Fehler: alte Stellen einen Lauf lang behalten
    by_name = {c["name"]: c for c in companies}
    failed = {n for s in company_status if not s["ok"] or s.get("teilfehler") for n in names_of(by_name[s["name"]])}
    for url, j in state["jobs"].items():
        # Bei Abruffehlern (z. B. Drosselung HTTP 429) Stellen bis zu KEEP_FAILED_RUNS Läufe behalten
        if j["company"] in failed and url not in active_urls and j.get("kept_runs", 0) < KEEP_FAILED_RUNS:
            j["kept_runs"] = j.get("kept_runs", 0) + 1
            active_urls.add(url)
    queried = {n for c in companies for n in names_of(c)}
    configured = {n for c in (load_yaml(companies_file()) or []) for n in names_of(c)}
    state["jobs"] = {u: j for u, j in state["jobs"].items()
                     if j["company"] in configured and (u in active_urls or j["company"] not in queried)}
    for j in state["jobs"].values():
        if j["company"] not in failed:
            j.pop("kept_runs", None)
    for j in state["jobs"].values():
        sanitize(j)
    if args.dump_texts or TEXT_CACHE.exists():
        save_text_cache(texts, set(state["jobs"]))
    cutoff = date.today().toordinal() - 60
    state["rejected"] = {u: d for u, d in state["rejected"].items() if date.fromisoformat(d).toordinal() >= cutoff}

    jobs_out = []
    for j in state["jobs"].values():
        jobs_out.append({
            "titel": j["title"], "firma": j["company"], "orte": j["orte"],
            "fachbereich": j["fachbereich"], "arbeitsmodell": j["arbeitsmodell"],
            "start": j["start"], "start_monat": j["start_monat"],
            "dauer": j["dauer"], "dauer_wochen": j["dauer_wochen"],
            "stunden": j["stunden"], "stunden_num": j["stunden_num"],
            "veroeffentlicht": posted_ok(j) or j["first_seen"], "datum_geschaetzt": not posted_ok(j),
            "erfasst": j.get("first_seen_ts"),
            "geprueft": (j.get("tl") or 0) >= 400,  # Anzeigentext vollständig gelesen: fehlende Angabe = nicht genannt
            "link": j["url"],
        })
    jobs_out.sort(key=lambda x: x["veroeffentlicht"], reverse=True)
    from .ortsuche import orte_nachbessern  # fehlende Städte: Rohangaben, Anzeigentext, Titel, sonst abgeleitet (≈)
    print("Orte nachgebessert:", dict(orte_nachbessern(jobs_out, texts, geo)))
    for j in [j for j in jobs_out if j.pop("_fremd", False)]:  # Ort laut Anzeige außerhalb des Suchgebiets
        jobs_out.remove(j)
        state["jobs"].pop(j["link"], None)
        state["rejected"][j["link"]] = date.today().isoformat()
    from .ableitung import ableiten  # fehlende Angaben ableiten (Firma, Land, übliche Regel), auf der Seite mit ≈ markiert
    ableiten(jobs_out)
    out = {
        "aktualisiert": datetime.now(timezone.utc).isoformat(timespec="minutes"),
        "firmen": all_companies(company_status, jobs_out, previous_output()),
        "stellen": jobs_out,
    }
    OUTPUT_FILE.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    STATE_FILE.write_text(json.dumps(state, ensure_ascii=False, indent=1, sort_keys=True), encoding="utf-8")

    print(f"\nFertig: {len(jobs_out)} Praktika online.")
    for s in company_status:
        print(f"  {'OK ' if s['ok'] else 'ERR'} {s['name']}: {s['zahlen']} {s['seconds']}s {s['note']}")
    print_warnings()
    return 0


if __name__ == "__main__":
    sys.exit(main())
