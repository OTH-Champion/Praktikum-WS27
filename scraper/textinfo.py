"""Liest Eckdaten aus dem Anzeigentext: Sprache, Dauer, Wochenstunden, Start, Arbeitsmodell."""
from __future__ import annotations

import math
import re
from datetime import date

from .common import KA, MONATSNAMEN, MONTH_RE, clean, month_number

# --------------------------------------------------------------------------- Sprache
STOP = {
    "de": "und der die das mit für wir sie ist ein eine bei von zu auf im den dem des als oder auch werden unsere deine dein ihre über sowie",
    "en": "and the with for you we our your are is a an to of in on as will be this that or who what about team",
    "es": "y el la los las con para que de en un una por tu nuestro nuestra del se es como más sus",
    "fr": "et le la les des avec pour vous nous est un une dans sur du au aux votre nos qui être ce",
    "it": "e il lo la gli le con per che di un una sono nel della del delle siamo tuo",
    "pt": "e o a os as com para que de em um uma por você nosso nossa do da são não",
    "nl": "en de het een met voor wij jij je zijn van op is als bij ons onze ook",
    "pl": "i w z na do się jest oraz dla że nie od po jak",
    "sv": "och att det som är för med på en av vi du har till",
    "da": "og at det som er for med på en af vi du har til",
    "cs": "a v se na je že s z do pro jako od",
}
STOP_SETS = {k: set(v.split()) for k, v in STOP.items()}
SCRIPTS = [
    ("ja", re.compile(r"[぀-ヿ]")),          # Hiragana/Katakana
    ("ko", re.compile(r"[가-힯]")),          # Hangul
    ("zh", re.compile(r"[一-鿿]")),          # CJK
    ("ru", re.compile(r"[Ѐ-ӿ]")),          # Kyrillisch
    ("el", re.compile(r"[Ͱ-Ͽ]")),          # Griechisch
    ("ar", re.compile(r"[؀-ۿ]")),
    ("th", re.compile(r"[฀-๿]")),
]


def detect_language(text: str) -> tuple[str, dict]:
    """Gibt (Hauptsprache, Anteile) zurück. Schrift geht vor Wortstatistik."""
    t = text or ""
    letters = max(1, len(re.findall(r"\w", t)))
    for code, pat in SCRIPTS:
        n = len(pat.findall(t))
        if n / letters > 0.15:
            return code, {code: 1.0}
    words = re.findall(r"[a-zäöüßáéíóúñàèìòùâêîôûçãõåøæ]+", t.lower())[:3000]
    counts = {k: sum(1 for w in words if w in s) for k, s in STOP_SETS.items()}
    total = sum(counts.values()) or 1
    shares = {k: v / total for k, v in counts.items() if v}
    if not shares:
        return "unbekannt", {}
    best = max(shares, key=shares.get)
    return best, shares


def language_ok(text: str, allowed: list[str]) -> tuple[bool, str]:
    lang, shares = detect_language(text)
    if lang in allowed or lang == "unbekannt":
        return True, lang
    # Mehrsprachige Anzeigen: erlaubte Sprache mit deutlichem Anteil reicht
    alt = max((shares.get(a, 0), a) for a in allowed)
    if alt[0] >= 0.3:
        return True, alt[1]
    return False, lang


# --------------------------------------------------------------------------- Zahlen
ZAHLWORT = {
    "ein": 1, "einen": 1, "one": 1, "un": 1, "uno": 1, "zwei": 2, "two": 2, "dos": 2,
    "drei": 3, "three": 3, "tres": 3, "vier": 4, "four": 4, "cuatro": 4, "fünf": 5, "fuenf": 5,
    "five": 5, "cinco": 5, "sechs": 6, "six": 6, "seis": 6, "sieben": 7, "seven": 7, "siete": 7,
    "acht": 8, "eight": 8, "ocho": 8, "neun": 9, "nine": 9, "nueve": 9, "zehn": 10, "ten": 10,
    "diez": 10, "elf": 11, "eleven": 11, "once": 11, "zwölf": 12, "twelve": 12, "doce": 12,
}
NUM = r"(\d{1,2}|" + "|".join(sorted(ZAHLWORT, key=len, reverse=True)) + r")"


def _n(x: str) -> int:
    return int(x) if x.isdigit() else ZAHLWORT.get(x.lower(), 0)


# --------------------------------------------------------------------------- Dauer
EXPERIENCE = re.compile(r"erfahrung|experience|experiencia|berufserfahrung|praxiserfahrung|years?|jahre", re.I)
DUR_CONTEXT = re.compile(
    r"praktik|intern|dauer|duration|zeitraum|period|für|for\b|minimum|mindestens|at least|"
    r"durante|duración|duracion|de\s|start|beginn|ab\b|from|laufzeit|length|befristet|"
    r"pflicht|mandatory|placement|stage", re.I)
