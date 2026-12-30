# %% Importy
"""Backtesting premii za zmienność.

W VS Code wykonaj najpierw komórki od importów do przygotowania głównych danych.
Przed wybraną analizą uruchom też komórki przygotowawcze z jej numerem.
Na przykład sekcja 2 korzysta z przygotowania do sekcji 1–2 oraz 2–3.
Przed sekcją 13 wykonaj sekcję 9, która ustala obie próby ofert.
Sekcja 14 zapisuje wyniki testu i analiz do Excela i PDF. Uruchom ją na końcu.
"""

import math
import statistics as stat
from datetime import date, datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import chi2

from szablon_pdf import generuj_pdf


# %% Konfiguracja
# W trybie HPR zakres wycen podają bezpośrednio pliki SQL 1–3.
SYMULACJA = True
ROK = 2026
SYMULACJA_OD = date(ROK, 1, 1)
SYMULACJA_DO = date(ROK, 12, 31)
AKCEPTACJE_DO = None  # Domyślnie wczoraj w HPR, pełna obserwacja w symulacji.
PLIK_PERCENTYLI = "UZUPELNIJ_SCIEZKE/zmiennosc_bzrr.xlsx"
POLACZENIE = "Driver={SQL Server};Server=UZUPELNIJ_SERWER;Database=UZUPELNIJ_BAZE_FC;Trusted_Connection=yes;"

WOLUMEN = "Wolumen_razem_MWh"
KWOTY = ["Koszt_poczatkowy_PLN", "Koszt_FC_PLN", "Premia_PLN"]
OKRES = "Liczba_dni_wanoci_oferty"
KLUCZ_WYCENY = ["Nr_Oferty", "Data_wyceny", "Rodzaj_oferty", "Podrodzaj", OKRES, "TerminWaznosciOferty"]

# Profil wyceny i odpowiadające mu produkty FC obejmują 49 miesięcy.
KOLUMNY_FC = {}
for miesiac in pd.date_range(date(ROK, 1, 1), periods=49, freq="MS"):
    KOLUMNY_FC[f"{miesiac:%Y%m}_MWh"] = f"M{miesiac:%m_%y}"

# Ustaw 1, aby uwzględnić wszystkie dni z ofertami. Ten sam próg stosujemy
# w sekcjach 10 i 11, na obu końcach pary i w każdej grupie ważności osobno.
MIN_OFERT_DZIENNIE = 2


# %% Symulacja lub pobranie danych z SQL Server
def koszt_fc(dane, krzywe):
    """W symulacji SQL 1 i 2 wycenia profil oferty lub PPG na dzień wygaśnięcia."""
    daty = dane["TerminWaznosciOferty"].dt.normalize()
    # reindex układa ceny w kolejności wycen, także gdy kilka ofert wygasa tego samego dnia.
    ceny = krzywe[list(KOLUMNY_FC.values())].reindex(daty).to_numpy(dtype=float)
    mwh = dane[list(KOLUMNY_FC)].fillna(0).to_numpy(dtype=float)
    # Brak ceny ma znaczenie tylko w miesiącach z dostawą. axis=1 sumuje miesiące.
    return np.where(mwh == 0, 0, mwh * ceny).sum(axis=1)


def symuluj():
    """Generuje dane do wszystkich analiz w układzie czterech zapytań SQL i arkusza percentyli."""
    miesiace = pd.to_datetime([m[:6] for m in KOLUMNY_FC], format="%Y%m")
    if not (SYMULACJA_OD.year == SYMULACJA_DO.year == ROK and SYMULACJA_OD <= SYMULACJA_DO):
        raise ValueError("Zakres symulacji musi mieścić się w roku analizy i mieć poprawną kolejność.")
    start, stop = pd.Timestamp(SYMULACJA_OD), pd.Timestamp(SYMULACJA_DO) + pd.Timedelta(days=1)
    rng = np.random.default_rng(42)  # Stałe ziarno generatora NumPy.
    n = 3000  # Liczba ofert przed podziałem na pozycje.

    # Dzienne krzywe cenowe dla całego horyzontu dostaw.
    # Symulacja zakłada cenę początkową 450 PLN/MWh i zmienność dzienną 4 PLN/MWh.
    Data = pd.date_range(f"{ROK}-01-01", f"{ROK}-12-31")
    # cumsum kumuluje dzienne zmiany ceny. Cosinus dodaje sezonowość miesiąca
    # dostawy, a ostatni składnik wprowadza osobne wahania dla każdego produktu FC.
    curve_M = pd.DataFrame(
        450 + rng.normal(0, 4, len(Data)).cumsum()[:, None]
        + 25 * np.cos(2 * np.pi * (miesiace.month.to_numpy() - 1) / 12)
        + rng.normal(0, 1, (len(Data), len(miesiace))),
        index=Data,
        columns=list(KOLUMNY_FC.values()),
    ).round(2).rename_axis("Data")

    # Symulacja trzeciego arkusza. Założone percentyle według liczby dni.
    zmiennosc = pd.DataFrame({
        "LiczbaDni": [1, 2, 3, 5, 7, 14],
        "Percentyle": [0.90, 0.90, 0.95, 0.95, 0.99, 0.99],
    })

    # Generujemy wyłącznie rekordy zgodne z filtrem wycen.
    Liczba_dni_wanoci_oferty = rng.choice(zmiennosc["LiczbaDni"], size=n)
    # Zostawiamy na końcu roku zapas na wygaśnięcie najdłuższej oferty.
    Data_wyceny = rng.choice(Data[:-zmiennosc["LiczbaDni"].max()], size=n)
    pozycje = pd.DataFrame({
        "Nr_Oferty": [f"SYM-{x:06d}" for x in range(1, n + 1)],
        "Data_wyceny": Data_wyceny,
        "Rodzaj_oferty": rng.choice(["Przedłużenie", "Stała"], size=n),
        "Podrodzaj": rng.choice(["Standard", "Konsolidacja"], size=n, p=[0.8, 0.2]),
        "Liczba_dni_wanoci_oferty": Liczba_dni_wanoci_oferty,
        "TerminWaznosciOferty": Data_wyceny + pd.to_timedelta(Liczba_dni_wanoci_oferty, unit="D"),
    })

    # Osobny generator identyfikatorów nie zmienia cen, dat ani profili dostawy.
    # Część klientów wraca częściej. Każdy z nich ma do trzech stałych PPG.
    rng_proby = np.random.default_rng(2025)
    pula = np.arange(1, 1801)
    czestosc = pula ** (-.8)
    klienci = rng_proby.choice(pula, size=n, p=czestosc / czestosc.sum())
    pozycje["NIP"] = [f"SYM-NIP-{nr:04d}" for nr in klienci]

    # repeat powiela dane oferty dla każdej pozycji. Od tej chwili n oznacza liczbę pozycji.
    pozycje = pozycje.loc[
        pozycje.index.repeat(rng.integers(1, 4, size=n))
    ].reset_index(drop=True)
    n = len(pozycje)
    # PPG może powracać w różnych ofertach tego samego klienta.
    numer_ppg = pozycje.groupby("Nr_Oferty").cumcount() + 1
    pozycje["Nr_PPG"] = pozycje["NIP"] + "-PPG-" + numer_ppg.astype(str)
    pozycje["Taryfa"] = rng.choice(["C11", "C21", "B23"], size=n)

    # Pierwszy miesiąc dostawy następuje po wygaśnięciu oferty.
    # Dostawy trwają 12, 24 lub 36 miesięcy, a poza nimi wolumen wynosi zero.
    termin = pozycje["TerminWaznosciOferty"]
    koniec_dostaw = termin.dt.to_period("M") + rng.choice([12, 24, 36], size=n)
    # [:, None] układa daty w kolumnie. NumPy porównuje każdą pozycję z każdym
    # miesiącem i tworzy tabelę wartości True/False o wymiarach pozycje × miesiące.
    dostawa = (
        (miesiace.to_numpy() > termin.to_numpy()[:, None])
        & (miesiace.to_numpy() <= koniec_dostaw.dt.to_timestamp().to_numpy()[:, None])
    )
    suma_wolumenu = pd.DataFrame(
        dostawa * rng.uniform(0.8, 1.2, dostawa.shape) * rng.uniform(5, 200, (n, 1)),
        columns=list(KOLUMNY_FC),
    ).round(3)
    pozycje["Wolumen_razem_MWh"] = suma_wolumenu.sum(axis=1).round(3)

    # Po to_numpy() mnożymy kolumny według pozycji. Obie macierze mają tę samą kolejność
    # miesięcy. Suma w wierszu daje koszt w PLN, a podzielenie go przez MWh daje cenę jednostkową.
    sredniowazona_cena = (
        suma_wolumenu.to_numpy() * curve_M.loc[pozycje["Data_wyceny"]].to_numpy()
    ).sum(axis=1)
    pozycje["K_Zakup_TGE_PLNzaMWh"] = (
        sredniowazona_cena / pozycje["Wolumen_razem_MWh"]
    ).round(2)
    # map dobiera percentyl do liczby dni, a inv_cdf przelicza go na kwantyl rozkładu
    # normalnego. W symulacji premia rośnie z pierwiastkiem z liczby dni.
    pozycje["K_Zmiennosc_PLNzaMWh"] = (
        pozycje["Liczba_dni_wanoci_oferty"]
        .map(zmiennosc.set_index("LiczbaDni")["Percentyle"])
        .map(stat.NormalDist().inv_cdf)
        * 4 * np.sqrt(pozycje["Liczba_dni_wanoci_oferty"])
    ).round(2)
    pozycje = pd.concat([pozycje, suma_wolumenu], axis=1)

    pozycje = pozycje[pozycje["Data_wyceny"].between(start, stop, inclusive="left")].copy()
    # SQL 1: najpierw sumujemy profile i kwoty. Zachowujemy zaokrąglenia cen.
    wyceny = pozycje.drop(columns=["Taryfa", "NIP", "Nr_PPG"])
    wyceny["Koszt_poczatkowy_PLN"] = wyceny.pop("K_Zakup_TGE_PLNzaMWh") * wyceny[WOLUMEN]
    wyceny["Premia_PLN"] = wyceny.pop("K_Zmiennosc_PLNzaMWh") * wyceny[WOLUMEN]
    wyceny = wyceny.groupby(KLUCZ_WYCENY, as_index=False).sum()

    wyceny["Koszt_FC_PLN"] = koszt_fc(wyceny, curve_M)
    wyceny["k_zakupu_termin_waznosci_MWh"] = (wyceny["Koszt_FC_PLN"] / wyceny[WOLUMEN]).round(2)
    wyceny["K_Zakup_TGE_PLNzaMWh"] = (wyceny["Koszt_poczatkowy_PLN"] / wyceny[WOLUMEN]).round(2)
    wyceny["K_Zmiennosc_PLNzaMWh"] = (wyceny["Premia_PLN"] / wyceny[WOLUMEN]).round(2)
    wyceny["K_Zakup_TGE_PLNzaMWh_+_premia"] = (
        wyceny["K_Zakup_TGE_PLNzaMWh"] + wyceny["K_Zmiennosc_PLNzaMWh"]
    ).round(2)

    # SQL 2: zachowujemy pozycje oraz pełne kwoty PLN przed agregacją.
    pozycje["Koszt_poczatkowy_PLN"] = pozycje["K_Zakup_TGE_PLNzaMWh"] * pozycje[WOLUMEN]
    pozycje["Koszt_FC_PLN"] = koszt_fc(pozycje, curve_M)
    pozycje["Premia_PLN"] = pozycje["K_Zmiennosc_PLNzaMWh"] * pozycje[WOLUMEN]

    # drop_duplicates zostawia jeden wiersz dla pary data–liczba dni. Opcja many_to_one
    # sprawdza, czy tabela percentyli ma najwyżej jeden wpis dla każdej długości oferty.
    zmiennosc = pd.DataFrame({
        "DataWprowadzenia": wyceny["Data_wyceny"],
        "LiczbaDni": wyceny["Liczba_dni_wanoci_oferty"],
    }).drop_duplicates().merge(zmiennosc, on="LiczbaDni", how="left", validate="many_to_one")
    # Symulacja SQL 3. Szansa akceptacji zależy od udziału premii w cenie początkowej.
    opoznienie = rng_proby.integers(1, wyceny[OKRES] + 1)
    daty_decyzji = wyceny["Data_wyceny"] + pd.to_timedelta(opoznienie, unit="D")
    premia = 100 * wyceny["K_Zmiennosc_PLNzaMWh"] / wyceny["K_Zakup_TGE_PLNzaMWh"]
    szansa = 1 / (1 + np.exp(.60 + .23 * premia))
    decyzje = wyceny[["Nr_Oferty"]].assign(Data_akceptacji=daty_decyzji)
    decyzje = decyzje[rng_proby.random(len(wyceny)) < szansa]
    return wyceny, pozycje, decyzje, curve_M, zmiennosc


