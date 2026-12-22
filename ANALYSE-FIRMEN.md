# Update 22.12.2026: Wunschfirmen und Länderportale aller Firmen

## Wunschfirmen

Neun der 19 genannten Firmen standen schon in der Liste (Raiffeisen Bank International, UniCredit, zeb, McKinsey, Horváth, Grant
Thornton, OMV, Johnson & Johnson, Bitpanda). Neu sind Erste Group, Raiffeisen Österreich (Landesbanken), BDO, MP Corporate Finance,
bank99, Oaklins, Oesterreichische Nationalbank, Finanzmarktaufsicht, Volksbank Wien, BAWAG und Worldline (mit PAYONE).
Bank Austria und PAYONE haben keine eigene Stellenbörse, sie werden als Tochterfirmen aus dem Konzernportal herausgelesen.

## Prüfung aller Länderportale

Der Hilfslauf „Länderprüfung“ (`probe/laender/pruefen.py`) hat bei allen aktiven Firmen gesucht: weitere Workday- und Oracle-Portale
derselben Firma, Sprachfassungen bei SuccessFactors und Personio, Länderpfade bei Phenom und Radancy, Links zu anderen
Stellenbörsen auf der Karriereseite sowie Listen, die nur aus einem Land stammen. Gefundene Lücken und ihre Ursachen:

- **Suchbegriff in der Adresse wirkungslos**, es kamen nur die neuesten Stellen: BMW, Siemens, UniCredit, Lenovo, TotalEnergies,
  Macquarie, Woolworths, Fonterra, Fletcher Building, Fresenius, Tencent, Deutsche Bahn, Hilti. Jetzt eigene Abrufe (u. a. Avature).
- **Nur ein Land gelesen:** KPMG, PwC, Deloitte, Grant Thornton, Forvis Mazars, Baker Tilly, adesso, Jungheinrich, DPD, Wavestone,
  Sodexo, JCDecaux, Mitsubishi Electric, Heidelberg Materials, Beiersdorf, Teleperformance, Audi, Volkswagen-Konzern.
  Jetzt mit Länderportalen (`weitere_quellen`) oder dem weltweiten Portal.
- **Sprachfassung fehlte:** BASF, Carlsberg, Colgate-Palmolive, Danfoss, Engie, Ferrari, FUCHS, STADA, Standard Chartered,
  Telefónica (SuccessFactors zeigt je Sprache andere Stellen).
- **Zweites Portal derselben Firma:** Noerr (Jura/Steuern), FTI Consulting (Compass Lexecon), CrowdStrike, Miro, UBS (Nachwuchs).
- **Deutsche Suchbegriffe nie abgefragt** (alle Radancy-Seiten): brachte nur keinen neuen Treffer der zweite Begriff „internship“,
  endete die Suche. Betraf vor allem ING, A&O Shearman und TUI.
- **Nur die erste Seite gelesen:** Beiersdorf, Sea Group, Heineken, L'Osteria, Siltronic, INTERSPORT. Der Browser blättert jetzt auch
  über Seitenzahlen, Softgarden-Seiten werden über ihre vollständige Stellenliste gelesen.
- **Falsche Firma mit gleichem Namen:** CLARK, Cleo, Quantum Systems, Flink. Korrigiert; Flink sperrt automatische Abrufe.

Nicht lösbar ohne Umgehung von Sperren (bleibt so): McKinsey, Horváth-Website, Flink, KPMG Frankreich, BDO Belgien,
Grant Thornton Schweiz, Tatra banka. zeb und Hubert Burda Media sperren die Such- bzw. Folgeseiten, dort ist nur die erste Seite lesbar.
Ohne lesbare Länderliste: BDO Spanien, Australien, Neuseeland, Singapur.

---

# Update 21.12.2026: 254 weitere Firmen, abgeleitete Angaben und Ortserkennung

## Neue Firmen (Teil 2)

Vorgehen wie am 20.12.: Karriereseiten im Prüflauf (`probe/`, Runden 10 bis 18, dazu ein zweiter paralleler
Prüflauf `probe2.yml`) auf ihr Bewerbersystem untersuchen, jede Firma einzeln im Testlauf („Neue Firmen
testen“, `neu.yml` / `neu2.yml`) vollständig lesen und nur übernehmen, was dort fehlerfrei mehr als eine Stelle
geliefert hat. Firmen, deren Seite nur über Umwege erreichbar wäre (Captcha, 403, klassische SuccessFactors-
Seiten ohne Stellenliste wie Liebherr, Brose, Benteler, W&W), wurden nicht aufgenommen.