MONTH_UNIT = r"(?:monate?n?|monats?|months?|mo\b|meses|mes)"
WEEK_UNIT = r"(?:wochen|weeks?|semanas)"


RANGE_CTX = re.compile(r"praktik|intern|zeitraum|period|placement|duration|dauer|pr[aá]cticas|beca|stage|est[aá]gio", re.I)
_MR = r"(" + MONTH_RE + r")\.?(?:\s+(20\d\d))?"


def month_range(text: str) -> tuple[int, int, int | None, int] | None:
    """Zeitraum wie "von März bis August 2027", "01.03.2027 – 31.08.2027" im Praktikums-Kontext.
    -> (Startmonat, Startjahr oder 0, Endmonat, Anzahl Monate)"""
    t = (text or "").replace("–", "-").replace("—", "-")
    for m in re.finditer(r"\b(\d{1,2})\.(\d{1,2})\.(20\d\d|\d\d)\s*(?:-|bis|to|until|al|hasta)\s*(\d{1,2})\.(\d{1,2})\.(20\d\d|\d\d)\b", t):
        d1, m1, y1, d2, m2, y2 = (int(x) for x in m.groups())
        y1, y2 = (y1 + 2000 if y1 < 100 else y1), (y2 + 2000 if y2 < 100 else y2)
        if not (1 <= m1 <= 12 and 1 <= m2 <= 12):
            continue
        days = (y2 - y1) * 365 + (m2 - m1) * 30.44 + (d2 - d1)
        n = round(days / 30.44)
        if 1 <= n <= 12 and RANGE_CTX.search(t[max(0, m.start() - 120): m.end() + 40]):
            return m1, y1, m2, n
    for m in re.finditer(r"(?:\b(?:von|from|de|between|zwischen|entre)\s+)?\b" + _MR + r"\s*(?:-|bis|to|until|till|and|und|a|hasta|y)\s*" + _MR + r"\b",
                         t, re.I):
        if re.search(r"graduat|abschluss|egres|expected|degree|class of|studienende", t[max(0, m.start() - 50): m.start()], re.I):
            continue  # Zeitraum des Studienabschlusses, nicht des Praktikums
        a, ya, b, yb = month_number(m.group(1)), m.group(2), month_number(m.group(3)), m.group(4)
        if not a or not b or m.group(1).lower() in ("mai", "may", "mar", "a") and not ya and not yb:
            continue
        n = (b - a) % 12 + 1
        if 2 <= n <= 12 and RANGE_CTX.search(t[max(0, m.start() - 120): m.end() + 40]):
            return a, int(ya) if ya else (int(yb) - (1 if b < a else 0) if yb else 0), b, n
    return None