if __name__ == "__main__":
    if SYMULACJA:
        sql1, sql2, decyzje, curve_M, zmiennosc = symuluj()
    else:
        import pyodbc

        # W oknie interaktywnym VS Code katalog roboczy może zastąpić __file__.
        katalog = Path(__file__).resolve().parent if "__file__" in globals() else Path.cwd()
        zmiennosc = pd.read_excel(PLIK_PERCENTYLI, sheet_name=2)
        conn = pyodbc.connect(POLACZENIE)
        try:
            daty = ["Data_wyceny", "TerminWaznosciOferty"]
            sql1 = pd.read_sql_query((katalog / "SQL_1_wyceny.sql").read_text(encoding="utf-8-sig"),
                                     conn, parse_dates=daty)
            sql2 = pd.read_sql_query((katalog / "SQL_2_NIP_PPG.sql").read_text(encoding="utf-8-sig"),
                                     conn, parse_dates=daty)
            decyzje = pd.read_sql_query((katalog / "SQL_3_akceptacje.sql").read_text(encoding="utf-8-sig"),
                                        conn, parse_dates=["Data_akceptacji"])
            curve_M = pd.read_sql_query((katalog / "SQL_4_krzywe_FC.sql").read_text(encoding="utf-8-sig"),
                                        conn, parse_dates=["Data"], index_col="Data")
        finally:
            conn.close()


# %% Przygotowanie głównych danych
if __name__ == "__main__":
    # do ewentualnej zmiany - przerywa działanie przy braku FC
    if sql1["k_zakupu_termin_waznosci_MWh"].isna().any() or sql2["Koszt_FC_PLN"].isna().any():
        raise ValueError("Brak ceny FC na dzień wygaśnięcia oferty.")

    # SQL 2 zawiera pozycje PPG. Dla NIP najpierw sumujemy kwoty w ramach oferty.
    miary = [WOLUMEN] + KWOTY
    df_hpr_ppg = sql2[KLUCZ_WYCENY + ["NIP", "Nr_PPG"] + miary].copy()
    # agregacja po NIP (as index = False, żeby NIP pozostał kolumną, a nie indeksem)
    df_hpr_nip = df_hpr_ppg.groupby(KLUCZ_WYCENY + ["NIP"], as_index=False, dropna=False)[miary].sum()
    # Wyliczenie przekroczenia (kolumna logiczna) osobno dla df_ppg i df_nip
    for tabela in (df_hpr_ppg, df_hpr_nip):
        tabela["przekroczenie"] = tabela["Koszt_FC_PLN"] > tabela["Koszt_poczatkowy_PLN"] + tabela["Premia_PLN"]

    # Zestaw kolumn do głównej analizy
    kolumny = KLUCZ_WYCENY + [
        WOLUMEN, "k_zakupu_termin_waznosci_MWh", "K_Zakup_TGE_PLNzaMWh",
        "K_Zmiennosc_PLNzaMWh", "K_Zakup_TGE_PLNzaMWh_+_premia",
    ]
    sql1["TerminWaznosciOferty"] = sql1["TerminWaznosciOferty"].dt.normalize()
    # SQL 3 zwraca najwyżej jedną datę na Nr_Oferty – pierwszą akceptację w okresie ważności.
    # Lewe złączenie zachowuje też oferty bez decyzji. Ich Data_akceptacji to NaT.
    df_wyceny = sql1[kolumny].merge(decyzje, on="Nr_Oferty", how="left")

    # W sekcjach 0, 8, 9 i 13 wcześniejsza akceptacja nie skraca okresu obserwacji.
    dzien_wyceny = df_wyceny["Data_wyceny"].dt.normalize()
    termin = df_wyceny["TerminWaznosciOferty"]
    df_wyceny["pelna_obserwacja"] = termin >= dzien_wyceny
    granica = AKCEPTACJE_DO
    if granica is None and not SYMULACJA:
        granica = date.today() - timedelta(days=1)
    if granica is not None:
        # Porównujemy dni, żeby uwzględnić także decyzje wieczorem w ostatnim dniu.
        granica = pd.Timestamp(granica).normalize()
        po_granicy = df_wyceny["Data_akceptacji"].dt.normalize() > granica
        df_wyceny.loc[po_granicy, "Data_akceptacji"] = pd.NaT
        df_wyceny["pelna_obserwacja"] &= termin <= granica
    df_wyceny["zaakceptowana"] = df_wyceny["Data_akceptacji"].notna()

    # Percentyl zależy od dnia wyceny i liczby dni ważności.
    zmiennosc = zmiennosc.rename(columns={"LiczbaDni": OKRES})
    zmiennosc["Dzień"] = pd.to_datetime(zmiennosc["DataWprowadzenia"]).dt.normalize()
    df_wyceny["Dzień"] = dzien_wyceny
    df_wyceny = df_wyceny.merge(zmiennosc[["Dzień", OKRES, "Percentyle"]].drop_duplicates(),
                               on=["Dzień", OKRES], how="left", validate="many_to_one")
    del df_wyceny["Dzień"]
    if df_wyceny["Percentyle"].isna().any():
        raise ValueError("Uzupełnij percentyle dla wszystkich dni wyceny i okresów ważności.")

    # Zachowujemy znak różnicy cen. Do straty w PLN wliczamy tylko dodatnie nadwyżki.
    df_wyceny["kwota_przekroczenia"] = df_wyceny["k_zakupu_termin_waznosci_MWh"] - df_wyceny["K_Zakup_TGE_PLNzaMWh_+_premia"]
    df_wyceny["przekroczenie"] = df_wyceny["kwota_przekroczenia"] > 0
    df_wyceny["Potencjalna strata [PLN]"] = (
        df_wyceny["kwota_przekroczenia"].clip(lower=0) * df_wyceny[WOLUMEN]
    ).round(2)
    df_wyceny["Quarter"] = df_wyceny["TerminWaznosciOferty"].dt.quarter
    df_wyceny["Year"] = df_wyceny["TerminWaznosciOferty"].dt.year % 100
    df_wyceny["Grupa"] = "q" + df_wyceny["Quarter"].astype(str) + "-" + df_wyceny["Year"].astype(str)
    print("\nWyceny — Ceny, premie i przekroczenia poszczególnych ofert (df_wyceny)",
          df_wyceny.head(), sep="\n")


# %% Test Kupca według kwartału i percentyla
# Dla x ≤ 0 zwracamy umowne zero, żeby nie wywoływać logarytmu poza jego dziedziną.
def safe_log(x):
    return np.log(x) if x > 0 else 0


# Test Kupca porównuje zaobserwowaną częstość przekroczeń z oczekiwaną.
# Dla percentyla 95% oczekujemy przekroczeń w 5% ofert.
def kupiec_test(violations, var_conf_level=0.95):
    n = len(violations)
    x = violations.sum()
    p_hat = x / n if n > 0 else 0
    p = 1 - var_conf_level

    # Ta implementacja pomija próby puste, bez przekroczeń i z samymi przekroczeniami.
    if p_hat in [0, 1] or p in [0, 1]:
        return {"result": "Test nie ma zastosowania (p_hat = 0 lub 1)", "LR": None, "p_value": None, "failure_rate": p_hat}

    try:
        # H0 zakłada częstość p, a model alternatywny dopasowuje ją do próby (p_hat).
        # Im większa różnica logarytmów wiarygodności, tym wyższa statystyka LR.
        log_likelihood_null = (n - x) * safe_log(1 - p) + x * safe_log(p)
        log_likelihood_alt = (n - x) * safe_log(1 - p_hat) + x * safe_log(p_hat)
        LR = -2 * (log_likelihood_null - log_likelihood_alt)
        # Poziom istotności testu (5%) jest stały, niezależnie od percentyla oferty.
        p_value = 1 - chi2.cdf(LR, df=1)
        result = "Odrzucenie H0" if p_value < 0.05 else "Brak podstaw do odrzucenia H0"
    except Exception as e:
        return {"result": f"Błąd obliczeń: {str(e)}", "LR": None, "p_value": None, "failure_rate": p_hat}

    return {"result": result, "LR": LR, "p_value": p_value, "failure_rate": p_hat}


def oblicz_testy(df, conf_level):
    """Odtwarza próbę do testu Kupca dla pary kwartał–percentyl w arkuszu Wyniki."""
    przekroczenia = df["przekroczenie"]
    sample_size = min(len(df), 1000)
    # Do 1000 ofert losowanie bez zwracania zmienia tylko kolejność wierszy.
    if len(df) <= 1000:
        proporcja = przekroczenia.mean()
    else:
        proporcja = stat.mean(przekroczenia.sample(sample_size).mean() for _ in range(1000))
    mean_prop = round(proporcja, 3)
    # int obcina część ułamkową obu liczebności, więc T + F może być mniejsze od sample_size.
    T = int(mean_prop * sample_size)
    F = int((1 - mean_prop) * sample_size)
    przekroczenia_test = pd.Series([1] * T + [0] * F)
    kupiec_model = kupiec_test(przekroczenia_test, var_conf_level=conf_level)
    return T, F, kupiec_model


# Zaokrąglenie kwot w górę do jednego grosza
def round_up(value):
    return math.ceil(value * 100) / 100 if pd.notnull(value) else value


