"""
Čítanie akciových položiek z textu letáku (PDF) bez umelej inteligencie.

Formát letáku BILLA: každá položka má v texte cenovku v tvare
    139        <- nová cena 1,39 € (halierová časť je v PDF zapísaná vedľa)
    259        <- pôvodná cena 2,59 €
    -46 %      <- zľava
a názov so gramážou pred ňou. Poradie riadkov v PDF je ale premiešané,
preto každú položku overujeme výpočtom: zľava musí sedieť s oboma cenami
a "1 kg = X €" (ak je uvedené) musí sedieť s cenou a gramážou. Položka,
ktorá neprejde, sa zahodí - radšej menej dealov než zlá cena.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Optional

_CENA = re.compile(r"^(\d{2,4})\s*$")
_ZLAVA = re.compile(r"^-\s?(\d{1,2})\s?%\s*$")
_PODMIENKA = re.compile(
    r"pri\s+kúpe\s+od|pri\s+nákupe\s+od|platí\s+len|s\s+kartou|BILLA\s+Bonus\s+(?:klub|karta)|"
    r"len\s+pre\s+členov|pre\s+držiteľov", re.I)
_JEDNOTKOVA = re.compile(r"1\s*(kg|l)\s*=\s*([\d.,]+)\s*€", re.I)
_GRAMAZ = re.compile(
    r"(?:(\d+)\s*[x×]\s*)?(\d+(?:[.,]\d+)?)\s*(kg|g|ml|l)\b", re.I)

# Riadky, ktoré nie sú súčasťou názvu produktu.
_SUM = re.compile(
    r"^(SUPER\s*$|CENA\s*$|ZĽAVA|predchádzajúca cena|Akciová ponuka neplatí|"
    r"V akciovej ponuke aj|Extra veľk|Veľ\s?ké|Veľký|\*|Platí|Ponuka platí|"
    r"od\s*$|BILLA\s*Bonus|Zľavy sa|\d+\s*ks\s*$|1\s*(kg|l)\s*=)", re.I)


@dataclass
class Polozka:
    nazov: str
    cena: float
    povodna: float
    zlava: int
    gramaz: str = ""
    strana: int = 0


def _eur(token: str) -> float:
    return int(token) / 100


def _vycisti_nazov(riadky: list[str]) -> str:
    cisté = []
    for r in riadky:
        r = r.strip()
        if not r or _SUM.search(r):
            continue
        if _JEDNOTKOVA.search(r) or re.fullmatch(r"[\d\s.,€-]+", r):
            continue
        cisté.append(r)
    nazov = " ".join(cisté)
    return re.sub(r"\s+", " ", nazov).strip(" ,-")


def _jednotkova_cena_sedi(cena: float, text: str) -> bool:
    """Ak je v bloku '1 kg = X €' aj gramáž, výsledok musí zhruba sedieť."""
    j = _JEDNOTKOVA.search(text)
    g = None
    for m in _GRAMAZ.finditer(text):
        g = m
        break
    if not j or not g:
        return True                       # nemáme čo porovnať - neodmietame
    try:
        jedn = float(j.group(2).replace(",", "."))
        mnozstvo = float(g.group(2).replace(",", "."))
        kusov = int(g.group(1) or 1)
    except ValueError:
        return True
    unit = g.group(3).lower()
    kg = mnozstvo * kusov / (1000 if unit in ("g", "ml") else 1)
    if kg <= 0:
        return True
    vypocet = cena / kg
    return abs(vypocet - jedn) / jedn <= 0.06


def poloziek_zo_strany(text: str, cislo_strany: int = 0) -> list[Polozka]:
    riadky = [r for r in text.splitlines()]
    vysledok: list[Polozka] = []
    hranica = 0                            # kde končí predošlá položka
    i = 0
    while i < len(riadky) - 2:
        a, b, c = riadky[i].strip(), riadky[i + 1].strip(), riadky[i + 2].strip()
        ma, mb, mc = _CENA.match(a), _CENA.match(b), _ZLAVA.match(c)
        if not (ma and mb and mc):
            i += 1
            continue
        nova, stara, pct = _eur(ma.group(1)), _eur(mb.group(1)), int(mc.group(1))
        blok = riadky[hranica:i]
        # Jednotková cena a gramáž môžu byť aj za cenovkou (do ďalšej položky).
        # Za cenovkou berieme len riadok s jednotkovou cenou, nie názov
        # ďalšej položky (jej podmienky by sa pripísali tejto).
        dalsi = " ".join(r for r in riadky[i + 3:i + 5] if _JEDNOTKOVA.search(r))
        text_bloku = " ".join(blok[-6:]) + " " + dalsi
        i += 3
        hranica = i
        if not (0 < nova < stara) or stara > 400:
            continue
        # Podmienená cena (kúpa od 2 ks, len určitý deň, s kartou) nie je
        # cena, ktorú zaplatí každý - taký deal by klamal.
        if _PODMIENKA.search(text_bloku):
            continue
        # zľava musí sedieť s cenami (zaokrúhlenie letáku býva ±1 %)
        if abs(round((1 - nova / stara) * 100) - pct) > 1:
            continue
        if not _jednotkova_cena_sedi(nova, text_bloku):
            continue
        nazov = _vycisti_nazov(blok[-5:])
        if len(nazov) < 4:
            continue
        g = _GRAMAZ.search(nazov)
        vysledok.append(Polozka(nazov, nova, stara, pct, g.group(0) if g else "", cislo_strany))
    return vysledok


def poloziek_z_letaku(strany: list[str]) -> list[Polozka]:
    out: list[Polozka] = []
    for n, t in enumerate(strany, 1):
        out.extend(poloziek_zo_strany(t, n))
    return out


# ── FRESH ────────────────────────────────────────────────────────────
# Text leták Fresh je čistý: názov, na konci riadku nová cena a ďalší
# riadok "-21/percent.smcp6,99 €" (zľava a pôvodná cena), potom "5,49 €/kg".
_FRESH_ZLAVA = re.compile(r"^-\s?(\d{1,2})/percent\.smcp\s*([\d]+[.,]\d{2})\s*€", re.I)
_FRESH_CENA_NA_KONCI = re.compile(r"(?:^|\s)(\d{1,3}[.,]\d{2})\s*$")
_FRESH_JEDNOTKOVA = re.compile(r"^[\d\s.,]+€\s*/\s*(kg|l|ks|100\s?g)\b", re.I)
_FRESH_SUM = re.compile(r"^(\*|cena za\b|CHUTNÉ|MÄSOVÉ|NAŠE ZNAČKY|ZĽAVA|Platí|platí|Fresh|FRESH)", re.I)


def poloziek_fresh(strany: list[str]) -> list[Polozka]:
    out: list[Polozka] = []
    for n, text in enumerate(strany, 1):
        riadky = [r.strip() for r in text.splitlines()]
        hranica = 0
        for i, r in enumerate(riadky):
            m = _FRESH_ZLAVA.match(r)
            if not m or i == 0:
                continue
            pct = int(m.group(1))
            stara = float(m.group(2).replace(",", "."))
            cena_m = _FRESH_CENA_NA_KONCI.search(riadky[i - 1])
            blok_start = hranica
            hranica = i + 1
            if i + 1 < len(riadky) and _FRESH_JEDNOTKOVA.match(riadky[i + 1]):
                hranica = i + 2
            if not cena_m:
                continue
            nova = float(cena_m.group(1).replace(",", "."))
            if not (0 < nova < stara) or abs(round((1 - nova / stara) * 100) - pct) > 1:
                continue
            nazov_riadky = riadky[blok_start:i - 1] + [riadky[i - 1][:cena_m.start()].strip()]
            cisté = [x for x in nazov_riadky if x and not _FRESH_SUM.match(x)
                     and not _FRESH_JEDNOTKOVA.match(x)]
            nazov = re.sub(r"\s+", " ", " ".join(cisté[-4:])).strip(" ,-*")
            if len(nazov) < 4:
                continue
            g = _GRAMAZ.search(nazov)
            out.append(Polozka(nazov, nova, stara, pct, g.group(0) if g else "", n))
    return out