def extract_duration(text: str) -> tuple[str, float | None]:
    """-> (Anzeige, Wochen). Bevorzugt Angaben mit Praktikums-Kontext, ignoriert Berufserfahrung."""
    t = (text or "").replace("–", "-").replace("—", "-")
    patterns = [
        (rf"\b{NUM}\s*(?:-|bis|to|a|–|or|oder|up to|bis zu|y|und|and|hasta)\s*{NUM}[\s-]*{MONTH_UNIT}", "m2"),
        (rf"\b{NUM}[\s-]*(?:-|–)?\s*{MONTH_UNIT}(?:ig(?:es|en|e)?|s)?\b", "m1"),
        (rf"\b{NUM}[\s-]*monatig", "m1"),
        (rf"\b{NUM}[\s-]*month[\s-]", "m1"),
        (rf"\b{NUM}\s*(?:-|bis|to|a|–)\s*{NUM}[\s-]*{WEEK_UNIT}", "w2"),
        (rf"\b{NUM}[\s-]*{WEEK_UNIT}", "w1"),
        (rf"\b{NUM}[\s-]*week[\s-]", "w1"),
    ]
    best = None
    for pat, kind in patterns:
        for m in re.finditer(pat, t, re.I):
            a = _n(m.group(1))
            b = _n(m.group(2)) if kind.endswith("2") else None
            if not a or (b is not None and not b):
                continue
            unit_weeks = kind.startswith("w")
            if unit_weeks and (a > 52 or (b and b > 52) or (b or a) < 4):
                continue
            if not unit_weeks and (a > 24 or (b and b > 24)):
                continue
            ctx = t[max(0, m.start() - 70): m.end() + 40]
            after = t[m.end(): m.end() + 25]
            if EXPERIENCE.search(after) or re.search(r"(stunden|hours|horas|std)\s*(pro|per|/|a la)?\s*$", t[max(0, m.start() - 30): m.start()], re.I):
                continue
            # "Wochenstunden" o. Ä. ausschließen
            if unit_weeks and re.search(r"^\s*(stunden|hours)", after, re.I):
                continue
            if not unit_weeks and a == 1 and b is None and not re.search(
                    r"(dauer|duration|laufzeit|zeitraum|period|praktikum|internship|für|for|de|durante)\s*(?:von|of|:|-)?\s*(?:ca\.|mind\.|mindestens|minimum|at least)?\s*$",
                    t[max(0, m.start() - 30): m.start()], re.I):
                continue  # "1 Monat" ist meist eine Frist ("1 Monat vor Beginn bewerben"), keine Praktikumsdauer
            score = 2 if DUR_CONTEXT.search(ctx) else 0
            score += 1 if kind in ("m2", "w2") else 0
            cand = (score, -m.start(), kind, a, b)
            if best is None or cand[:2] > best[:2]:
                best = cand
    if not best or best[0] < 2:
        m = re.search(r"\b(?:ein(?:em|es)? halbe[sn]? jahr|half a year|half-year|6-monatig|medio año|"
                      r"sechsmonatig|semestre completo)", t, re.I)
        if m and DUR_CONTEXT.search(t[max(0, m.start() - 70): m.end() + 40]):
            return "6 Monate", 26.1
        if re.search(r"placement year|industrial placement|year in industry|sandwich (?:year|placement)|"
                     r"year[- ]long (?:internship|placement)|12[- ]month (?:internship|placement)", t, re.I):
            return "12 Monate", 52.1
        m = re.search(r"(?:praktikum|internship|placement|pr[aá]cticas)[^.\n]{0,40}\b(?:ein(?:em|es)? (?:ganzes )?jahr|one year|"
                      r"a year|full year|12[- ]month|un año)\b|\b(?:one|1)[- ]year (?:internship|placement)", t, re.I)
        if m and not EXPERIENCE.search(t[m.end(): m.end() + 20].replace("year", "")):
            return "12 Monate", 52.1
        r = month_range(text)
        if r:
            return (f"{r[3]} {'Monat' if r[3] == 1 else 'Monate'}", round(r[3] * 4.345, 1))
        return KA, None
    _, _, kind, a, b = best
    if kind.startswith("m"):
        disp = f"{a}–{b} Monate" if b else f"{a} {'Monat' if a == 1 else 'Monate'}"
        weeks = round((b or a) * 4.345, 1)
    else:
        disp = f"{a}–{b} Wochen" if b else f"{a} Wochen"
        weeks = float(b or a)
    return disp, weeks


# --------------------------------------------------------------------------- Wochenstunden
def extract_hours(text: str) -> tuple[str, float | None]:
    t = (text or "").replace("–", "-")
    m = re.search(r"\b(\d{2})(?:[.,](\d))?\s*(?:-|bis|to|a)\s*(\d{2})(?:[.,]\d)?\s*"
                  r"(?:wochenstunden|std\.?|stunden|hours?|hrs?|h|horas)\b\s*(?:/|pro|per|a|je|in der|por|a la|each)?\s*"
                  r"(?:woche|week|wk|semana)?", t, re.I)
    if m and 10 <= int(m.group(1)) <= 45 and 10 <= int(m.group(3)) <= 45:
        return f"{m.group(1)}–{m.group(3)} Std.", float(m.group(3))
    pats = [
        r"\b(\d{2})(?:[.,](\d))?\s*(?:wochenstunden)",
        r"\b(\d{2})(?:[.,](\d))?\s*-?\s*(?:std\.?|stunden|hours?|hrs?|h|horas)\s*(?:/|pro|per|a|je|in der|por|a la|each|a la)\s*(?:woche|week|wk|semana)",
        r"\b(\d{2})(?:[.,](\d))?[\s-]*(?:stunden|hour)[\s-]*(?:woche|week)",
        r"(?:wochenarbeitszeit|arbeitszeit|working hours|weekly hours|jornada)[^\d\n]{0,25}(\d{2})(?:[.,](\d))?",
    ]
    for p in pats:
        m = re.search(p, t, re.I)
        if m and 10 <= int(m.group(1)) <= 45:
            h = float(m.group(1) + ("." + m.group(2) if m.group(2) else ""))
            return f"{m.group(1)}{',' + m.group(2) if m.group(2) else ''} Std.", h
    m = re.search(r"\b(\d{2})(?:[.,](\d))?\s*h\s*(?:/|pro|per|a la|por)\s*(?:woche|week|wk|semana|wo\.?)\b", t, re.I)
    if m and 10 <= int(m.group(1)) <= 45:
        return f"{m.group(1)}{',' + m.group(2) if m.group(2) else ''} Std.", float(m.group(1) + ("." + m.group(2) if m.group(2) else ""))
    tl = t.lower()
    # "Vollzeitstudium", "full-time MBA program", "part-time student" beschreiben das Studium, nicht die Stelle
    study = r"\s*-?\s*(?:mba|student|studium|studierend|study|studies|program|programme|degree|bachelor|master|undergrad|enrol|course|kurs)"

    def job_hit(pattern: str) -> bool:
        for m in re.finditer(pattern, tl):
            if re.match(study, tl[m.end(): m.end() + 22]) or re.search(r"enrolled (?:as |in )?(?:a )?$|eingeschrieben\s*$",
                                                                       tl[max(0, m.start() - 25): m.start()]):
                continue
            return True
        return False
    if job_hit(r"\bvollzeit|full[\s_-]?time|tiempo completo|jornada completa|\bfull[\s-]?day|ganztägig|ganztags|"
               r"jornada (?:a )?tiempo completo|temps plein|tempo pieno|heltid"):
        return "Vollzeit", None
    if job_hit(r"\bteilzeit|part[\s_-]?time|media jornada|tiempo parcial|halbtags|jornada parcial"):
        return "Teilzeit", None
    return KA, None