if __name__ == "__main__":
    # Każdy wiersz raportu dotyczy jednego kwartału wygaśnięcia i jednego percentyla.
    wyniki = []
    for (grupa, percentyl), df_grupa in df_wyceny.groupby(["Grupa", "Percentyle"]):
        conf_level = percentyl
        min_dni = int(df_grupa["Liczba_dni_wanoci_oferty"].min())
        max_dni = int(df_grupa["Liczba_dni_wanoci_oferty"].max())
        zakres_dni = f"{min_dni}" if min_dni == max_dni else f"{min_dni} - {max_dni}"
        T, F, kupiec_model = oblicz_testy(df_grupa, conf_level)
        # Do statystyk kwotowych wybieramy tylko oferty, w których zabrakło premii.
        a = df_grupa[df_grupa["przekroczenie"]]
        podrodzaj_str = df_grupa["Podrodzaj"].astype(str)
        konsolidacje = podrodzaj_str.str.contains('Konsoli', na=False)

        # Po odrzuceniu H0 sprawdzamy kierunek odchylenia od oczekiwanej częstości.
        oczekiwany_poziom = 1 - percentyl
        if kupiec_model["result"] == "Odrzucenie H0":
            if kupiec_model.get("failure_rate", 0) > oczekiwany_poziom:
                interpretacja = "Za dużo przekroczeń"
            else:
                interpretacja = "Za mało przekroczeń"
        elif kupiec_model["result"] == "Brak podstaw do odrzucenia H0":
            interpretacja = "Zgodnie z oczekiwaniami"
        else:
            interpretacja = "Test nie ma zastosowania"

        max_kwota = round_up(a.loc[a['kwota_przekroczenia'] != np.inf, 'kwota_przekroczenia'].max())
        min_kwota = round_up(a['kwota_przekroczenia'].min())
        avg_kwota = round_up(a['kwota_przekroczenia'].mean())

        # Liczby ofert i przekroczeń dotyczą pełnej grupy. T i F opisują próbę odtworzoną do testu.
        wyniki.append({
            "Data raportu": datetime.today().strftime('%Y-%m-%d'),
            "Ilość konsolidacji": konsolidacje.sum(),
            "Grupa": grupa,
            "Percentyle": percentyl,
            "Zakres dni": zakres_dni,
            "Liczba próbek": len(df_grupa),
            "Liczba przekroczeń": len(a),
            "Procent przekroczeń": round(len(a) / len(df_grupa) * 100, 2),
            "Maksymalna kwota przekroczenia": max_kwota,
            "Minimalna kwota przekroczenia": min_kwota,
            "Średnia kwota przekroczenia": avg_kwota,
            "Szacowana liczba przekroczeń": T,
            "Szacowana liczba braku przekroczeń": F,
            "Kupiec LR": kupiec_model["LR"],
            "Kupiec p-value": kupiec_model["p_value"],
            "Kupiec wynik": kupiec_model["result"],
            "Wskaźnik awaryjności": kupiec_model.get("failure_rate", None),
            "Interpretacja": interpretacja
        })

    df_wyniki = pd.DataFrame(wyniki)
    print("\nTest Kupca — Wyniki według kwartału wygaśnięcia i percentyla (df_wyniki)",
          df_wyniki.head(), sep="\n")


# %% 0. Zakres analizy i struktura ofert
def sekcja_0(oferty, ppg):
    """Podsumowuje całą próbę w raporcie. Odsetek akceptacji liczy tylko dla zakończonych ofert."""
    proba = oferty[oferty["pelna_obserwacja"]]
    dni = oferty["Data_wyceny"].dt.normalize()
    n = oferty["Nr_Oferty"].nunique()
    podsumowanie = pd.DataFrame([{
        "Unikalne oferty": n,
        "Unikalne PPG": ppg["Nr_PPG"].nunique(),
        "Unikalni klienci (NIP)": ppg["NIP"].nunique(),
        "Oferty z pełną obserwacją": len(proba),
        "Zaakceptowane oferty": proba["zaakceptowana"].sum(),
        "Odsetek akceptacji [%]": 100 * proba["zaakceptowana"].mean(),
        "Dni wyceny": dni.nunique(),
        "Pierwsza wycena": dni.min(),
        "Ostatnia wycena": dni.max(),
    }])
    wazne_oferty = oferty[oferty[OKRES] > 0]
    liczba_ofert = wazne_oferty.groupby(OKRES)["Nr_Oferty"].nunique()
    struktura = liczba_ofert.to_frame("Liczba ofert")
    struktura.index.name = "Dni"
    struktura["Udział [%]"] = 100 * struktura["Liczba ofert"] / n
    return podsumowanie, struktura


if __name__ == "__main__":
    df_podsumowanie, df_struktura = sekcja_0(df_wyceny, df_hpr_ppg)
    print("\nSekcja 0 — Zakres analizy i struktura ofert",
          df_podsumowanie, df_struktura.round(2), sep="\n")


# %% Przygotowanie danych do sekcji 1–2
if __name__ == "__main__":
    # Wartość premii i wartość oferty mają ten sam wolumen, więc wystarczy iloraz cen.
    df_wyceny["Premia [%]"] = (
        100 * df_wyceny["K_Zmiennosc_PLNzaMWh"] / df_wyceny["K_Zakup_TGE_PLNzaMWh_+_premia"].replace(0, np.nan)
    )
    # where zastępuje wartości bez przekroczenia przez NaN. Średnia i percentyle
    # pomijają te wiersze, ale nadal liczą się one w ogólnej liczbie ofert.
    df_wyceny["Nadwyżka [PLN/MWh]"] = df_wyceny["kwota_przekroczenia"].where(df_wyceny["przekroczenie"])


# %% 1. Zmiany kosztu zakupu, premie i przekroczenia według ważności oferty
if __name__ == "__main__":
    okres = "Liczba_dni_wanoci_oferty"
    # Sprawdzamy, jak zmieniał się koszt zakupu od wyceny do wygaśnięcia oferty.
    # W SQL koszt na koniec ważności wynika z cen FC z dnia wygaśnięcia ważonych
    # miesięcznym wolumenem klienta. Symulacja odtwarza ten sam sposób wyceny.
    # Porównujemy go z pierwotnym kosztem bez premii. Dodatnia zmiana oznacza wzrost kosztu.
    # Mediana naliczonej premii pokazuje, jaką kwotę typowo doliczano na pokrycie tego ryzyka.
    poziomy = [5, 25, 50, 75, 90, 95, 99]
    wiersze = []
    for dni, grupa in df_wyceny[df_wyceny[okres] > 0].groupby(okres):
        wycena = grupa["K_Zakup_TGE_PLNzaMWh"]
        zmiana = grupa["k_zakupu_termin_waznosci_MWh"] - wycena
        premia = grupa["K_Zmiennosc_PLNzaMWh"]

        # Obie wartości procentowe odnosimy do tej samej wyceny początkowej.
        # Zerowa wycena wyklucza ofertę tylko z obliczeń procentowych.
        podstawa = wycena.replace(0, np.nan)
        for jednostka, koszt, stawka in [
            ("PLN/MWh", zmiana, premia),
            ("%", 100 * zmiana / podstawa, 100 * premia / podstawa),
        ]:
            # Każda oferta ze znaną zmianą liczy się raz. N dat pokazuje, z ilu
            # różnych dni wyceny pochodzi próba. IQR obejmuje środkowe 50% zmian.
            dostepne = koszt.notna()
            kwantyle = koszt.quantile([p / 100 for p in poziomy])
            wiersze.append({
                "Dni": dni,
                "Jednostka": jednostka,
                "N ofert": dostepne.sum(),
                "N dat": grupa.loc[dostepne, "Data_wyceny"].dt.normalize().nunique(),
                **{f"P{p}": kwantyle[p / 100] for p in poziomy},
                "IQR": kwantyle[0.75] - kwantyle[0.25],
                "Mediana premii": stawka[dostepne].median(),
            })

    kolumny = ["Dni", "Jednostka", "N ofert", "N dat", *[f"P{p}" for p in poziomy], "IQR", "Mediana premii"]
    df_percentyle = pd.DataFrame(wiersze, columns=kolumny).set_index(["Dni", "Jednostka"]).round(2)
    # Średnia premia obejmuje wszystkie oferty danego terminu, średnia kwota tylko przekroczenia.
    # W df_wyceny kwota nadwyżki jest podana tylko dla przekroczeń. Najpierw
    # odnosimy ją do ceny z premią każdej oferty, potem uśredniamy te procenty.
    nadwyzka_proc = 100 * df_wyceny["Nadwyżka [PLN/MWh]"] / df_wyceny["K_Zakup_TGE_PLNzaMWh_+_premia"].replace(0, np.nan)
    df_grupa = df_wyceny.groupby("Liczba_dni_wanoci_oferty")
    # Wspólny punkt odniesienia dla wszystkich okresów ważności i całej próby.
    # Backtesting w sekcji 3 ocenia oddzielnie założenia poszczególnych percentyli.
    cel_przekroczen = 5.0
    wynik_ofert = {
        "Cel [%]": cel_przekroczen,
        "Oferty": len(df_wyceny),
        "Przekroczenia": df_wyceny["przekroczenie"].sum(),
        "Odsetek [%]": 100 * df_wyceny["przekroczenie"].mean(),
    }
    wynik_ofert["Odchylenie [p.p.]"] = wynik_ofert["Odsetek [%]"] - cel_przekroczen
    df_premia_dni = pd.DataFrame({
        "Liczba ofert": df_grupa["Nr_Oferty"].nunique(),
        "Średnie przekroczenie [PLN/MWh]": df_grupa["Nadwyżka [PLN/MWh]"].mean(),
        "Średnie przekroczenie [%]": nadwyzka_proc.groupby(df_wyceny["Liczba_dni_wanoci_oferty"]).mean(),
        "Średnia premia [%]": df_grupa["Premia [%]"].mean(),
        "Liczba przekroczeń": df_grupa["przekroczenie"].sum(),
    }).round(2)
    df_premia_dni["Odsetek przekroczeń [%]"] = (
        100 * df_premia_dni["Liczba przekroczeń"] / df_premia_dni["Liczba ofert"].replace(0, np.nan)
    )
    # Do rozkładu procentowych zmian kosztu dołączamy wyniki dla tej samej ważności.
    df_porownanie_dni = df_percentyle.xs("%", level="Jednostka").join(
        df_premia_dni[["Liczba przekroczeń", "Średnie przekroczenie [%]"]], validate="one_to_one"
    )
    print("\nSekcja 1 — Koszt zakupu, premia i przekroczenia (df_porownanie_dni)",
          df_porownanie_dni.to_string(), sep="\n")


# %% Przygotowanie danych do sekcji 2–3
# Wspólne nazwy kolumn w zestawieniach okresowych i w oknach 30-dniowych.
opisy = {"count": "Liczba", "mean": "Średnia", "std": "Odch. std.", "50%": "Mediana"}


# %% 2. Statystyki kwartalne i miesięczne według terminu ważności oferty
if __name__ == "__main__":
    percentyle = [0.25, 0.50, 0.75, 0.95]

    # to_period zachowuje rok, więc kwartały z różnych lat pozostają rozdzielone.
    # Dla kolumny logicznej sum() liczy przekroczenia, a mean() zwraca ich udział w grupie.
    df_grupa = df_wyceny.groupby(df_wyceny["TerminWaznosciOferty"].dt.to_period("Q").rename("Kwartał"))
    df_kwartalne = pd.DataFrame({
        "Liczba ofert": df_grupa["Nr_Oferty"].nunique(),
        "Liczba przekroczeń": df_grupa["przekroczenie"].sum(),
        "Odsetek przekroczeń [%]": 100 * df_grupa["przekroczenie"].mean(),
    }).round(2)
    print("\nSekcja 2 — Liczba ofert i odsetek przekroczeń w kwartałach (df_kwartalne)",
          df_kwartalne.head(), sep="\n")
    # describe wyznacza m.in. średnią, odchylenie i percentyle udziału premii w cenie.
    df_premia_kwartalna = df_grupa["Premia [%]"].describe(percentiles=percentyle).rename(columns=opisy).round(2)
    print("\nSekcja 2 — Rozkład udziału premii w cenie oferty według kwartału [%] (df_premia_kwartalna)",
          df_premia_kwartalna.head(), sep="\n")
    # Rozkład przekroczeń [PLN/MWh]
    df_przekroczenia_kwartalne = df_grupa["Nadwyżka [PLN/MWh]"].describe(percentiles=percentyle).rename(columns=opisy).round(2)
    print("\nSekcja 2 — Rozkład kwot przekroczeń według kwartału [PLN/MWh] (df_przekroczenia_kwartalne)",
          df_przekroczenia_kwartalne.head(), sep="\n")

    # Miesiąc
    df_grupa = df_wyceny.groupby(df_wyceny["TerminWaznosciOferty"].dt.to_period("M").rename("Miesiąc"))
    df_miesieczne = pd.DataFrame({
        "Liczba ofert": df_grupa["Nr_Oferty"].nunique(),
        "Liczba przekroczeń": df_grupa["przekroczenie"].sum(),
        "Odsetek przekroczeń [%]": 100 * df_grupa["przekroczenie"].mean(),
    }).round(2)
    print("\nSekcja 2 — Liczba ofert i odsetek przekroczeń w miesiącach (df_miesieczne)",
          df_miesieczne.head(), sep="\n")
    # Udział premii w wartości oferty [%]
    df_premia_miesieczna = df_grupa["Premia [%]"].describe(percentiles=percentyle).rename(columns=opisy).round(2)
    print("\nSekcja 2 — Rozkład udziału premii w cenie oferty według miesiąca [%] (df_premia_miesieczna)",
          df_premia_miesieczna.head(), sep="\n")
    # Rozkład przekroczeń [PLN/MWh]
    df_przekroczenia_miesieczne = df_grupa["Nadwyżka [PLN/MWh]"].describe(percentiles=percentyle).rename(columns=opisy).round(2)
    print("\nSekcja 2 — Rozkład kwot przekroczeń według miesiąca [PLN/MWh] (df_przekroczenia_miesieczne)",
          df_przekroczenia_miesieczne.head(), sep="\n")