- **254 neue Firmen aktiv** (Abschnitt „Neu im Dezember 2026, Teil 2“ in `companies.yaml`), davon liefern im
  Volllauf vom 21.12. **106 Firmen mindestens ein passendes Praktikum** (zusammen 484 Stellen; insgesamt jetzt 3139 Praktika online): Richemont (Montblanc, Cartier, IWC …), Lazard, Thermo Fisher Scientific, 1KOMMA5°, A&O Shearman, CLAAS, Euronext, FrieslandCampina, Stryker, FTI Consulting, Linklaters, Clifford Chance, Prysmian, Severn Trent, Seagate, Houlihan Lokey, Texas Instruments, Levi Strauss & Co., Veolia, Nordex, Walt Disney Company, Boston Scientific, Fortinet, Emerson, NielsenIQ, Dürr, M&G, Aircall, Agilent, Under Armour, Dachser, Genmab, ElringKlinger, Restaurant Brands International (Burger King), Johnson Controls, Forvis Mazars, FactSet, Alan, Villeroy & Boch, Lindt & Sprüngli, CrowdStrike, GE HealthCare, GE Vernova, BP, Europcar, CNH, Campari Group, Gerresheimer, PA Consulting, AkzoNobel, Ipsos, British American Tobacco, Takeda, Primark, Rothschild & Co, QIAGEN, Ipsen, STADA, Coface, Sia Partners, Rhenus Logistics, Mirakl, Bechtle, Essity, Bel Group, Proximus, VINCI, bol., Sopra Steria, Prudential plc, T. Rowe Price, Marvell, Arista Networks, CompuGroup Medical, Eli Lilly, DEUTZ, Krombacher, Colgate-Palmolive, Snowflake, Back Market, Zebra Technologies, Menarini, BioNTech, Dropbox, Thoughtworks, JYSK, Debeka, FUCHS, Noerr, Julius Bär, UPM, Ferring, Deliveroo, Invesco, onsemi, Bauer Media Group, Scania (TRATON), SGS, Adecco Group, Satispay, Pigment, Malt, TOM TAILOR, Ontex, Galderma, Alcon.
- Die übrigen 148 werden technisch sauber abgerufen, haben aber derzeit kein BWL-Praktikum im Suchgebiet
  (z. B. Wise, Checkout.com, Swisscom, Pearson).
- Doppelte Einträge geprüft: Amadeus und IONOS standen schon in der Liste, Porsche Consulting kommt bereits
  über die Porsche-Stellenbörse.

## Fehlende Angaben

Ziel: nicht ausgefüllte Angaben um mindestens 95 % verringern, ohne etwas zu erfinden.

- **Start, Dauer, Wochenstunden, Arbeitsmodell** (`scraper/ableitung.py`): Steht die Angabe nicht in der Anzeige,
  wird sie abgeleitet und auf der Seite mit ≈ (kursiv, Begründung beim Darüberfahren) gezeigt: zuerst aus den
  anderen Anzeigen derselben Firma (mind. 3 Anzeigen, mind. 60 % gleich), dann aus dem, was Praktika im selben
  Land überwiegend nennen (nur Dauer und Stunden), sonst nach üblicher Regel (kein Termin = nach Absprache, kein
  Homeoffice erwähnt = Präsenz, Vollzeit, 3–6 Monate; Sommerpraktika 10–12 Wochen). Offene Felder: vorher
  28,6 % bis 56,6 % je Feld, jetzt 0 %. Die Filter für Start, Dauer und Stunden nutzen weiter nur Angaben aus
  der Anzeige.