def weeks_for_hours(hours: float | None, total: int = 720) -> int | None:
    return math.ceil(total / hours) if hours else None


# --------------------------------------------------------------------------- Start
START_KW = (r"\b(?:start(?:datum|termin|ing|s|est|en|et)?|beginn(?:end|t|st|en)?|ab|zum|from|commencing|commence|eintritt|einstieg|"
            r"inicio|incorporaci[oó]n|a partir de|desde|zeitraum|period|starting date|start date|available|"
            r"comenzar|comienzo|empezar|incorporarte|iniciar)\b")
SEASON = {"frühjahr": 3, "fruehjahr": 3, "frühling": 3, "spring": 3, "primavera": 3,
          "sommer": 6, "summer": 6, "verano": 6, "herbst": 9, "autumn": 9, "fall": 9, "otoño": 9}


def _fmt(y: int, m: int) -> tuple[str, str]:
    return f"{MONATSNAMEN[m - 1]} {y}", f"{y:04d}-{m:02d}"


# Datumsangaben, die nichts mit dem Praktikumsbeginn zu tun haben (Studienabschluss, Bewerbungsfrist, Firmengeschichte)
NOT_START = re.compile(r"(graduat|abschluss|absolvier|studienende|class of|expected|degree|bachelor|master|enrol|immatrikul|"
                       r"egres|titulaci|bewerbungs(?:frist|schluss|ende)|deadline|apply by|bewirb dich bis|until|bis zum|"
                       r"closing date|application|seit|since|founded|gegründet|desde hace|stand:|updated|aktualisiert|holiday|break|"
                       r"return|closed|urlaub|feiertag|betriebsferien|weihnacht|complet|abgeschlossen|spätestens|no later|"
                       r"assessment|interview|vorstellungsgespr|auswahltag|selection day|recruiting day|webinar|info(?:rmation)? session)", re.I)


def _plausible(y: int, m: int, ref: date, explicit_year: bool) -> bool:
    """Start im Fenster [Veröffentlichung - 1 Monat, heute + 20 Monate]."""
    v = y * 12 + m
    lo = ref.year * 12 + ref.month - 1
    today = date.today()
    hi = today.year * 12 + today.month + 20
    return lo <= v <= hi