# %% 3. Backtesting w oknach 30-dniowych
if __name__ == "__main__":
    # Wynik oferty znamy w dniu wygaśnięcia. Każda oferta ma własny poziom
    # oczekiwanych przekroczeń, np. 5% dla percentyla 95%.
    daty_wygasniecia = df_wyceny["TerminWaznosciOferty"].dt.normalize()
    dni_backtestu = pd.date_range(daty_wygasniecia.min(), daty_wygasniecia.max(), freq="D")

    def backtest_30_dni(df):
        """Liczy wyniki w ruchomych oknach dla wszystkich ofert lub jednego percentyla."""
        data = df["TerminWaznosciOferty"].dt.normalize()
        df_grupa = df.groupby(data)
        premia = 100 * df["K_Zmiennosc_PLNzaMWh"] / df["K_Zakup_TGE_PLNzaMWh_+_premia"].replace(0, np.nan)
        # Oczekiwana liczba przekroczeń to suma (1 − percentyl) po ofertach w danym dniu.
        dzienne = pd.DataFrame({
            "Liczba ofert": df_grupa.size(),
            "Liczba przekroczeń": df_grupa["przekroczenie"].sum(),
            "Oczekiwana liczba przekroczeń": df_grupa.size() - df_grupa["Percentyle"].sum(),
            "Potencjalna strata [PLN]": df_grupa["Potencjalna strata [PLN]"].sum(),
            "Suma premii [%]": premia.groupby(data).sum(),
            "Liczba premii": premia.groupby(data).count(),
        })
        # reindex uzupełnia kalendarz zerami. rolling sumuje 30 dni, a iloc[29:]
        # pomija początkowe, niepełne okna. Średnią liczymy po ofertach w całym oknie.
        okna = dzienne.reindex(dni_backtestu, fill_value=0).rolling(30).sum().iloc[29:].copy()
        okna["Średnia premia [%]"] = okna.pop("Suma premii [%]") / okna.pop("Liczba premii").replace(0, np.nan)
        n = okna["Liczba ofert"].replace(0, np.nan)
        okna["Odsetek przekroczeń [%]"] = 100 * okna["Liczba przekroczeń"] / n
        okna["Oczekiwany odsetek [%]"] = 100 * okna["Oczekiwana liczba przekroczeń"] / n
        okna["Odchylenie [p.p.]"] = okna["Odsetek przekroczeń [%]"] - okna["Oczekiwany odsetek [%]"]
        okna.index.name = "Koniec okna"
        okna.insert(0, "Początek okna", okna.index - pd.Timedelta(days=29))
        return okna.round(3)

    df_backtest_30_dni = backtest_30_dni(df_wyceny)
    print("\nSekcja 3 — Wyniki w kolejnych oknach 30-dniowych (df_backtest_30_dni)",
          df_backtest_30_dni.head(), sep="\n")
    # concat dodaje percentyl jako pierwszy poziom indeksu, przed datą końca okna.
    okna_wg_percentyla = {}
    for percentyl, grupa in df_wyceny.groupby("Percentyle"):
        okna_wg_percentyla[percentyl] = backtest_30_dni(grupa)
    df_backtest_30_dni_percentyle = pd.concat(okna_wg_percentyla, names=["Percentyle"])
    print("\nSekcja 3 — Wyniki okien 30-dniowych według percentyla (df_backtest_30_dni_percentyle)",
          df_backtest_30_dni_percentyle.head(), sep="\n")
    # Dodatnie odchylenie oznacza więcej przekroczeń niż zakładano.
    # Sąsiednie okna mają 29 wspólnych dni, więc statystyki są opisowe.
    df_stabilnosc_premii = df_backtest_30_dni_percentyle.groupby(level="Percentyle")["Odchylenie [p.p.]"].describe()
    df_stabilnosc_premii.loc["Razem"] = df_backtest_30_dni["Odchylenie [p.p.]"].describe()
    df_stabilnosc_premii = df_stabilnosc_premii.rename(columns=opisy).round(3)
    print("\nSekcja 3 — Rozkład odchyleń od oczekiwanego odsetka przekroczeń [p.p.] (df_stabilnosc_premii)",
          df_stabilnosc_premii.head(), sep="\n")


# %% 4. Zmienność i trend cenowy rynku FC a przekroczenia
if __name__ == "__main__":
    # Metodyka oceny warunków rynkowych w dniu wystawienia oferty
    # Tworzymy syntetyczny wskaźnik zmiany FC. Dla każdego z 12 przyszłych
    # miesięcy dostawy wagą jest jego udział w MWh ofert wycenionych do danej sesji.
    # W ten sposób mierzymy ruch cen istotny dla profilu zapytań. Powtarzające się
    # PPG mogą zwiększać wagi, więc suma MWh nie oznacza ekspozycji portfela.
    # Przykład dla dwóch miesięcy z wolumenami 800 i 200 MWh oraz zmianami +2% i −1%.
    # Zmiana ważona wynosi 0,8 × 2% + 0,2 × (−1%) = +1,4%. Przy równych wagach
    # zwykła średnia arytmetyczna wyniosłaby +0,5% i zaniżyłaby wpływ pierwszego miesiąca.

    # Zachowujemy sesje z notowaniami. Po weekendzie lub święcie punktem
    # odniesienia jest poprzednia sesja. Nie uzupełniamy brakujących cen.
    df_fc = curve_M.sort_index().dropna(how="all")
    df_fc = df_fc.loc[df_fc.index.dayofweek < 5].rename_axis("Data")
    # Przenosimy tylko narastający wolumen, bez informacji z przyszłych wycen.
    df_wolumen_fc = (
        sql1.groupby(sql1["Data_wyceny"].dt.normalize())[list(KOLUMNY_FC)]
        .sum().cumsum().rename(columns=KOLUMNY_FC)
        .reindex(df_fc.index, method="ffill")
    )
    df_fc = 100 * df_fc.diff() / df_fc.shift().replace(0, np.nan)
    for data in df_fc.columns:
        miesiac = pd.to_datetime(data, format="M%m_%y")
        df_wolumen_fc[data] = df_wolumen_fc[data].where(
            (df_fc.index >= miesiac - pd.DateOffset(months=12)) & (df_fc.index < miesiac)
        )  # Do weryfikacji, czy 12 miesięcy obejmuje właściwy horyzont dostaw.

    # Pomijamy miesiące bez zmiany FC. div(..., axis=0) dzieli każdy wiersz przez
    # jego sumę MWh, więc większy wolumen daje większy wpływ na zmianę rynku.
    df_wolumen_fc = df_wolumen_fc.where(df_fc.notna())
    df_wagi_fc = df_wolumen_fc.div(df_wolumen_fc.sum(axis=1).replace(0, np.nan), axis=0)
    print("\nSekcja 4 — Dzienne wagi miesięcy dostawy według wolumenu (df_wagi_fc)",
          df_wagi_fc.head(), sep="\n")

    df_zmiennosc_dzienna = pd.DataFrame(index=df_fc.index)
    # min_count=1 zachowuje NaN, gdy brak ważnych składników. Do pierwszego
    # odchylenia standardowego potrzebujemy 20 kolejnych zmian, czyli 21 sesji z cenami.
    df_zmiennosc_dzienna["Zmiana FC [%]"] = (df_fc * df_wagi_fc).sum(axis=1, min_count=1)
    df_zmiennosc_dzienna["Zmienność [%]"] = df_zmiennosc_dzienna["Zmiana FC [%]"].rolling(20).std()

    # Trend to skumulowana zmiana ważonych cen przez ostatnich 20 sesji.
    # Przyjmujemy, że ruch w zakresie od -1% do +1% oznacza trend boczny.
    prog_trendu = 1.0
    # Mnożymy dzienne współczynniki wzrostu. Przykładowo +10% i −10% dają łącznie −1%.
    df_zmiennosc_dzienna["Trend 20 sesji [%]"] = 100 * (
        (1 + df_zmiennosc_dzienna["Zmiana FC [%]"] / 100).rolling(20).apply(np.prod, raw=True) - 1
    )
    trend = df_zmiennosc_dzienna["Trend 20 sesji [%]"]
    df_zmiennosc_dzienna.loc[trend < -prog_trendu, "Trend"] = "Spadkowy"
    df_zmiennosc_dzienna.loc[trend.abs() <= prog_trendu, "Trend"] = "Boczny"
    df_zmiennosc_dzienna.loc[trend > prog_trendu, "Trend"] = "Wzrostowy"

    # Podział historyczny. Progi liczymy z rozkładu zmienności wszystkich sesji.
    # Każda sesja ma tę samą wagę niezależnie od liczby wystawionych ofert.
    poziomy_zmiennosci = ["Bardzo niska", "Niska", "Średnia", "Wysoka", "Bardzo wysoka"]
    srednia = df_zmiennosc_dzienna["Zmienność [%]"].mean()
    odchylenie = df_zmiennosc_dzienna["Zmienność [%]"].std()
    # Progi leżą 0,5 i 1,5 odchylenia od średniej. pd.cut przypisuje dni do
    # przedziałów o różnych liczebnościach. Progi dotyczą całej badanej historii.
    progi_zmiennosci = srednia + odchylenie * np.array([-1.5, -0.5, 0.5, 1.5])
    # Krótka historia lub stała zmienność nie pozwala wyznaczyć różnych progów.
    if pd.isna(odchylenie) or odchylenie == 0:
        poziom = df_zmiennosc_dzienna["Zmienność [%]"].notna().map({True: "Średnia"})
        df_zmiennosc_dzienna["Poziom zmienności"] = pd.Categorical(poziom, categories=poziomy_zmiennosci)
    else:
        df_zmiennosc_dzienna["Poziom zmienności"] = pd.cut(
            df_zmiennosc_dzienna["Zmienność [%]"],
            bins=[-np.inf, *progi_zmiennosci, np.inf],
            labels=poziomy_zmiennosci,
        )

    # ne porównuje poziom z poprzednią sesją. Każda zmiana zwiększa numer okresu
    # o jeden dzięki cumsum. Brak danych przerywa ciągłość okresu.
    df_zmiennosc_dzienna["Okres"] = (
        df_zmiennosc_dzienna["Poziom zmienności"].ne(df_zmiennosc_dzienna["Poziom zmienności"].shift())
        & df_zmiennosc_dzienna["Poziom zmienności"].notna()
    ).cumsum()
    print("\nSekcja 4 — Dzienna zmiana cen FC, zmienność i trend (df_zmiennosc_dzienna)",
          df_zmiennosc_dzienna.head(), sep="\n")
    okresy = df_zmiennosc_dzienna.dropna().reset_index().groupby("Okres")
    df_okresy_zmiennosci = pd.DataFrame({
        "Od": okresy["Data"].min(),
        "Do": okresy["Data"].max(),
        "Liczba sesji": okresy.size(),
        "Poziom zmienności": okresy["Poziom zmienności"].first(),
    })

    # Zmienność i trend przypisujemy według dnia wyceny, bez godziny.
    df_wyceny_zmiennosc = df_wyceny.join(df_zmiennosc_dzienna, on=df_wyceny["Data_wyceny"].dt.normalize())
    df_bez_historii = df_wyceny_zmiennosc[df_wyceny_zmiennosc["Poziom zmienności"].isna()]
    print("\nSekcja 4 — Oferty bez wystarczającej historii cen FC (df_bez_historii)",
          df_bez_historii.head(), sep="\n")
    df_wyceny_zmiennosc = df_wyceny_zmiennosc.dropna(subset=["Poziom zmienności"]).copy()

    # Wielkość przekroczenia względem ceny z premią, tylko dla ofert z przekroczeniem.
    df_wyceny_zmiennosc["Przekroczenie [%]"] = (
        100 * df_wyceny_zmiennosc["kwota_przekroczenia"].where(df_wyceny_zmiennosc["przekroczenie"])
        / df_wyceny_zmiennosc["K_Zakup_TGE_PLNzaMWh_+_premia"].replace(0, np.nan)
    )

    def statystyki_przekroczen(df_grupa):
        """Zestawia wyniki według zmienności, trendu i ważności ofert w sekcji 4."""
        # Częstość liczymy dla całej grupy, a dotkliwość tylko dla dodatnich przekroczeń.
        return pd.DataFrame({
            "Liczba ofert": df_grupa["Nr_Oferty"].nunique(),
            "Liczba przekroczeń": df_grupa["przekroczenie"].sum(),
            "Odsetek przekroczeń [%]": 100 * df_grupa["przekroczenie"].mean(),
            "Średnie przekroczenie [%]": df_grupa["Przekroczenie [%]"].mean(),
            "Mediana przekroczeń [%]": df_grupa["Przekroczenie [%]"].median(),
            "P95 przekroczeń [%]": df_grupa["Przekroczenie [%]"].quantile(0.95),
            "Maksymalne przekroczenie [%]": df_grupa["Przekroczenie [%]"].max(),
        }).round(3)

    # observed=False zachowuje pięć poziomów, nawet gdy brak ofert. Przy podziale
    # na kilka cech observed=True pokazuje tylko kombinacje występujące w danych.
    df_przekroczenia_zmiennosc = statystyki_przekroczen(
        df_wyceny_zmiennosc.groupby("Poziom zmienności", observed=False)
    )
    df_przekroczenia_zmiennosc.insert(0, "Liczba dni", df_zmiennosc_dzienna["Poziom zmienności"].value_counts())
    print("\nSekcja 4 — Przekroczenia według poziomu zmienności (df_przekroczenia_zmiennosc)",
          df_przekroczenia_zmiennosc.head(), sep="\n")
    df_przekroczenia_zmiennosc_dni = statystyki_przekroczen(
        df_wyceny_zmiennosc.groupby(["Poziom zmienności", "Liczba_dni_wanoci_oferty"], observed=True)
    )
    print("\nSekcja 4 — Przekroczenia według zmienności i dni ważności (df_przekroczenia_zmiennosc_dni)",
          df_przekroczenia_zmiennosc_dni.head(), sep="\n")
    df_przekroczenia_trend = statystyki_przekroczen(df_wyceny_zmiennosc.groupby("Trend"))
    print("\nSekcja 4 — Przekroczenia według trendu cenowego (df_przekroczenia_trend)",
          df_przekroczenia_trend.head(), sep="\n")
    df_przekroczenia_trend_dni = statystyki_przekroczen(
        df_wyceny_zmiennosc.groupby(["Trend", "Liczba_dni_wanoci_oferty"])
    )
    print("\nSekcja 4 — Przekroczenia według trendu i dni ważności (df_przekroczenia_trend_dni)",
          df_przekroczenia_trend_dni.head(), sep="\n")
    df_przekroczenia_zmiennosc_trend = statystyki_przekroczen(
        df_wyceny_zmiennosc.groupby(["Poziom zmienności", "Trend"], observed=True)
    )
    print("\nSekcja 4 — Przekroczenia według zmienności i trendu (df_przekroczenia_zmiennosc_trend)",
          df_przekroczenia_zmiennosc_trend.head(), sep="\n")
    df_przekroczenia_zmiennosc_trend_dni = statystyki_przekroczen(
        df_wyceny_zmiennosc.groupby(["Poziom zmienności", "Trend", "Liczba_dni_wanoci_oferty"], observed=True)
    )
    print("\nSekcja 4 — Przekroczenia według zmienności, trendu i dni ważności (df_przekroczenia_zmiennosc_trend_dni)",
          df_przekroczenia_zmiennosc_trend_dni.head(), sep="\n")
    df_okresy_zmiennosci = df_okresy_zmiennosci.join(
        statystyki_przekroczen(df_wyceny_zmiennosc.groupby("Okres"))
    )
    # Gdy nie było ofert, liczebności są zerowe, a odsetek pozostaje nieokreślony.
    for kolumna in ["Liczba ofert", "Liczba przekroczeń"]:
        df_okresy_zmiennosci[kolumna] = df_okresy_zmiennosci[kolumna].fillna(0).astype(int)
    print("\nSekcja 4 — Daty i wyniki kolejnych okresów zmienności (df_okresy_zmiennosci)",
          df_okresy_zmiennosci.head(), sep="\n")


