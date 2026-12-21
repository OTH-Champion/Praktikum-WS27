"""Bewertet Stellen per Stichwort-Regeln: BWL-Bezug ja/nein und Fachbereich.

Reihenfolge: Titel (+ Abteilung aus dem Karrieresystem) entscheidet. Ist der Titel neutral
("Internship (m/f/d)"), entscheidet das Verhältnis kaufmännischer zu technischen Begriffen im Text.
"""
from __future__ import annotations

import re

FACH_RULES = [
    ("Vertrieb & Kundenmanagement", r"vertrieb|\bsales|key account|account manag|kundenbetreuung|customer success|customer service|"
     r"innendienst|pricing|order management|auftragsabwicklung|e-?commerce|retail|ventas|comercial|kam\b|revenue(?! (?:accounting|assurance|recognition|audit|reporting|control))"),
    ("Einkauf & Supply Chain", r"einkauf|procurement|purchas|beschaffung|sourcing|supply|logisti|\bscm\b|materialwirtschaft|"
     r"disposition|lieferanten|zoll|customs|transport|spedition|operations|compras|cadena de suministro|log[ií]stica|aprovisionamiento"),
    ("Personal (HR)", r"\bhr\b|human resources|personal(?!is)|recruit|talent (?:acquisition|management|sourcing|attraction|partner|development)|\bpeople\b|learning (&|and) development|l&d|employer branding|"
     r"recursos humanos|rrhh|selecci[oó]n"),
    ("Marketing & Kommunikation", r"marketing|kommunikation|communication|\bpr\b|public relations|social media|brand|content|"
     r"\bevent|storytelling|redaktion|comunicaci[oó]n|growth|crm marketing|media"),
    ("Finanzen & Controlling", r"controlling|controller|finance|finanz|accounting|buchhaltung|rechnungswesen|\bsteuer|\btax|"
     r"treasury|audit|revision|reporting|ifrs|financial|bilanz|investment|m&a|private equity|venture|banking|"
     r"finanzas|contabilidad|auditor[ií]a|fiscal|tesorer[ií]a|corporate finance|valuation|equity research|asset management|"
     r"portfolio manag|wealth|\bfunds?\b|fondsmanag|credit|kredit|risk|risiko"),
    ("Beratung (Consulting)", r"consult|beratung|berater|advisory|consultor[ií]a"),
    ("Produktmanagement", r"product manag|produktmanag|product owner|product marketing|category manag"),
    ("Business Development & Strategie", r"business development|strateg|corporate development|innovation|geschäftsentwicklung|"
     r"portfolio (?:strateg|planning|development)|entrepreneur|venture|desarrollo de negocio|estrategia|general management|ceo office|office of the ceo|"
     r"chief of staff|business intelligence|market research|marktforschung"),
    ("Projektmanagement", r"projekt|project|\bpmo\b|program management|koordination|coordination|proyectos"),
    ("Digitalisierung, Daten & KI", r"digital|data analy|data governance|data manag|master data|stammdaten|data quality|datenanaly|datenmanag|analytics|\bbi\b|power ?bi|business analyst|\bsap\b|\bcrm\b|"
     r"ai strateg|ai product|ai business|ai transformation|ki-strateg|ki-projekt|prozessmanag|prozessanaly|prozessoptim|"
     r"process manag|process excellence|business process|process improvement|it-?consult|it project|it business|servicenow|"
     r"análisis de datos|transformaci[oó]n digital|automation consultant"),
    ("Recht & Compliance", r"legal|\brecht|compliance|contract(?! logisti)|vertragsmanagement|export control|governance|datenschutz|"
     r"privacy|jur[ií]dico|abogad|abogac[ií]a|derecho"),
]
FACH_RES = [(n, re.compile(p, re.I)) for n, p in FACH_RULES]
TECH = re.compile(
    r"engineer|ingenieur|ingeniero|(?<!personal)(?<!geschäfts)(?<!konzern)(?<!unternehmens)(?<!organisations)(?<!wirtschafts)(?<!-)entwickl(?!ungsbank|ungszusammenarbeit|ungspolit|ungshilfe)|(?<!business )(?<!product )(?<!talent )(?<!people )(?<!organizational )development(?! cooperation| (?:&|and) outreach| finance)|developer|software|firmware|hardware|embedded|elektro|electric|"
    r"mechani|mechatron|konstrukt|physik|physics|chemi|verfahrenstechn|process engineering|"
    r"halbleiter|semiconductor|verification|simulation|frontend|backend|full.?stack|devops|cyber|"
    r"robot|fertigung|manufacturing|produktion|production|montage|wartung|maintenance|\blabor\b|\blab\b|"
    r"r&d|research scientist|forschung|programmier|informatik|computer science|sensor|messtechn|material|"
    r"cad\b|machine learning|ml engineer|data scien|deep learning|biolog|pharma|clinical|medical|"
    r"architect|bauingenieur|civil|design engineer|\bux\b|ui designer|graphic design|\bgame|\bgpu|cuda|compiler|kernel|librar|\bllm|mlops|"
    r"\binfra\b|infrastructure|\bdft\b|\basic\b|\bsoc\b|\bchip|silicon|\btest\b|\bqa\b|swqa|computing|reinforcement|tensorrt|"
    r"framework|neural|algorithm|perception|autonomous|linux|networking|research intern|ai research|\bai\b|\bki\b",
    re.I,
)
# Begriffe, die trotz Technik-Wort kaufmännisch sind ("Sales Engineer" bleibt draußen, "Financial Engineering"?)
BWL_TEXT = re.compile(
    r"bwl|betriebswirtschaft|wirtschaftswissenschaft|business administration|economics|business studies|"
    r"wirtschaftsinformatik|business informatics|international management|administración de empresas|"
    r"\bmba\b|kaufmännisch|commercial|finance|marketing|controlling|vertrieb|sales|einkauf|procurement|"
    r"consulting|strategy|strategie", re.I)