def extract_start(text: str, posted: str | None = None, title: str = "") -> tuple[str, str | None]:
    """-> (Anzeige, 'YYYY-MM' oder None). Titel zuerst ("Internship as of February 2027"),
    unplausible Daten (Abschlussjahr, Bewerbungsfrist, Daten vor der Veröffentlichung) werden übersprungen."""
    t = ((title or "") + "\n" + (text or "")) if title else (text or "")
    ref = date.fromisoformat(posted) if posted else date.today()
    today = date.today()
    base = max(ref, date(today.year, today.month, 1))  # Anzeige ist noch online: Monat ohne Jahr liegt in der Zukunft

    def infer_year(m: int) -> int:
        # Monat ohne Jahr: ab dem Veröffentlichungsmonat (einen Monat Toleranz); alte Daueranzeigen: ab heute
        y = ref.year if m >= ref.month - 1 else ref.year + 1
        if y * 12 + m < today.year * 12 + today.month - 2:
            y = base.year + 1 if m < base.month else base.year
        return y

    def bad_ctx(m) -> bool:
        p0 = m.start(1) if m.lastindex and m.start(1) >= 0 else m.start()  # Position des Datums, nicht des Schlüsselworts
        before = t[max(0, p0 - 50): p0]
        after = t[m.end(): m.end() + 25]
        hits = list(NOT_START.finditer(before))
        if hits:
            rest = before[hits[-1].end():]  # Text zwischen dem Störwort und dem Datum
            if not re.search(r"start|beginn|inicio|commenc|incorpor|\bab\b|\bfrom\b|as of|\bzum\b|eintritt", rest, re.I):
                return True
        return bool(re.match(r"\s*(?:graduat|abschluss|egres|\(?expected)", after, re.I))

    def ok(y: int, mo: int, m, explicit: bool = True) -> bool:
        if not (1 <= mo <= 12 and 2020 <= y <= 2035) or bad_ctx(m):
            return False
        if _plausible(y, mo, ref, explicit):
            return True
        # "Starting Date: October 2026" in einer älteren Anzeige: Angabe stimmt, liegt nur zurück (max. 12 Monate)
        strong = explicit and re.search(r"(?:start(?:ing)?\s*(?:date|datum|termin)?|beginn|eintritt)\s*[:\-]?\s*\S{0,12}$",
                                        t[max(0, m.start(1) - 30): m.start(1)] if m.lastindex else "", re.I)
        return bool(strong) and ref.year * 12 + ref.month - 12 <= y * 12 + mo <= date.today().year * 12 + date.today().month + 20

    # 1) Datum mit Schlüsselwort davor
    for m in re.finditer(START_KW + r"[^\n\d]{0,25}(\d{1,2})[./](\d{1,2})[./](\d{2,4})", t, re.I):
        d, mo, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
        y = y + 2000 if y < 100 else y
        if ok(y, mo, m):
            return _fmt(y, mo)
    for m in re.finditer(START_KW + r"[^\n\d]{0,25}(\d{1,2})-(\d{1,2})-(20\d\d)\b", t, re.I):  # "Start date: 04-01-2027"
        d, mo, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if mo > 12 and d <= 12:
            d, mo = mo, d  # US-Format MM-DD-YYYY
        if ok(y, mo, m):
            return _fmt(y, mo)
    for m in re.finditer(START_KW + r"[^\n\d]{0,25}(20\d\d)-(\d{2})-(\d{2})", t, re.I):
        if ok(int(m.group(1)), int(m.group(2)), m):
            return _fmt(int(m.group(1)), int(m.group(2)))
    # "Start: 03/2027", "Beginn ab 04.2027"
    for m in re.finditer(START_KW + r"[^\n\d]{0,25}(\d{1,2})\s*[./]\s*(20\d\d)\b", t, re.I):
        if ok(int(m.group(2)), int(m.group(1)), m):
            return _fmt(int(m.group(2)), int(m.group(1)))
    # Quartal: "Start: Q2 2027", "Beginn im 1. Quartal 2027"
    for m in re.finditer(START_KW + r"[^\n]{0,25}?\b(?:Q([1-4])|([1-4])\.\s*Quartal)\s*[/ ]?\s*(20\d\d)\b", t, re.I):
        q = int(m.group(1) or m.group(2))
        if ok(int(m.group(3)), (q - 1) * 3 + 1, m) or ok(int(m.group(3)), q * 3, m):
            return f"Q{q} {m.group(3)}", f"{m.group(3)}-{(q - 1) * 3 + 1:02d}"
    # 1b) Tag + Monatsname + Jahr ("1 July 2027", "1. Februar 2027", "February 1, 2027") mit Start-Wort
    #     oder in einer Kopfzeile mit Dauer/Arbeitszeit ("Limited 3–6 months | February 1, 2027 | Full-time")
    day_month = (r"(?:\b\d{1,2}(?:st|nd|rd|th)?\.?\s+(?:of\s+|de\s+)?(" + MONTH_RE + r")\.?,?\s+(?:de\s+)?(20\d\d)|\b("
                 + MONTH_RE + r")\.?\s+\d{1,2}(?:st|nd|rd|th)?,?\s+(20\d\d))\b")
    for m in re.finditer(day_month, t, re.I):
        mo_s, y_s = (m.group(1), m.group(2)) if m.group(1) else (m.group(3), m.group(4))
        mo = month_number(mo_s)
        before = t[max(0, m.start() - 40): m.start()]
        around = t[max(0, m.start() - 120): m.end() + 120]
        keyed = re.search(START_KW + r"[^\n]{0,14}$", before, re.I) or (
            re.match(r"\s*(?:-|–|bis|to|until|al|hasta)\s*\d", t[m.end(): m.end() + 10]) and
            re.search(r"placement|internship|praktikum|zeitraum|period|pr[aá]cticas|einsatz", t[max(0, m.start() - 60): m.start()], re.I))
        header = re.search(r"\|", around) and re.search(r"month|monat|full[- ]time|part[- ]time|vollzeit|teilzeit|befristet|limited|"
                                                        r"permanent|internship|praktikum", around, re.I)
        if mo and (keyed or header) and ok(int(y_s), mo, m):
            return _fmt(int(y_s), mo)
    # 1c) "Start Date 5th July" (Tag + Monat ohne Jahr, ausdrückliches Startdatum)
    for m in re.finditer(r"(?:start(?:ing)?\s*(?:date|datum|termin)|beginn|eintrittstermin|fecha de (?:inicio|incorporaci[oó]n))\s*[:\-]?\s*"
                         r"(?:\d{1,2}(?:st|nd|rd|th)?\.?\s+(?:of\s+|de\s+)?(" + MONTH_RE + r")|(" + MONTH_RE + r")\s+\d{1,2}(?:st|nd|rd|th)?)\b(?!\.?,?\s+20\d\d)",
                         t, re.I):
        mo = month_number(m.group(1) or m.group(2))
        if mo:
            y = infer_year(mo)
            if ok(y, mo, m, False):
                return _fmt(y, mo)
    # 2) Monat (+ Jahr) mit Schlüsselwort davor ("ab März 2027", "as of February 2027", "starting September")
    for m in re.finditer(r"(?:\b(?:as of|starting(?: in| from)?|beginning(?: in)?|from|ab|zum|im|in)\s+|" + START_KW + r"[^\n]{0,30}?)\b("
                         + MONTH_RE + r")\.?\b(?:\s*(?:/|or|oder|o|y|und|and|-|–)\s*(?:" + MONTH_RE + r")\.?)?(?:\s+(?:de\s+|of\s+)?(20\d\d))?", t, re.I):
        mo = month_number(m.group(1))
        if not mo or (m.group(1).lower() in ("mar", "mai", "may", "ago", "dic", "ene", "a") and not m.group(2)):
            continue
        if not m.group(2) and not re.search(START_KW, m.group(0), re.I):
            continue  # "in März" ohne Jahr und ohne Start-Wort ist zu unsicher
        y = int(m.group(2)) if m.group(2) else infer_year(mo)
        if ok(y, mo, m, bool(m.group(2))):
            return _fmt(y, mo)
    # 3) Monat Jahr ohne Schlüsselwort, aber im Praktikums-Kontext
    for m in re.finditer(r"\b(" + MONTH_RE + r")\.?\s+(?:de\s+)?(20\d\d)\b", t, re.I):
        ctx = t[max(0, m.start() - 80): m.start()]
        if re.search(r"\b(?:" + MONTH_RE + r")\.?\s*(?:-|–|—|bis|to|until|till|a|al|hasta)\s*$", t[max(0, m.start() - 25): m.start()], re.I):
            continue  # Ende eines Zeitraums ("Jun - Nov 2027"): Beginn steht davor, siehe 3b
        if re.search(r"praktik|intern|start|beginn|ab\b|from|zeitraum|period|inicio|desde|as of", ctx, re.I):
            mo = month_number(m.group(1))
            if mo and ok(int(m.group(2)), mo, m):
                return _fmt(int(m.group(2)), mo)
    # 3b) Beginn eines Zeitraums ("von März bis August 2027")
    r = month_range(t)
    if r:
        y = r[1] or infer_year(r[0])
        if _plausible(y, r[0], ref, bool(r[1])):
            return _fmt(y, r[0])
    # 4) Jahreszeit
    for m in re.finditer(r"\b(" + "|".join(SEASON) + r")\s+(?:of\s+|de\s+)?(20\d\d)\b", t, re.I):
        mo = SEASON[m.group(1).lower()]
        if ok(int(m.group(2)), mo, m):
            return f"{m.group(1).capitalize()} {m.group(2)}", f"{m.group(2)}-{mo:02d}"
    # 5) flexibler Beginn
    if re.search(START_KW + r"\s*(?:date|datum|termin)?\s*[:\-]?\s*(?:is\s+)?(?:flexibel|flexible|nach absprache|nach vereinbarung|"
                 r"negotiable|by arrangement|a convenir|a acordar|flexible start|individuell|jederzeit|anytime|any time|"
                 r"year[- ]round|ganzjährig|laufend)", t, re.I) or \
            re.search(r"(?:flexible[rn]? (?:start|einstieg|beginn|eintrittstermin|startdatum|starttermin)|"
                      r"start(?:termin|datum)? (?:ist |is )?(?:flexibel|flexible)|fecha de incorporaci[oó]n flexible|"
                      r"(?:einstieg|beginn|start) (?:ist )?(?:jederzeit|ganzjährig|das ganze jahr)|"
                      r"jederzeit (?:möglich|starten|beginnen|einsteigen)|zu jedem (?:monat|zeitpunkt)|"
                      r"(?:start|beginn) nach (?:absprache|vereinbarung)|nach absprache (?:ab|zum|starten|beginnen)|"
                      r"(?:ganzjährig|laufend|fortlaufend|rolling basis|all year round|throughout the year)|"
                      r"(?:internship|praktikum|start|begin)[^.\n]{0,30}(?:at any time|jederzeit|zu jedem zeitpunkt|any month))", t, re.I):
        return "flexibel", None
    # 6) ab sofort
    if re.search(r"ab sofort|asap|as soon as possible|immediately|immediate start|lo antes posible|"
                 r"incorporación inmediata|nächstmöglich|zum nächstmöglichen|so bald wie möglich|"
                 r"schnellstmöglich|baldmöglichst|start now|right away", t, re.I):
        return "ab sofort", f"{today.year:04d}-{today.month:02d}"
    # 7) Titel nennt nur Saison/Jahr: "Summer Internship 2027", "L’Oréal Internship 2027", "2027 Intern – Finance"
    tt = title or ""
    ym = re.search(r"(?:intern(?:ship)?s?|praktik\w*|pr[aá]cticas|placement|programm?e?|stage|beca)\W{0,25}(20\d\d)\b|"
                   r"\b(20\d\d)\W{0,4}(?:summer\s+)?(?:intern(?:ship)?|praktik\w*|placement|pr[aá]cticas)", tt, re.I)
    if ym:
        y = int(ym.group(1) or ym.group(2))
        if today.year <= y <= today.year + 2:
            sm = re.search(r"\b(summer|sommer|spring|frühjahr|autumn|fall|herbst)\b", tt, re.I) or \
                re.search(r"\b(summer|sommer)[- ]?(?:intern|internship|praktikum|program)", t[:4000], re.I)
            if sm:
                mo = SEASON[sm.group(1).lower()]
                if y * 12 + mo >= today.year * 12 + today.month:
                    return f"{sm.group(1).capitalize()} {y}", f"{y}-{mo:02d}"
            return f"{y}", None
    return KA, None