# %% 5. Koncentracja przekroczeń według dnia wygaśnięcia oferty
if __name__ == "__main__":
    # normalize usuwa godzinę wygaśnięcia. Dni szeregujemy malejąco według liczby
    # przekroczeń, a przy remisie według kwoty potencjalnej straty.
    df_grupa = df_wyceny.groupby(df_wyceny["TerminWaznosciOferty"].dt.normalize())
    df_przekroczenia_dzienne = pd.DataFrame({
        "Liczba ofert": df_grupa["Nr_Oferty"].nunique(),
        "Liczba przekroczeń": df_grupa["przekroczenie"].sum(),
        "Odsetek przekroczeń [%]": 100 * df_grupa["przekroczenie"].mean(),
        "Potencjalna strata [PLN]": df_grupa["Potencjalna strata [PLN]"].sum(),
    }).round(2).sort_values(["Liczba przekroczeń", "Potencjalna strata [PLN]"], ascending=False)
    print("\nSekcja 5 — Ranking dni wygaśnięcia według liczby przekroczeń (df_przekroczenia_dzienne)",
          df_przekroczenia_dzienne.head(), sep="\n")

    # cumsum działa w kolejności rankingu. Wiersz 5 obejmuje łącznie pięć najgorszych
    # dni, nawet gdy w kalendarzu dzielą je miesiące.
    df_koncentracja = df_przekroczenia_dzienne[["Liczba ofert", "Liczba przekroczeń", "Potencjalna strata [PLN]"]].cumsum()
    df_koncentracja.index = pd.RangeIndex(1, len(df_koncentracja) + 1, name="Liczba najgorszych dni")
    df_koncentracja = df_koncentracja.loc[df_koncentracja.index.isin([1, 5, 10, 20, 30, 50])].copy()
    liczba_przekroczen = df_wyceny["przekroczenie"].sum()
    strata_razem = df_wyceny["Potencjalna strata [PLN]"].sum()
    # Udział w całym portfelu jest nieokreślony, gdy łączna liczba lub kwota wynosi zero.
    df_koncentracja["Udział w przekroczeniach [%]"] = 100 * df_koncentracja["Liczba przekroczeń"] / (liczba_przekroczen or np.nan)
    df_koncentracja["Udział w stratach [%]"] = 100 * df_koncentracja["Potencjalna strata [PLN]"] / (strata_razem or np.nan)
    df_koncentracja = df_koncentracja.round(2)
    print("\nSekcja 5 — Łączny udział najgorszych dni w przekroczeniach i stratach (df_koncentracja)",
          df_koncentracja.head(), sep="\n")

    przekroczenia_dni = df_przekroczenia_dzienne["Liczba przekroczeń"]
    podsumowanie_dni = {
        "Dni wygaśnięcia": len(przekroczenia_dni),
        "Dni z przekroczeniem": (przekroczenia_dni > 0).sum(),
        "Udział 5 dni [%]": 100 * przekroczenia_dni.head(5).sum() / (liczba_przekroczen or np.nan),
    }


# %% 6. Przekroczenia i potencjalne straty według wolumenu oferty
def statystyki_wolumenu(oferty, grupowanie, granice):
    """Oblicza wspólne miary ryzyka dla obu tabel wolumenu w sekcji 6."""
    grupy = oferty.groupby(grupowanie, observed=True)
    wolumen = grupy[WOLUMEN].sum()
    strata = grupy["Potencjalna strata [PLN]"].sum()
    strata_razem = oferty["Potencjalna strata [PLN]"].sum()

    wynik = grupy.size().to_frame("Liczba ofert")
    wynik["Wolumen [MWh]"] = wolumen
    wynik["Liczba przekroczeń"] = grupy["przekroczenie"].sum()
    wynik["Odsetek przekroczeń [%]"] = 100 * grupy["przekroczenie"].mean()
    wynik["Strata na MWh wszystkich ofert [PLN/MWh]"] = strata / wolumen
    wynik["Potencjalna strata [PLN]"] = strata
    if strata_razem != 0:
        wynik["Udział w stratach [%]"] = 100 * strata / strata_razem
    else:
        wynik["Udział w stratach [%]"] = np.nan

    wynik["Średnia strata na ofertę [PLN]"] = grupy["Potencjalna strata [PLN]"].mean()
    wynik["Średnia strata przy przekroczeniu [PLN]"] = grupy["Strata przy przekroczeniu [PLN]"].mean()

    kolumny = list(granice.columns) + list(wynik.columns)
    wynik = wynik.join(granice, on="Percentyle wolumenu")
    return wynik[kolumny]


def analiza_wolumenu(oferty):
    """Dzieli oferty według MWh i stosuje te same granice w podziale na dni ważności."""
    # Każda oferta z dodatnim, znanym wolumenem liczy się raz.
    kolumny = ["Nr_Oferty", WOLUMEN, OKRES, "przekroczenie", "Potencjalna strata [PLN]"]
    dane = oferty[kolumny].copy()
    dane[WOLUMEN] = pd.to_numeric(dane[WOLUMEN], errors="coerce").astype(float)
    poprawny_wolumen = np.isfinite(dane[WOLUMEN]) & (dane[WOLUMEN] > 0)
    dane = dane[poprawny_wolumen].drop_duplicates()

    # Obliczamy progi raz dla całej próby. Równe górne granice łączymy.
    progi = dane[WOLUMEN].quantile([0, 0.25, 0.50, 0.75, 0.90, 0.99, 1])
    progi.index = [0, 25, 50, 75, 90, 99, 100]
    gorne_granice = progi.iloc[1:].drop_duplicates(keep="last")

    # Górna granica należy do przedziału. Przy jednakowych wolumenach
    # pierwsza grupa P0–P100 obejmuje wszystkie oferty.
    granice = []
    poprzedni = 0
    dane["Percentyle wolumenu"] = ""
    for percentyl, gora in gorne_granice.items():
        dol = progi.loc[poprzedni]
        nazwa = f"P{poprzedni}–P{percentyl}"
        if poprzedni == 0:
            w_grupie = dane[WOLUMEN] <= gora
        else:
            w_grupie = (dane[WOLUMEN] > dol) & (dane[WOLUMEN] <= gora)
        dane.loc[w_grupie, "Percentyle wolumenu"] = nazwa
        granice.append({
            "Percentyle wolumenu": nazwa,
            "Dolna granica [MWh]": dol,
            "Górna granica [MWh]": gora,
        })
        poprzedni = percentyl

    df_granice = pd.DataFrame(granice).set_index("Percentyle wolumenu")
    dane["Percentyle wolumenu"] = pd.Categorical(
        dane["Percentyle wolumenu"], categories=list(df_granice.index), ordered=True
    )
    dane["Strata przy przekroczeniu [PLN]"] = dane["Potencjalna strata [PLN]"].where(dane["przekroczenie"])

    wedlug_wolumenu = statystyki_wolumenu(dane, ["Percentyle wolumenu"], df_granice)
    wedlug_wolumenu_i_dni = statystyki_wolumenu(dane, ["Percentyle wolumenu", OKRES], df_granice)
    return wedlug_wolumenu, wedlug_wolumenu_i_dni