- **Ort** (`scraper/ortsuche.py`): Vorher hatten 16,6 % der Stellen keine Stadt (davon 278 ganz ohne Ort).
  Neu gelesen werden Ortsfelder, die getrennt geliefert werden („Ditzingen“, „Germany“), Kopfzeilen der Anzeige
  („Porsche Leipzig GmbH / Leipzig“), „Standort:“-Felder und die Stadt im Stellen-Link (`/job/Nürnberg-…`, mit
  weltweiter Städteliste GeoNames). Erst wenn nichts davon passt: ≈ in der Anzeige erwähnte Stadt oder ≈
  häufigster Standort der Firma. Ergebnis im Volllauf: Stadt aus der Anzeige 95,1 %, ≈ abgeleitet 3,3 %, offen 1,6 % (vorher 16,6 % ohne Stadt).
- **Dabei gefundene Fehler, korrigiert:**
  - Stellen außerhalb des Suchgebiets standen mit „Ort unbekannt“ auf der Seite (u. a. Goldman-Sachs-Programme in
    Dallas, Schaeffler in Mexiko und Kanada, Adobe in San José, HSBC in New York, P&G in Cincinnati und
    Russland): rund 75 Stellen, jetzt aussortiert.
  - „Holland, Michigan, United States“ wurde als Niederlande gelesen (Hitachi, Schindler).
  - Stellentitel als Stadt: „Praktikant Einkauf“, „Intern“, „Communications“, „Senior“, „m/w/d“ u. a.
    (rund 45 Stellen); Luxemburg ohne Stadt, obwohl „Luxembourg, LU“ dastand.

# Update 20.12.2026: 162 neue Firmen und Datenqualität

## Neue Firmen

Gesucht wurden Firmen nach dem Muster Tech, deutscher Konzern, großer deutscher Standort oder allgemein bekannte
Marke. Vorgehen wie ein IT-/HR-Team: Karriereseiten im Prüflauf (`probe/`, sechs Runden) auf ihr
Bewerbersystem untersuchen, Kandidaten im Hilfslauf „Neue Firmen testen“ vollständig lesen (Liste und Anzeigen),
erst danach in `config/companies.yaml` übernehmen.

- **162 neue Firmen aktiv** (Abschnitt „Neu im Dezember 2026“ in `companies.yaml`), davon liefern im Volllauf vom 20.12.
  **104 Firmen mindestens ein passendes Praktikum** (zusammen 1.051 Stellen; insgesamt jetzt 2.744 statt 1.699 Praktika online). Die übrigen werden
  technisch sauber abgerufen, haben aber derzeit kein BWL-Praktikum im Suchgebiet (z. B. Personio, N26, GitLab).
- Deutsche Konzerne u. a.: Deutsche Bank, Deutsche Börse, Daimler Truck, Siemens Healthineers, Fresenius,
  Hannover Rück, EnBW, Covestro, Evonik, Lanxess, Brenntag, Heidelberg Materials, TUI, Fraport, Deutsche Bahn,
  PUMA, HUGO BOSS, TRUMPF, KION, Jungheinrich, MAHLE, Webasto, Voith, ProSiebenSat.1, REWE Group, DATEV,
  Vonovia, Sartorius, Zeppelin, Bertelsmann, Hubert Burda Media.
- Tech: Intel, Cisco, Adobe, HP, HPE, Dell, IBM, Oracle, Qualcomm, ServiceNow, Workday, Palantir, Databricks,
  Stripe, Airbnb, Uber, Netflix, Datadog, MongoDB, Cloudflare, Micron, Analog Devices, Applied Materials,
  Red Hat, Hitachi, Logitech, Synopsys, Cadence, Vodafone, Ericsson sowie Start-ups (Celonis, N26, Personio,
  Delivery Hero, HelloFresh, Flix, Helsing, DeepL, Enpal, Parloa, Isar Aerospace, trivago …).
- Konsumgüter, Pharma, Banken: P&G, Johnson & Johnson, L'Oréal, Coca-Cola, Mars, Mondelez, Kraft Heinz,
  Pernod Ricard, Carlsberg, Barilla, Coty, Estée Lauder, EssilorLuxottica, PVH, Novartis, Sanofi, GSK, Pfizer,
  MSD, Abbott, Amgen, Goldman Sachs, J.P. Morgan, Citi, BlackRock, Lloyds, Zurich, State Street, Fidelity
  International, Schroders, Visa, Mastercard, PayPal u. v. m.
