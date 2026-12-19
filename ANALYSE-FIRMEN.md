# Analyse: Firmen ohne Stellen (Stand 19.12.2026)

**Ergebnis nach dem Volllauf am 19.12. früh:** 1.716 Praktika online (vorher 1.338). Alle aktiven Firmen
werden technisch abgerufen; Fehler gab es nur noch bei 5 Firmen mit vorübergehenden Netzwerkproblemen
(AXA, Booking.com, Reckitt, Panasonic, Horváth ohne offene Stellen). Für solche Fälle gibt es jetzt einen
zweiten Versuch am Ende des Laufs. Die übrigen Firmen mit 0 Stellen liefern Stellen, aber derzeit kein
passendes BWL-Praktikum im Suchgebiet (Abschnitt 5).

Ausgangslage: Von 205 Firmen auf der Seite zeigten 127 keine einzige Stelle. Jede Firma wurde einzeln
geprüft (Diagnose-Workflow im echten Browser vom GitHub-Server aus). Die Ursachen lassen sich in wenige
Gruppen einteilen; je Gruppe gibt es eine Lösung im Scraper oder in `config/companies.yaml`.

## 1. Workday sperrt den GitHub-Server (größte Gruppe)

**Ursache:** Seit 16.11.2026 antwortet `<firma>.wdN.myworkdayjobs.com` Abrufen vom GitHub-Server mit
HTTP 429, teils mit einer Cloudflare-Sicherheitsprüfung, auch im echten Browser.

**Lösung:** Dieselbe Workday-Schnittstelle ist unter `wdN.myworkdaysite.com/wday/cxs/<firma>/<site>/…`
erreichbar und antwortet normal. Der Workday-Adapter fragt jetzt automatisch dort ab (Links zu den Stellen
bleiben unverändert). Rückfall: anderer Server, dann Browser, dann zweiter Versuch am Ende des Laufs.

Betroffen und repariert: NVIDIA, Samsung, LEGO, Renault, Shell, Unilever, AstraZeneca, Barclays,
Commonwealth Bank, Sony, UNHCR, WFP, Repsol, Santander, BBVA, Acciona, Equinor, Airbus, Telstra, DBS,
Rakuten, Sky, Bayer (neu über Workday), Maersk (neu), Iberdrola (neu, vorher deaktiviert), Accenture,
Kearney, Oliver Wyman, Horváth. Roche und Philips laufen jetzt über ihre Phenom-Karriereseiten.

Amadeus (wd502): myworkdaysite liefert dort Serverfehler, der direkte Abruf klappte im Volllauf (16 Praktika).

## 2. Adapter oder Adresse veraltet

| Firma | Ursache | Lösung |
|---|---|---|
| Bayer | talent.bayer.com (Eightfold) abgeschaltet | Workday `bayer.wd103` |
| Vestas | Link-Muster passte nicht mehr (kein `/` am Ende) | SuccessFactors-Schnittstelle |
| IFAW | UKG-Stellenbörse baut Links erst per Skript | neuer Adapter `ultipro` |
| Coles | Phenom-Schnittstelle liefert leere Liste | Rückfall: eingebettete Suchdaten im HTML |
| Greenpeace UK | Personio-Konto gelöscht | Recruitee-Widget der Website (`api_url`) |
| Munich Re / ERGO | Such-Schnittstelle ignoriert Suchbegriffe (nur 15 neueste) | Suchseiten `?k=…&p=…` als HTML (`html_search`) |
| Globant | eigene Schnittstelle ohne Stellenlinks | neuer Adapter `globant` (Link = Suche nach Titel) |
| Capgemini, Globant | Konfiguration ohne `url` → Absturz | `career_url` als Ersatz |
| Radancy allgemein | blätterte nicht weiter, wenn die Seite 15 statt 100 Treffer liefert | blättern, solange neue Stellen kommen |

## 2b. Noch offen nach dem Volllauf

- AXA: careers.axa.com nimmt seit 19.12. vom GitHub-Server keine Verbindung an (Timeout, auch die
  Schnittstelle). Gespeicherte Stellen bleiben 4 Läufe sichtbar; bleibt die Sperre, bitte als gesperrt markieren.
- Booking.com: jobs.booking.com war in zwei Läufen per DNS nicht auflösbar, die Karriereseite verlinkt aber
  weiter dorthin. Vermutlich vorübergehend.
- Reckitt, Panasonic: Seiten laden, zeigen aber derzeit keine passenden Stellen.

## 3. Firma hat aktuell keine offenen Stellen (kein Fehler)

Spotify (0 Stellen weltweit), Greenpeace International (0), Horváth (0), Reckitt (keine Treffer) → `may_be_empty: true`, erscheinen ohne Fehler.

## 4. Firma sperrt automatische Abrufe vom Server (nicht lösbar ohne Umgehung)

BNP Paribas, IHG, Inditex, Schneider Electric (Akamai „Access Denied“), LVMH, KAS (Firewall),
WWF International (403), ASB Bank, FC Bayern, Bain (Cloudflare), McKinsey, Arthur D. Little,
Alvarez & Marsal, Staufen. Geprüft wurde jeweils, ob die Stellen über ein offenes Bewerbersystem
(Workday, Greenhouse, SmartRecruiters, Personio) erreichbar sind; bei Iberdrola klappte das.
Sicherheitsprüfungen werden bewusst nicht umgangen. Diese Firmen bleiben in der Liste, mit Grund
(`hinweis:` in companies.yaml).

Ohne öffentliche Stellenliste: INA, Aktion gegen den Hunger, Cencosud, Natura &Co, Foodstuffs.
Beobachtet (Karriereseite wird auf neue Links geprüft): Bulgarian Energy Holding, HEP, Generali,
Wesfarmers, Fairtrade, FC Barcelona, Real Madrid, Falabella, Petrobras.

## 5. Stellen gefunden, aber kein passendes Praktikum

Viele Firmen liefern Stellen, aber derzeit kein BWL-Praktikum im Suchgebiet (z. B. Gastronomie,
Fußballclubs, viele NGOs, Adyen, Bolt, Canva, Xero, Nubank). Das ist kein Abruffehler.

## 6. Datenqualität („k. A.“-Felder)

- Gespeicherte Stellen mit vielen fehlenden Angaben werden einmal neu gelesen (`EXTRACT_VERSION`);
  dabei werden nur Lücken gefüllt, nie Stellen entfernt.
- Neu erkannt: Zeiträume („von März bis August“, „01.03.–31.08.“), Start „03/2027“, Quartale,
  „flexibel“, weitere Arbeitsmodell-Formulierungen, Ort aus „Standort: …“ im Anzeigentext,
  Arbeitsmodell aus Workday (`remoteType`), Vollzeit/Teilzeit aus SmartRecruiters.
- Mercedes-Benz: Die Such-Schnittstelle liefert keinen Beschreibungstext; Start und Vollzeit kommen jetzt
  aus Zusatzfeldern bzw. der Detailseite. Eine Dauer steht in den Anzeigen meist nicht.
- Anteil „k. A.“ (vorher → nachher): Ort 16 % → 12 %, Start 57 % → 50 %, Stunden 61 % → 45 %,
  Arbeitsmodell 62 % → 57 %, Dauer 42 % → 41 %. Viele Anzeigen nennen diese Angaben schlicht nicht.
- Korrekturen: Wochenangaben unter 4 Wochen sind keine Praktikumsdauer („1 Wochen“ bei SAP),
  Veröffentlichungsdatum in der Zukunft wird nicht angezeigt.