if __name__ == "__main__":
    df_przekroczenia_wolumen, df_przekroczenia_wolumen_dni = analiza_wolumenu(df_wyceny)
    print("\nSekcja 6 — Przekroczenia i potencjalne straty według wolumenu oferty",
          df_przekroczenia_wolumen, sep="\n")
    print("\nSekcja 6 — Przekroczenia i straty według wolumenu i dni ważności",
          df_przekroczenia_wolumen_dni, sep="\n")


# %% Przygotowanie danych do sekcji 7–9 i 13
def grupy_waznosci(dane):
    """W analizach według ważności najpierw pokazujemy całą próbę, potem poszczególne okresy."""
    grupy = [("Razem", dane)]
    for dni, grupa in dane.groupby(OKRES, observed=True):
        grupy.append((dni, grupa))
    return grupy


# %% 7. Struktura klientów i wrażliwość odsetka przekroczeń
def analiza_klientow(nip, ppg):
    """Porównuje częstość wycen, koncentrację przekroczeń i wpływ wag w sekcji 7."""
    rozklady = []
    koncentracja = []
    wyniki_wazenia = []

    for poziom, pole, dane in [("NIP", "NIP", nip), ("PPG", "Nr_PPG", ppg)]:
        if dane.empty:
            continue
        for dni, grupa in grupy_waznosci(dane):
            # Ile unikalnych ofert przypada na jeden NIP lub PPG?
            podmioty = grupa.groupby(pole)
            liczby = pd.DataFrame()
            liczby["Wyceny"] = podmioty["Nr_Oferty"].nunique()
            liczby["Przekroczenia"] = podmioty["przekroczenie"].sum()
            wyceny = liczby["Wyceny"]
            rozklady.append({
                "Poziom": poziom,
                "Dni": dni,
                "Liczba podmiotów": len(wyceny),
                "Średnia": wyceny.mean(),
                "Mediana": wyceny.median(),
                "P75": wyceny.quantile(0.75),
                "P90": wyceny.quantile(0.90),
                "P95": wyceny.quantile(0.95),
                "P99": wyceny.quantile(0.99),
                "Maksimum": wyceny.max(),
            })

            # Najczęściej wyceniane podmioty. Remisy rozstrzyga identyfikator.
            ranking = liczby.sort_index().sort_values("Wyceny", ascending=False, kind="stable")
            przekroczenia = int(grupa["przekroczenie"].sum())
            for prog in (1, 5, 10):
                liczba_w_top = math.ceil(len(wyceny) * prog / 100)
                top = ranking.head(liczba_w_top)
                wyceny_top = top["Wyceny"].sum()
                przekroczenia_top = int(top["Przekroczenia"].sum())
                udzial_przekroczen = np.nan
                if przekroczenia > 0:
                    udzial_przekroczen = 100 * przekroczenia_top / przekroczenia

                koncentracja.append({
                    "Poziom": poziom,
                    "Dni": dni,
                    "TOP [%]": prog,
                    "Liczba w TOP": len(top),
                    "Liczba podmiotów": len(wyceny),
                    "Wyceny TOP": wyceny_top,
                    "Wyceny razem": len(grupa),
                    "Przekroczenia TOP": przekroczenia_top,
                    "Przekroczenia razem": przekroczenia,
                    "Udział wycen [%]": 100 * wyceny_top / len(grupa),
                    "Udział przekroczeń [%]": udzial_przekroczen,
                })

            # Łączna waga każdej jednostki wynosi 1, niezależnie od liczby wycen.
            warianty = {poziom: [pole]}
            if poziom == "PPG":
                dzien_wyceny = grupa["Data_wyceny"].dt.normalize()
                warianty["PPG–dzień–ważność"] = [pole, dzien_wyceny, OKRES]

            odsetek = 100 * grupa["przekroczenie"].mean()
            for wariant, pola in warianty.items():
                jednostki = grupa.groupby(pola, observed=True)
                # transform przypisuje każdej wycenie liczebność jej grupy, zachowując kolejność wierszy.
                liczba_wycen = jednostki["Nr_Oferty"].transform("size")
                wagi = 1 / liczba_wycen
                odsetek_wazony = 100 * np.average(grupa["przekroczenie"], weights=wagi)
                wyniki_wazenia.append({
                    "Poziom": poziom,
                    "Dni": dni,
                    "Waga": wariant,
                    "Wyceny": len(grupa),
                    "Przekroczenia": przekroczenia,
                    "Jednostki": jednostki.ngroups,
                    "Suma wag": wagi.sum(),
                    "Bez wag [%]": odsetek,
                    "Równe wagi [%]": odsetek_wazony,
                    "Różnica [p.p.]": odsetek_wazony - odsetek,
                })

    return pd.DataFrame(rozklady), pd.DataFrame(koncentracja), pd.DataFrame(wyniki_wazenia)


if __name__ == "__main__":
    df_rozklad_ofert, df_top_klientow, df_wazenie = analiza_klientow(df_hpr_nip, df_hpr_ppg)
    print("\nSekcja 7 — Struktura klientów i porównanie wag",
          df_rozklad_ofert.round(3), df_top_klientow.round(3), df_wazenie.round(4), sep="\n")


# %% 8. Akceptacja ofert a premia i zmiany cen FC
def kierunek_fc(zmiana, prog):
    """Klasyfikuje procentową zmianę ceny do arkusza Akceptacja - FC."""
    # Zaokrąglenie chroni przed błędami obliczeń na obu granicach pasma stabilizacji.
    zmiana = zmiana.round(10)
    kierunek = pd.Series("Stabilizacja", index=zmiana.index, dtype="object")
    kierunek.loc[zmiana < -prog] = "Spadek"
    kierunek.loc[zmiana > prog] = "Wzrost"
    return kierunek.where(zmiana.notna())


def liczby_akceptacji(grupa):
    """Zwraca wspólne statystyki dla grup premii i kierunków zmian FC w sekcji 8."""
    n = len(grupa)
    zaakceptowane = grupa["zaakceptowana"].sum()  # Każde True liczy się jako 1.
    return {
        "Liczba ofert": n,
        "Zaakceptowane": zaakceptowane,
        "Akceptacja [%]": 100 * zaakceptowane / n if n else np.nan,
    }


def analiza_akceptacji(oferty, prog=0.5):
    """Przygotowuje cztery tabele sekcji 8 do Excela i wykresów w PDF."""
    if prog < 0:
        raise ValueError("Próg stabilizacji musi być nieujemny.")

    # Porównujemy tylko oferty, dla których minął cały okres na decyzję.
    pola = [
        "Nr_Oferty", OKRES, "Data_wyceny", "TerminWaznosciOferty", "Data_akceptacji",
        "zaakceptowana", WOLUMEN, "przekroczenie", "kwota_przekroczenia", "Potencjalna strata [PLN]",
    ]
    zakonczone = oferty.loc[oferty["pelna_obserwacja"]]
    dane = zakonczone[pola].copy()
    # Gdy koszt początkowy wynosi zero, pozostawiamy oba wskaźniki procentowe puste.
    koszt = zakonczone["K_Zakup_TGE_PLNzaMWh"].replace(0, np.nan)
    dane["Premia [%]"] = 100 * zakonczone["K_Zmiennosc_PLNzaMWh"] / koszt
    dane["Zmiana FC [%]"] = 100 * (zakonczone["k_zakupu_termin_waznosci_MWh"] - koszt) / koszt
    dane["Kierunek"] = kierunek_fc(dane["Zmiana FC [%]"], prog)
    # where pozostawia NaN poza przekroczeniami, więc te oferty nie zaniżają średniej i P95.
    dane["Nadwyżka [PLN/MWh]"] = dane["kwota_przekroczenia"].where(dane["przekroczenie"])

    premie = []
    zmiany = []
    ryzyko = []
    for dni, grupa in grupy_waznosci(dane):
        # Kwartyle premii liczymy osobno dla każdego okresu ważności.
        z_premia = grupa.dropna(subset=["Premia [%]"])
        if not z_premia.empty:
            # qcut pomija powtarzające się granice. Przy jednej wartości wszystkie oferty trafiają do Q1.
            kwartyle = pd.qcut(z_premia["Premia [%]"], 4, labels=False, duplicates="drop").fillna(0)
            # Numerujemy tylko niepuste grupy. Operator ** dodaje pola ze słownika do wiersza raportu.
            for numer, (_, kwartyl) in enumerate(z_premia.groupby(kwartyle), start=1):
                premie.append({
                    "Dni": dni,
                    "Grupa": f"Q{numer}",
                    "Min [%]": kwartyl["Premia [%]"].min(),
                    "Max [%]": kwartyl["Premia [%]"].max(),
                    **liczby_akceptacji(kwartyl),
                })

        # Odsetek akceptacji zależnie od kierunku zmiany FC.
        for kierunek in ("Spadek", "Stabilizacja", "Wzrost"):
            podgrupa = grupa[grupa["Kierunek"] == kierunek]
            zmiany.append({"Dni": dni, "Grupa": kierunek, "Próg [%]": prog, **liczby_akceptacji(podgrupa)})

        # Ryzyko w podziale na oferty zaakceptowane i niezaakceptowane.
        for flaga, nazwa in [(True, "Zaakceptowane"), (False, "Niezaakceptowane")]:
            podgrupa = grupa[grupa["zaakceptowana"] == flaga]
            nadwyzka = podgrupa["Nadwyżka [PLN/MWh]"]
            wolumen = podgrupa[WOLUMEN].sum()
            strata = podgrupa["Potencjalna strata [PLN]"].sum()
            ryzyko.append({
                "Dni": dni,
                "Oferty": nazwa,
                "Liczba ofert": len(podgrupa),
                "Przekroczenia": podgrupa["przekroczenie"].sum(),
                "Odsetek przekroczeń [%]": 100 * podgrupa["przekroczenie"].mean(),
                "Średnie przekroczenie [PLN/MWh]": nadwyzka.mean(),
                "P95 przekroczenia [PLN/MWh]": nadwyzka.quantile(0.95),
                "Mediana premii [%]": podgrupa["Premia [%]"].median(),
                "Wolumen [MWh]": wolumen,
                "Potencjalna strata [PLN]": strata,
                "Strata [PLN/MWh]": strata / wolumen if wolumen else np.nan,
            })

    return {
        "Akceptacja - premia": pd.DataFrame(premie),
        "Akceptacja - FC": pd.DataFrame(zmiany),
        "Ryzyko a akceptacja": pd.DataFrame(ryzyko),
        "Oferty - akceptacja": dane,
    }


if __name__ == "__main__":
    akceptacja = analiza_akceptacji(df_wyceny)
    print("\nSekcja 8 — Ryzyko według akceptacji i ważności", akceptacja["Ryzyko a akceptacja"].round(3), sep="\n")


