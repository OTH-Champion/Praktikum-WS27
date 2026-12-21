"""Abgeleitete Werte für Angaben, die eine Anzeige nicht nennt.

Reihenfolge (die erste Stufe, die greift, gewinnt):
  1. Firma:  dieselbe Firma nennt den Wert in den meisten ihrer Anzeigen (mind. 3 Anzeigen mit Angabe,
             mind. 60 % gleich; zuerst im selben Land, dann über alle Länder).
  2. Land:   nur Dauer und Arbeitszeit: Praktika im selben Land nennen den Wert überwiegend
             (mind. 10 Anzeigen, mind. 50 %).
  3. Üblich: allgemeine Regel, wenn die Anzeige nichts sagt (kein Termin = nach Absprache, keine
             Remote-/Hybrid-Erwähnung = vor Ort, Praktikum ohne Stundenangabe = Vollzeit,
             Sommerprogramme ≈ 10–12 Wochen).
Abgeleitete Werte stehen getrennt im Feld "abgeleitet" (Wert, Quelle, Begründung) und werden auf der
Seite mit "≈" markiert. Die Werte aus der Anzeige selbst bleiben unverändert; Filter auf Datum,
Wochen und Stunden nutzen nur Angaben aus der Anzeige.
"""
from __future__ import annotations

import re
from collections import Counter, defaultdict

from .common import KA

FELDER = ("start", "dauer", "stunden", "arbeitsmodell")
NAMEN = {"start": "Start", "dauer": "Dauer", "stunden": "Arbeitszeit", "arbeitsmodell": "Arbeitsmodell"}


def _missing(v) -> bool:
    return v in (None, "", KA)


def _land(j: dict) -> str:
    for o in j.get("orte") or []:
        if o.get("land"):
            return o["land"]
    return "?"


def _norm(feld: str, v: str) -> str | None:
    """Werte, die sich auf andere Anzeigen übertragen lassen (konkrete Starttermine nicht)."""
    if feld == "start":
        return v if v in ("flexibel", "ab sofort") else None
    if feld == "stunden" and re.match(r"\d", v):
        m = re.match(r"(\d+(?:[.,]\d)?)\s*Std", v)  # nur Einzelwerte, keine Spannen wie "20–40 Std."
        return "Vollzeit" if m and float(m.group(1).replace(",", ".")) >= 35 else None
    return v


def _mehrheit(werte: list[str], n_min: int, anteil: float) -> tuple[str, int, int] | None:
    if len(werte) < n_min:
        return None
    w, c = Counter(werte).most_common(1)[0]
    return (w, c, len(werte)) if c / len(werte) >= anteil else None


def _sommer(j: dict) -> bool:
    return bool(re.search(r"summer|sommer|verano|été|estate", f"{j.get('titel', '')} {j.get('start', '')}", re.I))


def ableiten(jobs: list[dict]) -> dict:
    """Ergänzt j["abgeleitet"] für fehlende Angaben. Gibt Zähler je Feld und Quelle zurück."""
    firma_land, firma, land = defaultdict(list), defaultdict(list), defaultdict(list)
    for j in jobs:
        for f in FELDER:
            v = j.get(f)
            if _missing(v):
                continue
            n = _norm(f, v)
            if n:
                firma_land[(f, j["firma"], _land(j))].append(n)
                firma[(f, j["firma"])].append(n)
                if f != "start":
                    land[(f, _land(j))].append(n)
    stats = Counter()
    for j in jobs:
        abg = {}
        for f in FELDER:
            if not _missing(j.get(f)):
                stats[(f, "anzeige")] += 1
                continue
            res = None
            m = _mehrheit(firma_land[(f, j["firma"], _land(j))], 3, 0.6) or _mehrheit(firma[(f, j["firma"])], 3, 0.6)
            if m:
                res = {"wert": m[0], "quelle": "firma",
                       "info": f"Nicht in der Anzeige. {j['firma']} nennt in {m[1]} von {m[2]} Anzeigen mit Angabe: {m[0]}."}
            if not res and f == "dauer" and _sommer(j):
                res = {"wert": "10–12 Wochen", "quelle": "üblich",
                       "info": "Nicht in der Anzeige. Sommerpraktika (Summer Internships) dauern üblicherweise 10 bis 12 Wochen."}
            if not res and f in ("dauer", "stunden"):  # Arbeitsmodell nicht nach Land: Anzeigen nennen eher "hybrid" als "vor Ort"
                m = _mehrheit(land[(f, _land(j))], 10, 0.5)
                if m:
                    res = {"wert": m[0], "quelle": "land",
                           "info": f"Nicht in der Anzeige. {m[1]} von {m[2]} Praktika in diesem Land mit Angabe nennen: {m[0]}."}
            if not res:
                res = {
                    "start": {"wert": "nach Absprache", "info": "Die Anzeige nennt keinen Termin; der Beginn wird dann individuell vereinbart."},
                    "stunden": {"wert": "Vollzeit", "info": "Keine Stundenangabe; Praktika ohne Teilzeit-Hinweis sind üblicherweise Vollzeit."},
                    "arbeitsmodell": {"wert": "Präsenz", "info": "Die Anzeige erwähnt weder Homeoffice noch Remote-Arbeit; üblicherweise vor Ort."},
                    "dauer": {"wert": "3–6 Monate", "info": "Keine Dauer genannt; die meisten Praktika dauern 3 bis 6 Monate."},
                }[f] | {"quelle": "üblich"}
            abg[f] = res
            stats[(f, res["quelle"])] += 1
        ort = (j.get("abgeleitet") or {}).get("ort")  # Ort aus scraper/ortsuche.py behalten
        if ort:
            abg["ort"] = ort
        if abg:
            j["abgeleitet"] = abg
        else:
            j.pop("abgeleitet", None)
    return stats
