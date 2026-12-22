# Praktikum WS27

Praktika für BWLer weltweit, mit Visa- und Förder-Infos. Die Seite sammelt Praktika (Internships, Prácticas) ausgewählter Unternehmen in Europa (EU, EWR, Schweiz, UK), in südamerikanischen Wirtschaftszentren, in Australien & Neuseeland und in Asiens großen Wirtschaftszentren. Sie aktualisiert sich zweimal täglich automatisch, um 5 und um 17 Uhr deutscher Zeit.

## So funktioniert es

1. Der GitHub-Workflow (`.github/workflows/update.yml`) startet täglich um 5:00 und 17:00 Uhr (Europe/Berlin) und zusätzlich, sobald sich etwas in `config/` oder `scraper/` ändert.
2. Für jede Firma aus `config/companies.yaml` wird die Stellenliste abgerufen. Bei bekannten Bewerbermanagement-Systemen (Workday, SuccessFactors, SmartRecruiters, Greenhouse, Lever, Ashby, Personio, Recruitee, Eightfold, Phenom, Avature, Softgarden, BrassRing, RSS-/Atom-Feeds, dazu eigene Lösungen von BMW, Audi, PUMA, Jungheinrich, Tencent) läuft das über deren Schnittstelle: schnell und mit sauberen Orts- und Datumsangaben. Diese Listen werden zu Beginn gleichzeitig gelesen (höchstens zwei Abrufe je Server), das spart Laufzeit. Alle anderen Seiten öffnet ein echter Browser (`ats: browser`). Workday-Stellenbörsen werden über `wdN.myworkdaysite.com` abgefragt, weil `myworkdayjobs.com` Abrufe vom GitHub-Server seit November 2026 sperrt (HTTP 429 bzw. Sicherheitsprüfung).
3. Es bleiben nur Praktika übrig (Werkstudent, Trainee, Einstiegsstellen und Abschlussarbeiten fliegen raus).
4. Ortsfilter: Länder und Städte aus `config/laender.yaml`. In Asien und Südamerika zählen nur die dort eingetragenen Städte.
5. Sprachfilter: nur Anzeigen auf Deutsch, Englisch oder Spanisch (`config/settings.yaml`).
6. Stichwort-Regeln entscheiden über den BWL-Bezug und lesen Gesamtdauer, Wochenstunden, Start und Arbeitsmodell aus der Anzeige.
7. Das Ergebnis landet in `docs/data/jobs.json`, die Länderinfos in `docs/data/laender.json`. Die Website in `docs/` zeigt beides an (GitHub Pages).

Fehlende Angaben werden nach dem Lauf ergänzt und auf der Seite mit ≈ (kursiv, Begründung beim Darüberfahren) markiert, damit klar bleibt, was in der Anzeige steht und was abgeleitet ist:

- `scraper/ortsuche.py` (Ort): zuerst Angaben, die in der Anzeige stehen (Ortsfelder gemeinsam gelesen, Kopfzeilen wie „Porsche Leipzig GmbH / Leipzig“, „Standort:“-Felder, Stadt im Stellen-Link wie `/job/Nürnberg-Praktikum-…`, dafür eine weltweite Städteliste von GeoNames). Liegt der Ort laut Anzeige außerhalb des Suchgebiets (z. B. „Holland, Michigan, USA“), fliegt die Stelle raus. Erst danach ≈: in der Anzeige erwähnte Stadt oder häufigster Standort der Firma.
- `scraper/ableitung.py` (Start, Dauer, Wochenstunden, Arbeitsmodell): andere Anzeigen derselben Firma, sonst das, was Praktika im selben Land überwiegend nennen, sonst eine übliche Regel (kein Termin = nach Absprache, kein Homeoffice erwähnt = Präsenz, Vollzeit, 3–6 Monate).

Die Filter für Start, Dauer und Stunden nutzen nur Angaben aus der Anzeige. `python -m scraper.quote` zeigt die Anteile je Quelle. Liegt ein Starttermin laut Anzeige schon in der Vergangenheit, steht ein Hinweis darunter.

Bereits bewertete Stellen werden nicht erneut bewertet. Ausnahme: Werden die Lese-Regeln verbessert (`EXTRACT_VERSION` in `scraper/run.py`), liest der nächste Lauf gespeicherte Stellen mit vielen fehlenden Angaben einmal neu und ergänzt nur die Lücken. Stellen, die auf der Karriereseite verschwinden, verschwinden auch hier.

## Einmalig einrichten

*Settings → Pages → Build and deployment*: Source „Deploy from a branch“, Branch `main`, Ordner `/docs`, „Save“. Die Seite ist danach unter `https://oth-champion.github.io/Praktikum-WS27/` erreichbar.

## Häufige Aufgaben

**Firma hinzufügen:** `config/companies.yaml` öffnen, Stift-Symbol, Eintrag ergänzen (Name, `ats`, `url`), „Commit changes“. Der Abruf startet danach automatisch.

**Länderportal ergänzen:** Hat eine Firma für ein Land eine eigene Stellenbörse, bekommt ihr Eintrag eine Liste `weitere_quellen` (je Portal `land`, `ats`, `url`, wahlweise `default_land`; Erklärung oben in `companies.yaml`). Ist eines der Portale gestört, bleiben dessen Stellen stehen und die Firmenliste nennt „x von y Länderportalen derzeit nicht erreichbar“.

**Länderabdeckung prüfen:** `python -m probe.laender.pruefen` (Hilfslauf „Länderprüfung“) sucht je Firma nach weiteren Länder- und Sprachportalen, die noch nicht gelesen werden. Firmennamen in `probe/laender/auftrag.txt` eintragen, Ergebnis in `probe/laender/out/`.

**Visa- oder Förderinfos ändern:** `config/laender.yaml`. Dort stehen auch die Hub-Städte und deutsche Städtenamen.

**Stichwörter, Sprachen, Fachbereiche:** `config/settings.yaml`.

**Update sofort starten:** Reiter *Actions* → *Praktika aktualisieren* → *Run workflow*.

**Neue Firmen testen, ohne die Seite zu ändern:** Einträge in `probe/neue_firmen.yaml` schreiben und committen. Der Hilfslauf „Neue Firmen testen“ liest dann nur diese Firmen vollständig und legt das Protokoll in `probe/neu_result.txt` ab (je Stelle: Ort, Fachbereich, Dauer, Stunden, Start). Bewerbersystem unbekannt? Karriereseite in `probe/firms.txt` eintragen (`Name|Adresse`), der Hilfslauf „ATS-Probe“ erkennt das System.

**Anzeigentexte zwischenspeichern:** Eine leere Datei `data/TEXTE_SPEICHERN` anlegen. Der nächste Lauf speichert alle gelesenen Anzeigentexte in `data/texts.json.gz` und löscht die Datei wieder. Nach geänderten Lese-Regeln (`EXTRACT_VERSION`) werden gespeicherte Stellen dann aus diesem Zwischenspeicher neu gelesen, ohne jede Anzeige erneut abzurufen.

**Fehlersuche:** Beim manuellen Start „debug“ anhaken. Dann steht im Ordner `debug/` für jede Firma, welche Stelle aus welchem Grund behalten oder aussortiert wurde.

## Lokal ausprobieren

```bash
pip install -r requirements.txt
python -m tests.test_offline          # prüft alle Adapter ohne Internet
python -m scraper.run --list-only --only SAP
```