# --------------------------------------------------------------------------- Arbeitsmodell
HYBRID_TECH = re.compile(r"\s*-?\s*(?:cloud|fahrzeug|antrieb|vehicle|engine|car|it\b|infrastru|technolog|system|electric|elektr|"
                         r"solution|lösung|app|mobil|motor|power|bus|truck|lkw|drive|energ|battery|batter|modul|chip|"
                         r"integration|architekt|architect|environment|umgebung|landschaft|work ?load|platform|plattform|"
                         r"event|veranstalt|format des events|learning|lern)", re.I)


MODELL_LABEL = re.compile(
    r"(?:workplace type|work ?site|remote type|work model|working model|work arrangement|location type|arbeitsmodell|"
    r"arbeitsform|modalidad(?: de trabajo)?|tipo de trabajo|job type|remote status)\s*[:|]?\s*"
    r"(fully on-?site|on-?site|onsite|in[- ]office|office[- ]based|hybrid|h[ií]brid[oa]?|fully remote|remote|remoto|"
    r"teletrabajo|presencial|vor ort|präsenz|mobil)", re.I)
SIMILAR = re.compile(r"\n\s*(?:similar jobs|ähnliche (?:jobs|stellen)|recommended jobs|weitere stellen|other jobs|related jobs|"
                     r"jobs you may like|more jobs|vergleichbare stellen|empleos similares|zuletzt angesehene)\b", re.I)


