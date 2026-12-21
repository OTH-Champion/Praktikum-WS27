"""Fehlende Städte nachtragen (nach dem Lauf, vor der Ableitung der übrigen Felder).

Stufen, erste passende gewinnt:
1. Rohe Ortsangaben gemeinsam lesen: ["Ditzingen", "Germany"] -> Ditzingen, DE (vorher getrennt: nur Land)
2. Ausdrückliche Ortsangabe im Anzeigentext ("Standort: Stuttgart", "Location: Madrid")
3. Stadt im Titel ("Praktikum Vertrieb Hamburg")
   -> 1 bis 3 stehen in der Anzeige und werden als normaler Ort übernommen.
4. Stadt im Anzeigentext erwähnt (bevorzugt ein bekannter Standort der Firma im selben Land)
5. Häufigster Standort der Firma im selben Land bzw. insgesamt
   -> 4 und 5 sind Ableitungen: j["abgeleitet"]["ort"], auf der Seite mit ≈ markiert.
"""
from __future__ import annotations

import re
from collections import Counter, defaultdict

from .common import fold

KA = "k. A."
LABEL = re.compile(
    r"(?:^|\n|\s{2,}|\|)\s*(?:job\s+|work\s+|primary\s+)?(?:location|locations|standort|standorte|einsatzort|arbeitsort|"
    r"dienstort|ubicaci[oó]n|localizaci[oó]n|lieu(?: de travail)?|localisation|sede(?: di lavoro)?|locatie|werklocatie|"
    r"city|stadt|ville|ciudad|lokalizacja|miejsce pracy)\s*[:：]\s*([^\n|;•]{2,80})", re.I)


_WELT: dict | None = None
_KEIN_ORT = {"central", "north", "south", "east", "west", "global", "remote", "home", "new", "san", "santa", "saint",
             "city", "industrial", "intern", "internship", "praktikum", "student", "summer", "graduate", "trainee",
             "working", "werkstudent", "junior", "senior", "data", "sales", "marketing", "finance", "hr", "it"}


def _f(x: str) -> str:
    return fold(x).replace("ł", "l").replace("ø", "o").replace("æ", "ae").replace("ß", "ss").replace("đ", "d")


def welt() -> dict:
    """Weltweite Städteliste (GeoNames, ab 15.000 Einwohnern): Name -> (Land, Einwohner, Anzeigename)."""
    global _WELT
    if _WELT is None:
        _WELT = {}
        try:
            import geonamescache
            staedte = geonamescache.GeonamesCache(min_city_population=15000).get_cities().values()
            # erst Hauptnamen (größte Stadt gewinnt), dann Zweitnamen großer Städte nur für noch freie Namen
            # (sonst würde "Parma" als Zweitname von Perm gelesen)
            for zweit in (False, True):
                frei = set() if not zweit else None
                for v in staedte:
                    if zweit and v["population"] < 100000:
                        continue
                    for n in (v.get("alternatenames") or []) if zweit else [v["name"]]:
                        k = _f(n)
                        if len(k) < 4 or k in _KEIN_ORT or not re.fullmatch(r"[a-z .'-]+", k):
                            continue
                        if zweit:
                            if k in _WELT and _WELT[k][3] == "haupt":
                                continue
                        if k not in _WELT or _WELT[k][1] < v["population"]:
                            _WELT[k] = (v["countrycode"], v["population"], v["name"], "zweit" if zweit else "haupt")
        except Exception:  # Paket fehlt: Stufe entfällt
            pass
    return _WELT


def url_ort(link: str) -> tuple[str, str] | None:
    """Stadt am Anfang des Stellen-Slugs ("/job/Brasov-Intern-507075/", "/job/Puebla-Huejotzingo-…") -> (Name, Land)."""
    m = re.search(r"/job/([^/?#]+)", link or "") or re.search(r"/jobs/([^/?#]+)", link or "")
    if not m:
        return None
    from urllib.parse import unquote
    toks = [x for x in re.split(r"[-_+%20]+|\s", unquote(m.group(1))) if x]
    w = welt()
    for k in (3, 2, 1):
        if len(toks) >= k:
            kand = _f(" ".join(toks[:k]))
            if kand in w and not kand.isdigit():
                land, _, name, _ = w[kand]
                return name, land
    return None


