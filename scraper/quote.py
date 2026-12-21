"""Datenqualität der veröffentlichten Stellen: Anteil fehlender Angaben je Feld und auffällige Werte.

Aufruf:  python -m scraper.quote            (liest docs/data/jobs.json)
"k. A." = Angabe unbekannt (Anzeigentext nicht vollständig gelesen),
"nicht genannt" = Anzeige vollständig gelesen, die Angabe steht nicht drin.
"""
from __future__ import annotations

import json
from collections import Counter
from datetime import date

from .common import KA, OUTPUT_FILE

FELDER = ("start", "dauer", "stunden", "arbeitsmodell")


def main() -> int:
    data = json.loads(OUTPUT_FILE.read_text(encoding="utf-8"))
    jobs = data["stellen"]
    n = len(jobs) or 1
    print(f"{len(jobs)} Stellen, {len(data['firmen'])} Firmen")
    print(f"{'Feld':14} {'k. A.':>8} {'nicht genannt':>14} {'befüllt':>8}")
    for f in FELDER:
        miss = [j for j in jobs if j.get(f) in (None, "", KA)]
        ng = sum(1 for j in miss if j.get("geprueft"))
        ka = len(miss) - ng
        print(f"{f:14} {100 * ka / n:7.1f}% {100 * ng / n:13.1f}% {100 * (n - len(miss)) / n:7.1f}%")
    print("\nNach Ableitung (Firma / Land / übliche Regel, auf der Seite mit ≈ markiert):")
    print(f"{'Feld':14} {'Anzeige':>8} {'Firma':>7} {'Land':>7} {'üblich':>7} {'offen':>7}")
    for f in FELDER:
        src = Counter("anzeige" if j.get(f) not in (None, "", KA) else
                      (j.get("abgeleitet") or {}).get(f, {}).get("quelle", "offen") for j in jobs)
        print(f"{f:14} " + " ".join(f"{100 * src[q] / n:{w}.1f}%" for q, w in
                                     (("anzeige", 7), ("firma", 6), ("land", 6), ("üblich", 6), ("offen", 6))))
    ohne = [j for j in jobs if not j["orte"] or all(o.get("stadt") in (None, KA, "Remote") for o in j["orte"])]
    abg = Counter((j.get("abgeleitet") or {}).get("ort", {}).get("quelle", "offen") for j in ohne)
    print(f"{'Stadt':14} {100 * (n - len(ohne)) / n:7.1f}% " + " ".join(
        f"{100 * abg[q] / n:6.1f}%" for q in ("firma",)) + f"        " +
        f"(im Text erwähnt {100 * abg['text'] / n:.1f}%, offen {100 * abg['offen'] / n:.1f}%)")
    # Auffälligkeiten
    ym = date.today().strftime("%Y-%m")
    vorbei = [j for j in jobs if j.get("start_monat") and j["start"] != "ab sofort" and j["start_monat"] < ym]
    print(f"\nStart laut Anzeige bereits vorbei: {len(vorbei)}")
    weit = [j for j in jobs if j.get("start_monat") and j["start_monat"] > f"{date.today().year + 2}"]
    print(f"Start mehr als ein Jahr voraus: {len(weit)}")
    lang = [j for j in jobs if (j.get("dauer_wochen") or 0) > 56]
    print(f"Dauer über 13 Monate: {len(lang)}")
    firmen = Counter(j["firma"] for j in jobs)
    leer = [f["name"] for f in data["firmen"] if f.get("aktiv") and not firmen.get(f["name"])]
    print(f"Aktive Firmen ohne Praktikum: {len(leer)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
