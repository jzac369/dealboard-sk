"""
Zdroj: letáky reťazcov (týždenný lov, bez umelej inteligencie).

Spúšťa sa raz týždenne (LETAKY_LOV=true). Postup pre každý reťazec:
  1. nájde aktuálny leták (odkaz zo stránky reťazca),
  2. overí, že je čerstvý - platí ešte aspoň ďalšie dva dni,
  3. prečíta položky a každú overí výpočtom (letaky_parser).
Trhovú kontrolu (je to naozaj najnižšia cena?) robí main.py potom,
rovnako ako pri iných zdrojoch.

Reťazce: BILLA (PDF cez Publitas) a Fresh (PDF z ich stránky). Kaufland a
Lidl sa bez rozpoznávania obrazu čítať nedajú (rozdrobený text, obrázky).

Najlacnejšie je tu "najlacnejšie medzi reťazcami v tomto týždni": položka
postúpi, len ak ju vieme porovnať s rovnakým produktom z iného letáku
a nikde nie je lacnejšia (podľa ceny za kg/l).
"""

from __future__ import annotations

import logging
import re
import tempfile
from datetime import date, datetime, timedelta
from typing import Optional

import requests

import config
import letaky_parser
from models import DealCandidate
from scrapers.base import BaseScraper

logger = logging.getLogger(__name__)

BILLA_STRANKA = "https://www.billa.sk/letaky-a-akcie/aktualny-letak"
_PUBLITAS = re.compile(r"https://view\.publitas\.com/[^\"'\\ ]+?\.pdf")
# "platí od stredy 9. 12. do utorka 15. 12. 2026"
_PLATI = re.compile(
    r"platí\s+od\s+\w+\s+(\d{1,2})\.\s?(\d{1,2})\.\s+do\s+\w+\s+(\d{1,2})\.\s?(\d{1,2})\.\s?(\d{4})",
    re.I)
MAX_VELKOST_PDF = 300 * 1024 * 1024
MIN_DNI_PLATNOSTI = 2                       # leták, čo dnes-zajtra končí, nestojí za deal


def platnost_letaku(text_prvej_strany: str) -> Optional[tuple[date, date]]:
    """(od, do) z textu prvej strany letáku alebo None."""
    m = _PLATI.search(text_prvej_strany.replace("\n", " "))
    if not m:
        return None
    d1, m1, d2, m2, rok = (int(x) for x in m.groups())
    try:
        koniec = date(rok, m2, d2)
        # Začiatok môže byť v predošlom roku (leták cez Nový rok).
        zaciatok = date(rok - (1 if m1 > m2 else 0), m1, d1)
    except ValueError:
        return None
    return zaciatok, koniec


def je_cerstvy(platnost: Optional[tuple[date, date]], dnes: Optional[date] = None) -> bool:
    if not platnost:
        return False
    dnes = dnes or date.today()
    od, do = platnost
    return od <= dnes + timedelta(days=1) and do >= dnes + timedelta(days=MIN_DNI_PLATNOSTI)


def _stiahni_pdf_strany(url: str) -> list[str]:
    import pypdf

    with tempfile.NamedTemporaryFile(suffix=".pdf") as tmp:
        stiahnute = 0
        with requests.get(url, stream=True, timeout=60,
                          headers={"User-Agent": config.USER_AGENT}) as r:
            r.raise_for_status()
            for kus in r.iter_content(1024 * 256):
                stiahnute += len(kus)
                if stiahnute > MAX_VELKOST_PDF:
                    raise RuntimeError("PDF letáku je neočakávane veľké")
                tmp.write(kus)
        tmp.flush()
        reader = pypdf.PdfReader(tmp.name)
        return [(p.extract_text() or "") for p in reader.pages]