- Nicht aufgenommen bzw. deaktiviert (Grund steht in `companies.yaml`): Commerzbank (Stellenbörse zeigt nur die
  10 neuesten Stellen), American Express (keine Stellenliste für automatische Abrufe), Merck KGaA (leitet
  den GitHub-Server auf die US-Seite um), Amazon (leitet auf die Lagerjob-Seite um), Heraeus, Kering, Tchibo,
  Electrolux, Saint-Gobain, Ahold Delhaize. Gesperrt für automatische Abrufe (403/Captcha, wird nicht
  umgangen): Uniper, Symrise, Hapag-Lloyd, Freudenberg, Festo, Würth, Miele, ALDI SÜD, MAN, TÜV SÜD, METRO,
  Coca-Cola Europacific Partners, Ford.

Technische Lösungen dabei: Eightfold-Seiten (Qualcomm, Vodafone, Ericsson, Estée Lauder) sperren die
Schnittstelle für Server und laufen daher über den Browser; Greenhouse- und SmartRecruiters-Zusatzfelder,
Phenom-Stellendaten, Oracle-Arbeitsmodell und JSON-LD-Beschäftigungsart werden jetzt mitgelesen. Neue Firmen
werden im Lauf zuerst abgerufen, ein Zeitbudget sichert das Ergebnis vor dem Workflow-Limit, und ein wartender
Lauf holt sich vor dem Start den neuesten Datenstand.

## Datenqualität („k. A.“)

Ziel: höchstens 1 % „k. A.“, falsche Angaben korrigieren.

- **„k. A.“ heißt jetzt nur noch „unbekannt“** (Anzeigentext nicht vollständig gelesen): Anteil je Feld
  unter 1 %. Wurde der Anzeigentext vollständig gelesen und die Angabe steht nicht drin, zeigt die Seite
  ehrlich **„nicht genannt“**. Viele Anzeigen nennen Dauer, Wochenstunden oder Arbeitsmodell schlicht nicht
  (vor allem US- und Asien-Programme und Talent-Pools); erfinden lassen sich diese Angaben nicht.
- **Alle gespeicherten Stellen wurden neu gelesen** (Version 4 bis 6), neue Werte ersetzen die alten, nicht
  nur Lücken. Die Anzeigentexte liegen jetzt in `data/texts.json.gz`, künftige Regeländerungen brauchen
  keinen erneuten Abruf.
- **Korrigierte Fehlerquellen** (Stichproben mit Belegstellen geprüft):
  - Start aus dem Studienabschluss („graduating between December 2027 and June 2028“ → war „Juni 2028“),
    aus Bewerbungsfristen, Urlaubshinweisen („return from our holiday break on 5 January“) und aus
    „Ähnliche Stellen“-Listen am Seitenende.
  - Monat ohne Jahr bezogen auf ein altes Veröffentlichungsdatum („ab September“ in einer Anzeige von 2024 →
    war „September 2026“). Liegt ein genannter Termin zurück, zeigt die Seite einen Hinweis.
  - Arbeitsmodell „Hybrid“ aus „Hybridantrieb“, „hybrid cloud“, „hybrid event“ und „UK Home Office“
    (Visabehörde); „Präsenz“ aus „vor Ort“ in beliebigem Zusammenhang. Ausdrückliche Felder („Workplace type:
    Onsite“, „Arbeitsmodell: vor Ort“) gehen jetzt vor.
  - „Vollzeit“ aus „Vollzeitstudium“ oder „full-time MBA program“.
  - Fachbereich: „Talent Pool“ ist kein HR, „Fraud Prevention“ kein Marketing (Event), „Portfolio Management“
    ist Finanzen, „Data Governance“ ist Daten.
- **Neu erkannt:** Start aus dem Titel („Internship as of February 2027“, „Summer Internship 2027“), Datumsformate
  „1 July 2027“, „February 1, 2027“, „04-01-2027“, „Oktober/November 2026“, Kopfzeilen wie „Limited 3–6 months |
  February 1, 2027 | Full-time“, spanische Startangaben („comenzar en enero“), „Placement Year“ (12 Monate),
  „from 3 up to 12 months“, „half of their time at the office“, „Präsenz vor Ort erforderlich (teilweise
  mobil)“, „40 h/Woche“.
- `python -m scraper.quote` zeigt nach jedem Lauf die Quoten je Feld (steht auch am Ende von
  `data/last_run.log`).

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