# %% 9. Finansowe pokrycie ryzyka przez premię
if __name__ == "__main__":
    # Jedna wycena na ofertę. Obie analizy finansowe korzystają z tych samych
    # cen jednostkowych co backtesting, niezależnie od liczby PPG.
    zmiana_fc = df_wyceny["k_zakupu_termin_waznosci_MWh"] - df_wyceny["K_Zakup_TGE_PLNzaMWh"]
    df_wyceny["Premia [PLN]"] = df_wyceny["K_Zmiennosc_PLNzaMWh"] * df_wyceny[WOLUMEN]
    df_wyceny["Wzrost kosztu [PLN]"] = zmiana_fc.clip(lower=0) * df_wyceny[WOLUMEN]
    df_wyceny["Spadek kosztu [PLN]"] = (-zmiana_fc).clip(lower=0) * df_wyceny[WOLUMEN]

    # Dla akceptacji stosujemy ten sam warunek pełnej obserwacji co w sekcji 8.
    zaakceptowane = df_wyceny["zaakceptowana"] & df_wyceny["pelna_obserwacja"]
    proby_finansowe = {
        "Wszystkie": df_wyceny,
        "Zaakceptowane": df_wyceny[zaakceptowane],
    }

    wyniki_pokrycia = []
    for proba, oferty in proby_finansowe.items():
        for dni, grupa in grupy_waznosci(oferty):
            suma_premii = grupa["Premia [PLN]"].sum()
            wzrost = grupa["Wzrost kosztu [PLN]"].sum()
            spadek = grupa["Spadek kosztu [PLN]"].sum()

            # Wskaźnik dotyczy tylko wzrostów. Wynik netto uwzględnia oba kierunki.
            pokrycie = 100 * suma_premii / wzrost if wzrost > 0 else np.nan
            wyniki_pokrycia.append({
                "Oferty": proba,
                "Dni": dni,
                "Liczba ofert": len(grupa),
                "Suma premii [PLN]": suma_premii,
                "Wzrost kosztu [PLN]": wzrost,
                "Spadek kosztu [PLN]": spadek,
                "Pokrycie [%]": pokrycie,
                "Wynik netto [PLN]": suma_premii - wzrost + spadek,
            })

    df_pokrycie = pd.DataFrame(wyniki_pokrycia)
    print("\nSekcja 9 — Finansowe pokrycie ryzyka przez premię", df_pokrycie.round(2), sep="\n")


# %% Przygotowanie danych do sekcji 10–11
opoznienia = range(1, 31)


def odsetki_dzienne(oferty, kalendarz):
    """Tworzy dzienny szereg do analizy zależności w sekcjach 10 i 11."""
    # W danym dniu każdy numer oferty liczy się raz. Jeśli ma kilka zapisów,
    # w liczniku pojawia się raz, gdy którykolwiek z nich ma przekroczenie.
    unikalne = oferty.groupby(["Data", "Nr_Oferty"], observed=True)["przekroczenie"].max()
    dzienne = unikalne.groupby(level="Data").agg(["size", "sum"]).rename(
        columns={"size": "Liczba ofert", "sum": "Liczba przekroczeń"}
    ).reindex(kalendarz)
    # Zachowujemy pełny kalendarz. Brak ofert to NaN, a dzień z ofertami
    # bez przekroczeń to 0%. Próg zmienia dostępność wyniku, nie daty.
    dzienne["Odsetek bez progu [%]"] = 100 * dzienne["Liczba przekroczeń"].astype(float) / dzienne["Liczba ofert"]
    dzienne["Odsetek przekroczeń [%]"] = dzienne["Odsetek bez progu [%]"].where(
        dzienne["Liczba ofert"] >= MIN_OFERT_DZIENNIE
    )
    return dzienne


if __name__ == "__main__":
    if type(MIN_OFERT_DZIENNIE) is not int or MIN_OFERT_DZIENNIE < 1:
        raise ValueError("MIN_OFERT_DZIENNIE musi być dodatnią liczbą całkowitą.")
    waznosc = "Liczba_dni_wanoci_oferty"
    oferty_dzienne = df_wyceny[["TerminWaznosciOferty", "Nr_Oferty", waznosc, "przekroczenie"]].copy()
    oferty_dzienne["Data"] = oferty_dzienne["TerminWaznosciOferty"].dt.normalize()
    oferty_dzienne = oferty_dzienne.dropna(subset=["Data", "Nr_Oferty", "przekroczenie"])
    kalendarz = pd.DatetimeIndex(oferty_dzienne["Data"].unique(), name="Data").sort_values()
    if len(kalendarz):
        kalendarz = pd.date_range(kalendarz[0], kalendarz[-1], freq="D", name="Data")
    df_odsetki_dzienne = odsetki_dzienne(oferty_dzienne, kalendarz)


# %% 10. Autokorelacja dziennego odsetka przekroczeń
def autokorelacja_odsetka(seria):
    """Mierzy korelację dziennych odsetków przekroczeń dla opóźnień od 1 do 30 dni."""
    # Jedna para ma jedną wagę, niezależnie od liczby ofert w dniach t i t+k.
    # Dla stałego szeregu lub mniej niż dwóch par korelacja jest nieokreślona.
    wyniki = []
    for k in opoznienia:
        # shift(-k) ustawia wynik z dnia t+k obok wyniku z dnia t. Odrzucamy pary z brakami.
        po = seria.shift(-k)
        dostepne = seria.notna() & po.notna()
        dzisiaj = seria[dostepne]
        po_opoznieniu = po[dostepne]
        korelacja = np.nan
        if dzisiaj.nunique() > 1 and po_opoznieniu.nunique() > 1:
            korelacja = dzisiaj.corr(po_opoznieniu, method="pearson")
        wyniki.append((k, len(dzisiaj), korelacja))
    return pd.DataFrame(wyniki, columns=["Opóźnienie", "Liczba par", "Autokorelacja"]).set_index("Opóźnienie")


def porownaj_autokorelacje(dzienne):
    """Zestawia autokorelacje przed zastosowaniem progu liczby ofert i po nim."""
    bez = autokorelacja_odsetka(dzienne["Odsetek bez progu [%]"])
    po = autokorelacja_odsetka(dzienne["Odsetek przekroczeń [%]"])
    return po.join(bez.add_suffix(" bez progu"))


def wedlug_waznosci(tabele, wzor):
    """Łączy wyniki według dni ważności. Przy braku grup zachowuje układ tabeli wzorcowej."""
    if tabele:
        return pd.concat(tabele, names=["Dni ważności"])
    return wzor.iloc[:0].set_index(pd.Index([], name="Dni ważności"), append=True).swaplevel()


if __name__ == "__main__":
    df_autokorelacja = porownaj_autokorelacje(df_odsetki_dzienne)

    # Każda ważność ma własną liczbę ofert, ale ten sam kalendarz.
    odsetki_wg_dni = {}
    autokorelacje_wg_dni = {}
    for dni, grupa in oferty_dzienne.groupby(waznosc, observed=True):
        odsetki_wg_dni[dni] = odsetki_dzienne(grupa, kalendarz)
        autokorelacje_wg_dni[dni] = porownaj_autokorelacje(odsetki_wg_dni[dni])

    df_odsetki_dzienne_dni = wedlug_waznosci(odsetki_wg_dni, df_odsetki_dzienne)
    df_autokorelacja_dni = wedlug_waznosci(autokorelacje_wg_dni, df_autokorelacja)
    print("\nSekcja 10 — Autokorelacja odsetka przekroczeń i liczba par przed i po zastosowaniu progu",
          df_autokorelacja.round(4), df_autokorelacja_dni.groupby(level="Dni ważności").head(1).round(4), sep="\n")


# %% 11. Klasyfikacja dni według percentyli dziennego odsetka przekroczeń
if __name__ == "__main__":
    # Progi opisują historię całej próby. Każdy dzień wnosi jedną obserwację.
    # Wyznaczamy progi od nowa po odfiltrowaniu dni z małą liczbą ofert.
    grupy_ryzyka = ["Standardowe", "Podwyższonego ryzyka", "Wysokiego ryzyka"]

    def analiza_ryzyka_dni(seria):
        """Sprawdza, jak zmienia się odsetek przekroczeń po dniach o różnym poziomie ryzyka."""
        p75, p90 = seria.quantile([.75, .90])
        # Przy P75 = P90 grupa środkowa pozostaje pusta. Dni bez danych nie
        # należą do żadnej grupy, nawet gdy oba progi wynoszą zero.
        grupa = pd.Series(index=seria.index, dtype="object")
        grupa.loc[seria <= p75] = grupy_ryzyka[0]
        grupa.loc[(seria > p75) & (seria <= p90)] = grupy_ryzyka[1]
        grupa.loc[seria > p90] = grupy_ryzyka[2]
        grupa = pd.Categorical(grupa, categories=grupy_ryzyka, ordered=True)
        srednia = seria.mean()
        opis = {"Liczba dni": seria.count(), "Średnia dzienna [%]": srednia,
                "P75 [%]": p75, "P90 [%]": p90}
        # Grupę wyznacza dzień t. Dla t+k bierzemy rzeczywisty odsetek bez
        # względu na jego grupę. To średnia dokładnie po k dniach, nie w oknie.
        wyniki = {}
        for k in opoznienia:
            po = seria.shift(-k).groupby(grupa, observed=False)
            wyniki[k] = pd.DataFrame({"Średni odsetek [%]": po.mean(), "Liczba par": po.count()})
        tabela = pd.concat(wyniki, names=["Opóźnienie", "Grupa"]).swaplevel().sort_index()
        # Pierwsze zejście średniej grupy do poziomu historycznego nie oznacza,
        # że każdy epizod trwał tyle samo. Nie wyciągamy wniosku przez lukę w danych.
        wysokie = tabela.loc[grupy_ryzyka[2], "Średni odsetek [%]"]
        pierwszy_dzien = None
        for dzien, odsetek in wysokie.items():
            if pd.isna(odsetek):
                break
            if odsetek <= srednia:
                pierwszy_dzien = dzien
                break
        opis["Pierwszy dzień na poziomie średniej lub poniżej"] = pierwszy_dzien
        return grupa, opis, tabela

    grupy_bez, opis_bez, ryzyko_bez = analiza_ryzyka_dni(df_odsetki_dzienne["Odsetek bez progu [%]"])
    grupy_po, opis_po, ryzyko_po = analiza_ryzyka_dni(df_odsetki_dzienne["Odsetek przekroczeń [%]"])
    df_odsetki_dzienne["Grupa bez progu"] = grupy_bez
    df_odsetki_dzienne["Grupa"] = grupy_po
    df_progi_ryzyka = pd.DataFrame([opis_bez, opis_po], index=["Bez progu", "Po progu"])
    df_ryzyko_po_dniach = ryzyko_po.join(ryzyko_bez.add_suffix(" bez progu"))
    print("\nSekcja 11 — Progi ryzyka oraz średni odsetek po 1–30 dniach",
          df_progi_ryzyka.round(4), df_ryzyko_po_dniach.xs(1, level="Opóźnienie").round(4), sep="\n")