TECH_TEXT = re.compile(
    r"maschinenbau|mechanical engineering|elektrotechnik|electrical engineering|informatik|computer science|"
    r"physik|physics|chemie|chemistry|verfahrenstechnik|mechatronik|ingenieur|engineering degree|"
    r"programmier|programming|python|c\+\+|java\b|embedded|cad\b|laborarbeit|computer engineering|gpu|cuda|verilog|"
    r"linux|deep learning|machine learning|pytorch|kubernetes|algorithm", re.I)


def fachbereich(title: str, department: str = "", text: str = "") -> tuple[str | None, int, int]:
    """-> (Fachbereich oder None, kaufmännische Treffer, technische Treffer) für Titel+Abteilung."""
    head = f"{title} {department}"
    found = [(m.start(), n) for n, r in FACH_RES if (m := r.search(head))]
    hits = [n for _, n in sorted(found)]  # zuerst genannter Bereich zählt
    tech = len({m.group(0).lower() for m in TECH.finditer(title)})
    return (hits[0] if hits else None), len(hits), tech


def assess(title: str, department: str, text: str, ngo: bool = False) -> dict:
    """ngo=True: gelockerter Filter (nur für NGOs/UN/Stiftungen, Schalter `ngo: true` in companies.yaml).
    Abgelehnt wird dann nur, was schon am Titel eindeutig technisch ist."""
    fach, n_bwl, n_tech = fachbereich(title, department, text)
    if ngo:
        if n_tech > n_bwl or (not n_bwl and re.search(r"\bIT\b|\bIT-", title)):
            return {"relevant": False, "grund": "Titel technisch", "fachbereich": fach or "Sonstiges BWL"}
        if not fach:
            counts = [(len(r.findall((text or "")[:6000])), n) for n, r in FACH_RES]
            top = max(counts)
            fach = top[1] if top[0] >= 5 else "Programm- & Projektarbeit"
        return {"relevant": True, "grund": "NGO (gelockerter Filter)", "fachbereich": fach}
    if n_bwl or n_tech:
        relevant = n_bwl > n_tech
        grund = "Titel/Abteilung kaufmännisch" if relevant else "Titel technisch"
    if n_bwl and n_bwl == n_tech:  # Gleichstand ("Sales Engineer"): Text entscheidet
        n_bwl = n_tech = 0
    if n_bwl or n_tech:
        pass
    else:
        body = (text or "")[:6000]
        b = len(BWL_TEXT.findall(body))
        tt = len(TECH_TEXT.findall(body))
        relevant = (b >= 1 and tt == 0) or (b >= 3 and b > tt * 2)  # b>=1: allgemeine Programme ("Programa de Prácticas 2027")
        grund = f"Text: {b} kaufmännische vs. {tt} technische Begriffe"
        if relevant:
            counts = [(len(r.findall(body)), n) for n, r in FACH_RES]
            top = max(counts)
            fach = top[1] if top[0] else None
    return {"relevant": relevant, "grund": grund, "fachbereich": fach or "Sonstiges BWL"}