def strip_similar(text: str) -> str:
    """Schneidet "Ähnliche Stellen"-Listen am Seitenende ab (deren Start- und Ortsangaben gehören zu anderen Anzeigen)."""
    m = SIMILAR.search(text or "", 300)
    return text[:m.start()] if m else (text or "")


def guess_modell(text: str, locations: list[str] | None = None) -> str:
    t = (text or "").lower()
    loc = " ".join(locations or []).lower()
    m = MODELL_LABEL.search(t)  # ausdrückliches Feld ("Workplace type: Onsite", "Arbeitsmodell: hybrid") geht vor
    if m:
        v = m.group(1)
        if re.match(r"h[yí]brid", v) or v == "mobil":
            return "Hybrid"
        if re.match(r"fully remote|remote|remoto|teletrabajo", v):
            return "Remote"
        return "Präsenz"
    if re.search(r"\bremote\b", loc) and not re.search(r"\bhybrid", loc):
        return "Remote"
    if re.search(r"\bhybrid", loc):
        return "Hybrid"
    if re.search(r"100\s?% remote|fully remote|vollständig remote|komplett remote|remote-first|100\s?% teletrabajo|"
                 r"work from anywhere|fully[- ]distributed|100\s?% mobil|ortsunabhängig|(?:arbeitsmodell|work model|"
                 r"modalidad)\s*:?\s*(?:remote|remoto|teletrabajo)\b", t):
        return "Remote"
    m4 = re.search(r"on[- ]?site (?:at least |minimum (?:of )?)?(\d|four|three|two|vier|drei|zwei) days", t)
    if m4 and m4.group(1) not in ("5", "five"):
        return "Hybrid"
    pm = re.search(r"präsenz vor ort (?:ist )?(?:erforderlich|notwendig|gewünscht)|anwesenheit vor ort (?:ist )?(?:erforderlich|notwendig)|"
                   r"(?:presence|attendance) (?:on[- ]?site|in the office) (?:is )?(?:required|mandatory)|"
                   r"(?:must|need to) (?:be|work) (?:on[- ]?site|in the office) (?:full[- ]time|5 days|every day)", t)
    if pm:
        # "Präsenz vor Ort ist erforderlich (teilweise mobiles Arbeiten nach Absprache möglich)" ist hybrid
        return "Hybrid" if re.search(r"teilweise|mobil|remote|home|hybrid", t[pm.end(): pm.end() + 70]) else "Präsenz"
    hybrid = [m for m in re.finditer(r"\bhybrid\w*", t)
              if re.fullmatch(r"hybrid(?:e[snrm]?|ly|arbeit\w*|modell\w*|work\w*|office\w*)?", m.group(0))
              and not HYBRID_TECH.match(t[m.end(): m.end() + 25])]
    if hybrid or re.search(r"mobile[sn]? arbeit|mobil(?:es)? zu arbeiten|mobile work|teilweise remote|teilweise mobil|"
                           r"(?<!the )(?<!uk )home[ -]?office(?!'s| visa| eligib)|work from home|working from home|wfh\b|teletrabajo|"
                           r"remote[- ]work(?:ing)? (?:option|possible|days?|policy)|remote-anteil|remote-tage|remote möglich|"
                           r"remote option|flexible[sn]? arbeiten|flexibler arbeitsort|flexible arbeitsorte|"
                           r"flexible (?:working|work arrangements?|workplace|work location)|work remotely (?:up to|for|\d)|"
                           r"days? (?:per|a) week (?:from home|remote|in (?:the|our) office)|"
                           r"(?:\d|two|three|four|zwei|drei|vier) (?:days?|tage) (?:per week |pro woche |die woche )?(?:in (?:the|our) office|im büro|vor ort)|"
                           r"remoto parcial|semipresencial|trabajo flexible|modelo h[ií]brido|smart working|"
                           r"half (?:of (?:the|their|your) )?time (?:at|in) the office|(?:at|in) the office and (?:half )?(?:working )?remote|"
                           r"(?:\d|two|three|zwei|drei) (?:days?|tage) (?:per week |pro woche )?(?:remote|from home|im home ?office|mobil)|"
                           r"(?:arbeitsmodell|work model|modalidad)\s*:?\s*h[yí]brid", t):
        return "Hybrid"
    if re.search(r"\bon-?site (?:role|position|internship|work|only|presence|attendance|job)|"
                 r"(?:role|position|internship|job) is (?:based )?on-?site|fully on-?site|100\s?% on-?site|"
                 r"in-office|office-based|in (?:the|our) office (?:5|five) days|(?:5|five) days (?:a|per) week in (?:the|our) office|"
                 r"100\s?% (?:on-?site|präsenz|presencial|vor ort)|präsenzpflicht|präsenztätigkeit|"
                 r"(?:ausschließlich|vollständig|komplett|nur) vor ort|tätigkeit vor ort|arbeit vor ort|vor ort im büro|"
                 r"vor ort in unserem|an unserem standort vor ort|presencial(?:idad)? (?:100|total|completa)|"
                 r"(?:arbeitsmodell|work model|modalidad)\s*:?\s*(?:on-?site|präsenz|vor ort|presencial)|"
                 r"no (?:remote|home ?office)|kein (?:home ?office|mobiles arbeiten)|not (?:a )?remote|"
                 r"working model:? on-?site|\bpresencial\b|in-person (?:office )?presence|requires? (?:full[- ]time )?in-person|"
                 r"fully in[- ]office|in office (?:5|five) days", t):
        return "Präsenz"
    return KA
