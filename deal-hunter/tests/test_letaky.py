"""Testy čítania letákov: výpočtová kontrola, čerstvosť, podmienené ceny."""

from datetime import date

import letaky_parser as lp
from scrapers.letaky import je_cerstvy, platnost_letaku

STRANA = """Mandarínky
voľné, 1 kg
139
259
-46 %
Clever
zemiaky
prané, balené
5 kg/1 bal.
1 kg = 0,658 €
329
449
-26 %
Tatra Salko zahustené mlieko
cena za 1 ks pri kúpe od 2 ks
149
219
-31 %
Zlý riadok
199
259
-60 %
"""


def test_cita_polozky_a_ceny():
    p = {x.nazov: x for x in lp.poloziek_zo_strany(STRANA)}
    m = next(x for n, x in p.items() if n.startswith("Mandarínky"))
    assert (m.cena, m.povodna, m.zlava) == (1.39, 2.59, 46)


def test_jednotkova_cena_musi_sediet():
    z = next(x for x in lp.poloziek_zo_strany(STRANA) if "zemiaky" in x.nazov)
    assert z.cena == 3.29                    # 3,29 / 5 kg = 0,658 €/kg


def test_podmienena_cena_sa_zahodi():
    assert not any("Salko" in x.nazov for x in lp.poloziek_zo_strany(STRANA))


def test_nesediaca_zlava_sa_zahodi():
    # 1,99 z 2,59 je -23 %, nie -60 %
    assert not any("Zlý" in x.nazov for x in lp.poloziek_zo_strany(STRANA))


def test_platnost_a_cerstvost():
    t = "Leták platí od stredy 9. 12. do utorka 15. 12. 2026. www.billa.sk"
    pl = platnost_letaku(t)
    assert pl == (date(2026, 12, 9), date(2026, 12, 15))
    assert je_cerstvy(pl, date(2026, 12, 11))           # ešte 4 dni
    assert not je_cerstvy(pl, date(2026, 12, 15))       # dnes končí
    assert not je_cerstvy(None)


def test_leták_cez_novy_rok():
    pl = platnost_letaku("platí od stredy 30. 12. do utorka 5. 1. 2027")
    assert pl == (date(2026, 12, 30), date(2027, 1, 5))