# %% 12. Zmiany cen FC, premie i przekroczenia według kwartału dostawy
if __name__ == "__main__":
    # melt zamienia kolumny miesięcy na wiersze. Po odrzuceniu zer każdy wiersz
    # opisuje jeden miesiąc, w którym dana oferta przewiduje dostawę.
    # Ten sam numer i daty mogą dotyczyć wycen o różnych parametrach.
    df_dostawy_miesieczne = sql1.melt(
        id_vars=KLUCZ_WYCENY,
        value_vars=list(KOLUMNY_FC), var_name="Miesiąc dostawy", value_name="Wolumen [MWh]",
    )
    df_dostawy_miesieczne = df_dostawy_miesieczne[df_dostawy_miesieczne["Wolumen [MWh]"] > 0].copy()
    df_dostawy_miesieczne["Produkt FC"] = df_dostawy_miesieczne["Miesiąc dostawy"].map(KOLUMNY_FC)
    df_dostawy_miesieczne["Kwartał dostawy"] = pd.to_datetime(
        df_dostawy_miesieczne["Miesiąc dostawy"], format="%Y%m_MWh"
    ).dt.to_period("Q")

    # stack tworzy indeks z daty i produktu FC. reindex pobiera ceny w kolejności
    # wierszy dostaw, osobno na dzień wyceny i na dzień wygaśnięcia.
    ceny_fc = curve_M.stack()
    for data, koszt in [("Data_wyceny", "Koszt FC wycena [PLN]"), ("TerminWaznosciOferty", "Koszt FC koniec [PLN]")]:
        indeks_fc = pd.MultiIndex.from_arrays([
            df_dostawy_miesieczne[data].dt.normalize(), df_dostawy_miesieczne["Produkt FC"]
        ])
        ceny = ceny_fc.reindex(indeks_fc).to_numpy()
        if pd.isna(ceny).any():
            raise ValueError(f"Brak ceny FC dla miesiąca dostawy z dodatnim wolumenem ({data}).")
        df_dostawy_miesieczne[koszt] = ceny * df_dostawy_miesieczne["Wolumen [MWh]"]

    # Sumowanie kosztów i MWh przed wyznaczeniem zmiany ceny zachowuje wagi miesięcy.
    df_dostawy = df_dostawy_miesieczne.groupby(KLUCZ_WYCENY + ["Kwartał dostawy"], as_index=False, dropna=False)[
        ["Wolumen [MWh]", "Koszt FC wycena [PLN]", "Koszt FC koniec [PLN]"]
    ].sum()
    df_dostawy = df_dostawy.merge(
        df_wyceny[KLUCZ_WYCENY + ["K_Zmiennosc_PLNzaMWh", "przekroczenie"]],
        on=KLUCZ_WYCENY, how="left", validate="many_to_one",
    )
    # Kolejne kwartały mają kolejne numery także na przełomie lat. Różnica 0 oznacza
    # kwartał wyceny, 1 następny kwartał, a 4 ten sam kwartał rok później.
    df_dostawy["Kwartały od wyceny"] = (
        df_dostawy["Kwartał dostawy"].astype("int64") - df_dostawy["Data_wyceny"].dt.to_period("Q").astype("int64")
    )
    df_dostawy["Zmiana FC [PLN/MWh]"] = (
        df_dostawy["Koszt FC koniec [PLN]"] - df_dostawy["Koszt FC wycena [PLN]"]
    ) / df_dostawy["Wolumen [MWh]"]
    df_dostawy["Zmiana FC [%]"] = 100 * (
        df_dostawy["Koszt FC koniec [PLN]"] / df_dostawy["Koszt FC wycena [PLN]"].replace(0, np.nan) - 1
    )

    # Brak osobnej stawki premii dla każdego kwartału. Przyjmujemy stawkę z oferty.
    # Przekroczenie kwartalne jest szacunkiem dla części dostawy. Oryginalna
    # kolumna "przekroczenie" nadal opisuje wynik całej oferty.
    df_dostawy["Premia [PLN]"] = df_dostawy["K_Zmiennosc_PLNzaMWh"] * df_dostawy["Wolumen [MWh]"]
    df_dostawy["Premia [%]"] = 100 * df_dostawy["Premia [PLN]"] / (
        df_dostawy["Koszt FC wycena [PLN]"] + df_dostawy["Premia [PLN]"]
    ).replace(0, np.nan)
    df_dostawy["Przekroczenie kwartalne"] = (
        df_dostawy["Zmiana FC [PLN/MWh]"].round(2) > df_dostawy["K_Zmiennosc_PLNzaMWh"]
    )

    def statystyki_dostaw(df_grupa):
        """Podsumowuje ceny, premie i przekroczenia według horyzontu lub kwartału dostawy."""
        return pd.DataFrame({
            "Liczba ofert": df_grupa["Nr_Oferty"].nunique(),
            "Wolumen [MWh]": df_grupa["Wolumen [MWh]"].sum(),
            "Średnia zmiana FC [%]": df_grupa["Zmiana FC [%]"].mean(),
            "Mediana zmiany FC [%]": df_grupa["Zmiana FC [%]"].median(),
            "Odch. std. zmiany FC [%]": df_grupa["Zmiana FC [%]"].std(),
            "P95 zmiany FC [%]": df_grupa["Zmiana FC [%]"].quantile(0.95),
            "Średnia zmiana FC [PLN/MWh]": df_grupa["Zmiana FC [PLN/MWh]"].mean(),
            "Średnia premia [PLN/MWh]": df_grupa["K_Zmiennosc_PLNzaMWh"].mean(),
            "Średnia premia [%]": df_grupa["Premia [%]"].mean(),
            "Przekroczenia kwartalne": df_grupa["Przekroczenie kwartalne"].sum(),
            "Przekroczenia kwartalne [%]": 100 * df_grupa["Przekroczenie kwartalne"].mean(),
            "Oferty z przekroczeniem": df_grupa["przekroczenie"].sum(),
            "Oferty z przekroczeniem [%]": 100 * df_grupa["przekroczenie"].mean(),
        }).round(3)

    # Pierwsza tabela grupuje według odległości od wyceny, druga według kwartału dostawy.
    # Jedna oferta może obejmować kilka kwartałów, więc sumowanie liczebności powiela oferty.
    df_dostawy_horyzont = statystyki_dostaw(df_dostawy.groupby("Kwartały od wyceny"))
    print("\nSekcja 12 — Wyniki według liczby kwartałów od wyceny do dostawy (df_dostawy_horyzont)",
          df_dostawy_horyzont.head(), sep="\n")
    df_dostawy_kwartalne = statystyki_dostaw(df_dostawy.groupby("Kwartał dostawy"))
    print("\nSekcja 12 — Wyniki według kwartału kalendarzowego dostawy (df_dostawy_kwartalne)",
          df_dostawy_kwartalne.head(), sep="\n")


# %% 13. Rekalibracja premii za zmienność
if __name__ == "__main__":
    # Próby z sekcji 9 pozostają stałe. Zmieniamy wyłącznie stawkę premii.
    mnozniki = [0.8, 0.9, 1.0, 1.1, 1.2, 1.3, 1.5]
    wyniki_scenariuszy = []
    for proba, oferty in proby_finansowe.items():
        for dni, grupa in grupy_waznosci(oferty):
            wzrost = grupa["Wzrost kosztu [PLN]"].sum()
            zmiana_fc = grupa["k_zakupu_termin_waznosci_MWh"] - grupa["K_Zakup_TGE_PLNzaMWh"]
            suma_obecnych_premii = grupa["Premia [PLN]"].sum()

            for mnoznik in mnozniki:
                suma_premii = mnoznik * suma_obecnych_premii
                pokrycie = 100 * suma_premii / wzrost if wzrost > 0 else np.nan
                if mnoznik == 1.0:
                    # Wariant bazowy zachowuje zaokrąglenia z backtestingu.
                    przekroczenia = grupa["przekroczenie"]
                    straty = grupa["Potencjalna strata [PLN]"]
                else:
                    premia = mnoznik * grupa["K_Zmiennosc_PLNzaMWh"]
                    # Stawki mają dwa miejsca po przecinku, mnożnik jedno.
                    # Równość kosztu i ceny z premią nie jest przekroczeniem.
                    nadwyzka = (zmiana_fc - premia).round(3)
                    przekroczenia = nadwyzka > 0
                    straty = (nadwyzka.clip(lower=0) * grupa[WOLUMEN]).round(2)

                wyniki_scenariuszy.append({
                    "Oferty": proba,
                    "Dni": dni,
                    "Mnożnik": mnoznik,
                    "Liczba ofert": len(grupa),
                    "Liczba przekroczeń": przekroczenia.sum(),
                    "Odsetek przekroczeń [%]": 100 * przekroczenia.mean(),
                    "Suma premii [PLN]": suma_premii,
                    "Potencjalna strata [PLN]": straty.sum(),
                    "Pokrycie [%]": pokrycie,
                })

    df_rekalibracja = pd.DataFrame(wyniki_scenariuszy)
    print("\nSekcja 13 — Rekalibracja premii przy stałej akceptacji",
          df_rekalibracja[df_rekalibracja["Dni"] == "Razem"].round(3), sep="\n")


# %% 14. Zapis tabel do Excela i raportu PDF
def zapisz_excel(plik, arkusze):
    """Pełna precyzja w komórkach. Format liczbowy dotyczy tylko wyświetlania."""
    with pd.ExcelWriter(plik, engine="xlsxwriter", engine_kwargs={
        "options": {"strings_to_formulas": False, "strings_to_urls": False}
    }) as writer:
        liczba = writer.book.add_format({"num_format": "#,##0.0000"})
        for nazwa, dane in arkusze.items():
            dane.to_excel(writer, sheet_name=nazwa, index=False)
            arkusz = writer.sheets[nazwa]
            arkusz.freeze_panes(1, 2)
            if not dane.empty:
                arkusz.autofilter(0, 0, len(dane), len(dane.columns)-1)
            for i, kol in enumerate(dane):
                # Szerokość według nagłówka i pierwszych 100 wartości.
                najdluzsza_wartosc = dane[kol].head(100).astype(str).str.len().max()
                szerokosc = max(len(kol) + 5, najdluzsza_wartosc, 15)
                format_kolumny = None
                if pd.api.types.is_float_dtype(dane[kol]):
                    format_kolumny = liczba
                arkusz.set_column(i, i, min(szerokosc, 46), format_kolumny)


if __name__ == "__main__":
    zrodlo = "SYMULACJA" if SYMULACJA else "HPR"
    nazwa = f"{zrodlo}_premia_za_zmiennosc_{ROK}"
    zapisz_excel(nazwa + ".xlsx", {
        "Wyniki": df_wyniki,
        "Próba": df_podsumowanie,
        "Wolumen": df_przekroczenia_wolumen.reset_index(),
        "Wolumen i ważność": df_przekroczenia_wolumen_dni.reset_index(),
        "Rozkład ofert": df_rozklad_ofert,
        "Koncentracja TOP": df_top_klientow,
        "Ważenie": df_wazenie,
        **akceptacja,
        "Pokrycie ryzyka": df_pokrycie,
        "Autokorelacja": df_autokorelacja.reset_index(),
        "Autokorelacja wg ważności": df_autokorelacja_dni.reset_index(),
        "Rekalibracja": df_rekalibracja,
    })

    # Tekst po wykresach edytuj w szablon_pdf.py w funkcji dodaj_wnioski().
    plik_wykresy = nazwa + ".pdf"
    generuj_pdf(
        plik_wykresy, rok=ROK, zrodlo=zrodlo,
        df_wazenie=df_wazenie, df_top_klientow=df_top_klientow, akceptacja=akceptacja,
        df_podsumowanie=df_podsumowanie,
        df_struktura=df_struktura,
        df_kwartalne=df_kwartalne,
        df_premia_kwartalna=df_premia_kwartalna,
        df_przekroczenia_kwartalne=df_przekroczenia_kwartalne,
        df_premia_miesieczna=df_premia_miesieczna,
        df_przekroczenia_miesieczne=df_przekroczenia_miesieczne,
        wynik_ofert=wynik_ofert,
        df_backtest_30_dni=df_backtest_30_dni,
        df_okna_percentyle=df_backtest_30_dni_percentyle,
        df_miesieczne=df_miesieczne,
        df_premia_dni=df_premia_dni,
        df_percentyle=df_percentyle,
        df_porownanie_dni=df_porownanie_dni,
        df_przekroczenia_zmiennosc_trend=df_przekroczenia_zmiennosc_trend,
        df_przekroczenia_zmiennosc_dni=df_przekroczenia_zmiennosc_dni,
        df_bez_historii=df_bez_historii,
        poziomy_zmiennosci=poziomy_zmiennosci,
        df_przekroczenia_dzienne=df_przekroczenia_dzienne,
        podsumowanie_dni=podsumowanie_dni,
        df_przekroczenia_wolumen=df_przekroczenia_wolumen,
        strata_razem=strata_razem,
        df_autokorelacja=df_autokorelacja,
        df_pokrycie=df_pokrycie,
        df_rekalibracja=df_rekalibracja,
        df_progi_ryzyka=df_progi_ryzyka,
        df_ryzyko_po_dniach=df_ryzyko_po_dniach,
        min_ofert_dziennie=MIN_OFERT_DZIENNIE,
    )