class LetakyScraper(BaseScraper):
    source_name = "letaky"

    def fetch_candidates(self) -> list[DealCandidate]:
        out: list[DealCandidate] = []
        for nazov, fn in (("BILLA", self._billa), ("FRESH", self._fresh)):
            try:
                out.extend(fn())
            except Exception as e:                  # jeden reťazec nezhodí ostatné
                logger.warning("Leták %s sa nepodarilo spracovať: %s", nazov, e)
        return najlacnejsie_medzi_retazcami(out)

    def _billa(self) -> list[DealCandidate]:
        import http_client

        html = http_client.get(BILLA_STRANKA, check_robots=True) or ""
        odkazy = list(dict.fromkeys(_PUBLITAS.findall(html)))
        if not odkazy:
            logger.warning("BILLA: na stránke nie je odkaz na leták")
            return []
        strany = _stiahni_pdf_strany(odkazy[0])
        platnost = platnost_letaku(strany[0] if strany else "")
        if not je_cerstvy(platnost):
            logger.info("BILLA: leták nie je čerstvý (platnosť %s) - preskakujem", platnost)
            return []
        polozky = letaky_parser.poloziek_z_letaku(strany)
        logger.info("BILLA: leták %s - %s, položiek %d", platnost[0], platnost[1], len(polozky))
        platne_do = platnost[1].strftime("%d.%m.%Y")
        return [
            DealCandidate(
                title=p.nazov, deal_price=p.cena, original_price=p.povodna,
                explicit_discount_percent=p.zlava, url=BILLA_STRANKA, source="letak-billa",
                store="BILLA", category_hint="potraviny", valid_until=platne_do,
                description=f"Akcia z letáku BILLA, platí do {platne_do} alebo do vypredania zásob.",
            )
            for p in polozky
        ]

    def _fresh(self) -> list[DealCandidate]:
        import http_client

        html = http_client.get(FRESH_STRANKA, check_robots=True) or ""
        out: list[DealCandidate] = []
        videne: set[tuple[str, float]] = set()
        for od, do, nid in _FRESH_LETAKY.findall(html):
            try:
                platnost = (datetime.strptime(od, "%d.%m.%Y").date(), datetime.strptime(do, "%d.%m.%Y").date())
            except ValueError:
                continue
            if not je_cerstvy(platnost):
                logger.info("FRESH: leták %s nie je čerstvý (%s) - preskakujem", nid, platnost)
                continue
            strany = _stiahni_pdf_strany(f"https://ifresh.sk/newsletters/{nid}/download")
            polozky = letaky_parser.poloziek_fresh(strany)
            logger.info("FRESH: leták %s - %s, položiek %d", nid, platnost[1], len(polozky))
            for p in polozky:
                kluc = (p.nazov, p.cena)
                if kluc in videne:                      # regionálne letáky sa prekrývajú
                    continue
                videne.add(kluc)
                out.append(DealCandidate(
                    title=p.nazov, deal_price=p.cena, original_price=p.povodna,
                    explicit_discount_percent=p.zlava, url=FRESH_STRANKA, source="letak-fresh",
                    store="Fresh", category_hint="potraviny", valid_until=platnost[1].strftime("%d.%m.%Y"),
                    description=f"Akcia z letáku Fresh, platí do {platnost[1].strftime('%d.%m.%Y')} alebo do vypredania zásob.",
                ))
        return out


FRESH_STRANKA = "https://ifresh.sk/newsletters"
# "Platné 10.12.2026 - 16.12.2026 <a href="/newsletters/362/pdf""
_FRESH_LETAKY = re.compile(
    r"Platné\s+(\d{2}\.\d{2}\.\d{4})\s*-\s*(\d{2}\.\d{2}\.\d{4}).{0,600}?/newsletters/(\d+)/(?:pdf|download)",
    re.S)


# ── Porovnanie medzi reťazcami ────────────────────────────────────────
_STOP = {"cena", "balene", "balenie", "vybrane", "druhy", "rozne", "kus", "bal", "viac"}


def _tokeny_produktu(nazov: str) -> set[str]:
    import trh
    return {t for t in trh.tokeny(nazov) if len(t) > 2 and t not in _STOP}


def _cena_za_jednotku(c: DealCandidate) -> Optional[float]:
    """Cena za kg alebo l, ak sa dá z názvu zistiť gramáž; inak None."""
    m = letaky_parser._GRAMAZ.search(c.title)
    if not m:
        return None
    mnozstvo = float(m.group(2).replace(",", ".")) * int(m.group(1) or 1)
    unit = m.group(3).lower()
    v = mnozstvo / (1000 if unit in ("g", "ml") else 1)
    return round(c.deal_price / v, 3) if v > 0 else None


def najlacnejsie_medzi_retazcami(kandidati: list[DealCandidate]) -> list[DealCandidate]:
    """Ponechá položky, ktoré majú rovnaký produkt v inom reťazci a nie sú drahšie."""
    info = [(c, _tokeny_produktu(c.title), _cena_za_jednotku(c)) for c in kandidati]
    vyhra: list[DealCandidate] = []
    for c, tk, jedn in info:
        if jedn is None or len(tk) < 2:
            continue
        protivahy = []
        for d, tk2, jedn2 in info:
            if d.store == c.store or jedn2 is None or len(tk2) < 2:
                continue
            if len(tk & tk2) / min(len(tk), len(tk2)) >= 0.75:
                protivahy.append(jedn2)
        if protivahy and jedn <= min(protivahy):
            c.trh = {"najnizsia": min([jedn] + protivahy), "obchodov": 1 + len(protivahy),
                     "zdroj": "letáky reťazcov", "porovnane": date.today().isoformat(), "zhoda": 1.0}
            vyhra.append(c)
    logger.info("Porovnanie reťazcov: %d z %d položiek je najlacnejších", len(vyhra), len(kandidati))
    return vyhra