def _hat_stadt(j: dict) -> bool:
    return any(o.get("stadt") not in (None, "", KA, "Remote") for o in j.get("orte") or [])


def _land(j: dict) -> str | None:
    laender = {o.get("land") for o in j.get("orte") or [] if o.get("land")}
    return laender.pop() if len(laender) == 1 else None


def _stadt_ok(r: dict | None, land: str | None) -> bool:
    return bool(r) and r.get("land") not in (None, "XX") and r.get("stadt") not in (None, "", KA, "Remote") \
        and (land is None or r["land"] == land) and len(r["stadt"]) <= 40


def orte_nachbessern(jobs: list[dict], texts: dict, geo) -> Counter:
    from .geo import plausibel
    stat = Counter()
    # Offensichtlich falsche Städte ("Praktikant Einkauf", "Intern") verwerfen, dann wie fehlend behandeln
    for j in jobs:
        for o in j.get("orte") or []:
            s = o.get("stadt")
            if s not in (None, "", KA, "Remote"):
                p = plausibel(s)
                if p != s:
                    o["stadt"] = p or KA
                    stat["bereinigt"] += 1
                    # Land aus demselben falschen Text ("IT-Projektmanagement" -> Italien) ist ebenso unsicher
                    if not p and re.search(r"(?<![A-Za-z])" + re.escape(o.get("land") or "##") + r"(?=-|\s|$)",
                                           (j.get("titel") or "") + " " + s):
                        o["drop"] = True
        if any(o.get("drop") for o in j.get("orte") or []):
            j["orte"] = [o for o in j["orte"] if not o.get("drop")]
        if len(j.get("orte") or []) > 1:  # doppelte Länder ohne Stadt entfernen
            konkret = {o["land"] for o in j["orte"] if o.get("stadt") not in (None, KA)}
            j["orte"] = [o for o in j["orte"] if o.get("stadt") not in (None, KA) or o["land"] not in konkret]
    # Bekannte Städte: aus allen Stellen (Stadt -> Land) plus Ortsliste der Länderdatei
    gaz: dict[str, str] = {}
    firma_orte: dict[str, Counter] = defaultdict(Counter)
    gesehen: Counter = Counter()
    for j in jobs:
        for o in j.get("orte") or []:
            s = o.get("stadt")
            if s not in (None, "", KA, "Remote") and o.get("land"):
                gesehen[(s, o["land"])] += 1
                firma_orte[j["firma"]][(s, o["land"])] += 1
    for (s, code), n in gesehen.items():
        if n >= 2 and plausibel(s) == s:
            gaz.setdefault(s, code)
    for disp, code in getattr(geo, "city_country", {}).items():
        gaz.setdefault(disp, code)
    # Nur Namen, die sicher als Stadt gelten (mind. 4 Zeichen, nicht gleichzeitig ein Ländername)
    laendernamen = {geo.name(c) for c in geo.laender}
    namen = sorted((n for n in gaz if len(n) >= 4 and n not in laendernamen), key=len, reverse=True)
    namen_re = re.compile(r"(?<![\w-])(" + "|".join(re.escape(n) for n in namen) + r")(?![\w-])") if namen else None

    for j in jobs:
        if _hat_stadt(j):
            continue
        land = _land(j)
        t = texts.get(j.get("link")) or {}
        roh_all = [p for x in (t.get("l") or []) if x for p in re.split(r"\s*[·|]\s*", x) if p.strip() and len(p) <= 80]
        if roh_all:
            o0, st0 = geo.resolve(roh_all, None)
            if land and o0 and all(o["land"] != land for o in o0):
                o0 = []
            if not o0 and (st0 == "fremd" or (not j.get("orte") and st0 == "teils fremd")):
                # Rohangabe eindeutig außerhalb des Suchgebiets (z. B. "Dallas · United States"): gehört nicht auf die Seite
                j["_fremd"] = True
                stat["fremd"] += 1
                continue
            roh_f = {x.strip().lower() for r in roh_all for x in re.split(r",", r)}
            # nur bekannte Städte oder ein eigenes Ortsfeld der Anzeige; GROSSGESCHRIEBENE Gebäudenamen (TAURUS) nicht
            o0 = [o for o in o0 if _stadt_ok(o, land) and (o["stadt"] in gaz or (
                o["stadt"].lower() in roh_f and not o["stadt"].isupper()))]
            if o0:
                j["orte"] = [{"stadt": o["stadt"], "land": o["land"]} for o in o0]
                stat["roh"] += 1
                continue
        # 1a) Erster Teil eines Ortsfelds als Stadt ("Knutsford, Radbroke Hall", "Kuala Lumpur, MYS", "Nice")
        treffer = None
        for x in roh_all:
            erst = re.sub(r"\(.*?\)", " ", x).split(",")[0].strip()
            if not erst or plausibel(erst) != erst:
                continue
            if erst in gaz and (land is None or gaz[erst] == land) and geo.laender.get(gaz[erst]):
                treffer = (erst, gaz[erst])
                break
            w = welt().get(_f(erst))
            if w and w[1] >= 50000:
                if w[0] in geo.laender and (land is None or w[0] == land):
                    r = geo.resolve_one(f"{erst}, {geo.name(w[0])}", w[0])
                    treffer = (r["stadt"] if _stadt_ok(r, w[0]) else w[2], w[0])
                    break
                if w[0] not in geo.laender and not j.get("orte"):
                    treffer = ("", "XX")
                    break
        if treffer and treffer[1] == "XX":
            j["_fremd"] = True
            stat["fremd"] += 1
            continue
        if treffer:
            j["orte"] = [{"stadt": treffer[0], "land": treffer[1]}]
            stat["roh"] += 1
            continue
        roh = [x for x in (t.get("l") or []) if x and len(x) <= 120]
        # 1) Rohangaben gemeinsam lesen
        if 2 <= len(roh) <= 4:
            r = geo.resolve_one(", ".join(roh), land)
            if _stadt_ok(r, land) and (r["stadt"] in gaz or r["stadt"].lower() in {x.strip().lower() for x in roh}):
                j["orte"] = [{"stadt": r["stadt"], "land": r["land"]}]
                stat["roh"] += 1
                continue
        # 1b) Stadt im Stellen-Link (Radancy, SuccessFactors: "/job/Nürnberg-Praktikum-…/")
        u = url_ort(j.get("link"))
        if u:
            name, code = u
            if code in geo.laender and (land is None or code == land):
                r = geo.resolve_one(f"{name}, {geo.name(code)}", code)
                stadt = r["stadt"] if _stadt_ok(r, code) else name
                j["orte"] = [{"stadt": stadt, "land": code}]
                stat["link"] += 1
                continue
            if code not in geo.laender and not j.get("orte"):
                j["_fremd"] = True  # Ort laut Link außerhalb des Suchgebiets (z. B. Puebla, Mexiko)
                stat["fremd"] += 1
                continue
        # 2) Ausdrückliche Ortsangabe im Text
        gefunden = None
        fremd_label = False
        for m in LABEL.finditer(t.get("x") or ""):
            wert = re.split(r"\s{2,}|\(|,\s*(?=[A-ZÄÖÜ][a-zäöü]+\s*(?:,|$))", m.group(1))[0]
            r0 = geo.resolve_one(m.group(1)[:80], None)
            if r0 and r0.get("land") == "XX":
                fremd_label = True  # z. B. "Location: Holland, Michigan, United States"
                continue
            r = geo.resolve_one(m.group(1)[:80], land) or geo.resolve_one(wert, land)
            if _stadt_ok(r, land) and r["stadt"] in gaz:
                gefunden = r
                break
        if fremd_label and not gefunden:
            j["_fremd"] = True
            stat["fremd"] += 1
            continue
        if gefunden:
            j["orte"] = [{"stadt": gefunden["stadt"], "land": gefunden["land"]}]
            stat["text_angabe"] += 1
            continue
        # 2b) Kopfzeilen der Anzeige ("Job-Code … / Porsche Leipzig GmbH / Leipzig / Vollzeit")
        kopf = [z.strip() for z in re.split(r"\n|\s/\s", (t.get("x") or "")[:500]) if z.strip()][:10]
        fo = firma_orte.get(j["firma"], Counter())
        haupt_land = (fo and Counter({c: n for (_, c), n in fo.items()}).most_common(1)[0][0]) or None
        gefunden = None
        for i, z in enumerate(kopf):
            if len(z) > 40 or plausibel(z) != z:
                continue
            if z in gaz and (land is None or gaz[z] == land):
                gefunden = {"stadt": z, "land": gaz[z]}
                break
            vorher = kopf[i - 1] if i else ""
            if re.search(r"\b(GmbH|AG|SE|KG|Ltd|S\.A\.|S\.p\.A\.|B\.V\.|N\.V\.|SAS|Inc)\b", vorher) and \
                    z.lower() in " ".join(roh).lower() and re.fullmatch(r"[A-ZÄÖÜ][\wäöüß.-]+(?:[ -][A-ZÄÖÜ][\wäöüß.-]+){0,2}", z):
                code = land or haupt_land
                if code and geo.laender.get(code):
                    gefunden = {"stadt": z, "land": code}
                    break
        if not gefunden:
            # Kopfzeilen über die Ortserkennung ("Genève", "Marketing – Toronto, ON", "…, Poznań")
            kurz = [z for z in kopf[:6] if len(z) <= 60]
            for z in kurz:
                for teil in [z] + re.split(r"\s[–-]\s|,\s(?=[A-ZÄÖÜŁŚŻ])", z)[1:]:
                    r = geo.resolve_one(teil, land)
                    alias = geo.city_alias.get(fold(teil.split(",")[0].strip()))
                    if _stadt_ok(r, land) and (r["stadt"] in gaz or (alias and alias == r["stadt"])):
                        gefunden = r
                        break
                    if r and r.get("land") == "XX" and not j.get("orte") and alias:
                        j["_fremd"] = True
                        break
                if gefunden or j.get("_fremd"):
                    break
        if j.get("_fremd"):
            stat["fremd"] += 1
            continue
        if gefunden:
            j["orte"] = [{"stadt": gefunden["stadt"], "land": gefunden["land"]}]
            stat["kopfzeile"] += 1
            continue
        # 3) Stadt im Titel
        if namen_re:
            treffer = [n for n in namen_re.findall(j.get("titel") or "") if land is None or gaz[n] == land]
            treffer = [n for n in treffer if geo.laender.get(gaz[n])]
            if treffer:
                j["orte"] = [{"stadt": treffer[0], "land": gaz[treffer[0]]}]
                stat["titel"] += 1
                continue
        # 4) Stadt im Anzeigentext erwähnt
        kand = None
        if namen_re:
            cnt = Counter(n for n in namen_re.findall((t.get("x") or "")[:15000])
                          if (land is None or gaz[n] == land) and geo.laender.get(gaz[n]))
            if cnt:
                bekannt = [n for n, _ in cnt.most_common() if (n, gaz[n]) in fo]
                kand = bekannt[0] if bekannt else cnt.most_common(1)[0][0]
        if kand:
            _abg(j, kand, gaz[kand], "text", f"In der Anzeige erwähnte Stadt ({kand}); der Einsatzort steht nicht ausdrücklich drin")
            stat["text_erwaehnt"] += 1
            continue
        # 5) Häufigster Standort der Firma
        im_land = [(k, n) for k, n in fo.most_common() if land is None or k[1] == land]
        gesamt = sum(n for _, n in im_land)
        # ohne bekanntes Land nur, wenn ein Standort klar überwiegt (sonst wäre es geraten)
        if im_land and (land is not None or im_land[0][1] >= 0.5 * gesamt):
            (stadt, code), n = im_land[0]
            _abg(j, stadt, code, "firma",
                 f"Die Anzeige nennt keine Stadt; häufigster Standort der Firma{' in diesem Land' if land else ''} "
                 f"({n} von {gesamt} Anzeigen)")
            stat["firma"] += 1
            continue
        stat["offen"] += 1
    return stat


def _abg(j: dict, stadt: str, land: str, quelle: str, info: str) -> None:
    j.setdefault("abgeleitet", {})["ort"] = {"wert": stadt, "stadt": stadt, "land": land, "quelle": quelle, "info": info}
