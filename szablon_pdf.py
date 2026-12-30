"""Przenośne raporty PDF. Wymagane pakiety: matplotlib, numpy, pandas.

    from szablon_pdf import Raport
    import pandas as pd

    df = pd.DataFrame({"Miesiąc": ["I", "II", "III"], "Strata": [12, 8, 24]})
    raport = Raport(tytul="Analiza ryzyka", okres="2025")
    s = raport.dodaj_strone("Wyniki", uklad="double")
    s.slupkowy(df, x="Miesiąc", y="Strata", jednostka="PLN", panel=1)
    s.tabela(df, panel=2, formaty={"Strata": lambda x: f"{x} zł"})
    raport.zapisz("raport.pdf")

Kolejne przykłady (każdą stronę dodaj przed zapisem):

    s = raport.dodaj_strone("Rozkład", uklad="kpi_chart")
    s.kpi({"Suma": df["Strata"].sum(), "Liczba miesięcy": len(df)})
    s.histogram(df, "Strata", jednostka="PLN", panel=2, koszyki=5)
    s = raport.dodaj_strone("Serie", uklad="vertical")
    s.liniowy(df, x="Miesiąc", y="Strata", panel=1)
    s.pareto(df, "Strata", x="Miesiąc", panel=2)
    opis = raport.dodaj_opis("Podsumowanie")
    opis.naglowek("Wnioski")
    opis.akapit("Tekst zostanie zawinięty i podzielony na strony.")

Własny układ uzyskasz przez s.slupkowy(df, "Strata", pozycja=(.1, .2, .8, .45)).
Panele numerujemy od 1, od lewej do prawej i z góry na dół. Zamiast panelu
można podać pozycja=(lewo, dół, szerokość, wysokość) w ułamkach strony.
Wykres zwraca oś Matplotlib, np. ax.axhline(10). Bez x używany jest indeks.
Jednostki dotyczą etykiet. Dla jednostka="%" wartość 12 oznacza 12%.
"""

# 01. Styl i formatowanie
import math

import numpy as np
import pandas as pd
from matplotlib.font_manager import FontProperties
from matplotlib.patches import Rectangle
from matplotlib.textpath import TextToPath
from matplotlib import rc_context
from matplotlib.figure import Figure
from matplotlib.lines import Line2D
from matplotlib.backends.backend_pdf import PdfPages
from matplotlib.colors import LinearSegmentedColormap
from matplotlib.ticker import FuncFormatter, MaxNLocator

granat, szary, linia = "#102E43", "#52697A", "#DFE7EB"
morski, jasny, koral = "#007D79", "#A9DFD6", "#D45135"
styl = {
    "font.family": ["Calibri", "DejaVu Sans"], "font.size": 12, "pdf.fonttype": 42,
    "text.color": granat, "axes.labelcolor": szary, "axes.edgecolor": "none",
    "xtick.color": szary, "ytick.color": szary, "xtick.major.size": 0, "ytick.major.size": 0,
    "axes.axisbelow": True, "grid.color": linia, "grid.linewidth": 0.7,
    "legend.frameon": False, "legend.fontsize": 11,
}


# Polski zapis liczb stosujemy tylko w etykietach. Dane w tabelach pozostają liczbowe.
def liczba(x, miejsca=1):
    return f"{x:,.{miejsca}f}".replace(",", " ").replace(".", ",")


def _z_jednostka(tekst, jednostka):
    return tekst + ("" if not jednostka or jednostka == "%" else " ") + jednostka


def _format(jednostka="", miejsca=None):
    def etykieta(x, _):
        tekst = liczba(x, miejsca) if miejsca is not None else f"{x:g}".replace(".", ",")
        return _z_jednostka(tekst, jednostka)
    return FuncFormatter(etykieta)


def _zakres(ax, xlim, ylim):
    if xlim is not None:
        ax.set_xlim(xlim)
    if ylim is not None:
        ax.set_ylim(ylim)
    return ax


def _etykiety(dane, x):
    return dane.index if x is None else dane[x]


def pas_tabeli(fig, y, wys, kolor, x=.055, szer=.89):
    fig.add_artist(Rectangle((x, y), szer, wys, transform=fig.transFigure,
                             facecolor=kolor, edgecolor="none", zorder=0))


# 02. Raport i układy stron
UKLADY = {
    "single": [(.12, .19, .78, .49)],
    "double": [(.125, .21, .335, .46), (.59, .21, .335, .46)],
    "vertical": [(.12, .51, .78, .19), (.12, .17, .78, .19)],
    "grid": [(.12, .51, .34, .19), (.59, .51, .34, .19),
             (.12, .17, .34, .19), (.59, .17, .34, .19)],
    "chart_table": [(.11, .215, .42, .46), (.59, .15, .355, .525)],
    "kpi_chart": [(.055, .628, .89, .115), (.12, .19, .78, .35)],
}


class Raport:
    def __init__(self, tytul, okres="", *, naglowek=None):
        self.tytul = tytul
        self.naglowek = naglowek if naglowek is not None else (
            f"{tytul}    /    {okres}" if okres else tytul)
        self.strony = []

    def dodaj_strone(self, tytul, podtytul="", uwaga="", *, temat=None, uklad="single"):
        """Układy: single, double, vertical, grid (2×2), chart_table, kpi_chart."""
        strona = Strona(self, tytul, podtytul, uwaga, temat, uklad)
        self.strony.append(strona)
        return strona

    def dodaj_opis(self, tytul, podtytul="", uwaga="", *, temat=None):
        return StronaTekstowa(self, tytul, podtytul, uwaga, temat)

    @rc_context(styl)
    def zapisz(self, plik):
        """Numeracja uwzględnia kontynuacje tabel i tekstu, także przy ponownym zapisie."""
        if not self.strony:
            raise ValueError("Dodaj co najmniej jedną stronę raportu.")
        with PdfPages(plik, metadata={"Title": self.tytul}) as pdf:
            for nr, strona in enumerate(self.strony, 1):
                fig = strona.fig
                naglowek = f"{nr:02d}"
                if fig.get_label():
                    naglowek += "   /   " + fig.get_label().upper()
                lewy = fig.text(.055, .925, naglowek, color=morski, weight="bold", size=12)
                prawy = fig.text(.945, .047, f"{nr} / {len(self.strony)}", ha="right",
                                 color=morski, weight="bold")
                try:
                    pdf.savefig(fig)
                finally:
                    lewy.remove()
                    prawy.remove()


class Strona:
    @rc_context(styl)
    def __init__(self, raport, tytul, podtytul, uwaga, temat, uklad):
        if uklad not in UKLADY:
            raise ValueError(f"Nieznany układ {uklad!r}. Dostępne układy: {', '.join(UKLADY)}")
        self.raport = raport
        self.uklad = uklad
        self.naglowki = tytul, podtytul, uwaga, temat, uklad
        # Figure nie otwiera okna ani nie rejestruje strony w globalnym pyplot.
        self.fig = fig = Figure(figsize=(14, 8.5), facecolor="white")
        fig.set_label(temat or "")
        fig.text(.945, .925, raport.naglowek, ha="right", color=szary, size=11)
        fig.text(.055, .84, tytul, size=20 if "\n" in tytul else 27, weight="bold")
        fig.text(.055, .795, podtytul, size=13, color=szary)
        fig.add_artist(Line2D([.055, .945], [.095, .095], color=linia, lw=1))
        fig.text(.055, .047, uwaga, size=10, color=szary)

    def _pozycja(self, panel, pozycja):
        if pozycja is not None:
            if len(pozycja) != 4 or pozycja[2] <= 0 or pozycja[3] <= 0:
                raise ValueError("Podaj lewy i dolny brzeg oraz dodatnią szerokość i wysokość.")
            return pozycja
        panele = UKLADY[self.uklad]
        if not 1 <= panel <= len(panele):
            raise ValueError(f"Układ {self.uklad} ma panele od 1 do {len(panele)}.")
        return panele[panel - 1]

    @rc_context(styl)
    def panel(self, panel=1, pozycja=None, tytul="", siatka="y"):
        """Puste osie do własnego rysunku, np. s.panel(2).scatter(x, y)."""
        ax = self.fig.add_axes(self._pozycja(panel, pozycja))
        if tytul:
            ax.set_title(tytul, loc="left", fontsize=14, weight="bold", pad=15)
        if siatka:
            ax.grid(axis=siatka)
        ax.tick_params(pad=7)
        return ax

    # 03. Wskaźniki i tabele
    @rc_context(styl)
    def kpi(self, pary, *, panel=1, pozycja=None, xs=None, rozmiar=23,
            kolor=morski, rozmiar_opisu=11, odstep=.051, va="baseline"):
        """Słownik lub lista par (nazwa, wartość). Wskaźniki wyrównane do góry panelu."""
        pary = list(pary.items() if isinstance(pary, dict) else pary)
        x, y, szer, wys = self._pozycja(panel, pozycja)
        if xs is None:
            xs = [x + i * szer / len(pary) for i in range(len(pary))]
        if len(xs) != len(pary):
            raise ValueError("Podaj po jednej pozycji dla każdego wskaźnika.")
        for lewo, (opis, wartosc) in zip(xs, pary):
            self.fig.text(lewo, y+wys, opis, color=szary, size=rozmiar_opisu, va=va, parse_math=False)
            self.fig.text(lewo, y+wys-odstep, str(wartosc), color=kolor, size=rozmiar,
                          weight="bold", va=va, parse_math=False)

    @rc_context(styl)
    def tabela(self, dane, *, panel=1, pozycja=None, tytul="", kolumny=None, formaty=None,
               xs=None, wyrownanie=None, wys_nag=.045, wys_wiersza=.038, rozmiar=11,
               rozmiar_nag=10.5, pogrub=(), wyroznij=None, pas_od=1, linie=False,
               styl_komorki=None, y_nag=None):
        """Tabela DataFrame. Indeks dodasz przez df.reset_index().

        s.tabela(df, kolumny=["Produkt", "Cena"], formaty={"Cena": lambda x: liczba(x, 2)})
        Domyślnie zawija tekst i powtarza nagłówek na kolejnych stronach.
        xs ustala ręcznie pozycje kolumn na stronie i wyłącza automatyczne zawijanie.
        pogrub przyjmuje numery kolumn od 0, wyroznij numer wiersza od 0.
        Zwraca dolną krawędź tabeli na ostatniej stronie.
        """
        if kolumny is not None:
            dane = dane.loc[:, kolumny]
        nazwy = list(dane.columns)
        if not nazwy:
            raise ValueError("Tabela wymaga przynajmniej jednej kolumny.")
        x, dol, szer, wys = self._pozycja(panel, pozycja)
        gora = dol + wys
        n = len(nazwy)
        auto = xs is None
        if auto:
            xs = x + (np.arange(n) + .5) * szer / n
        if wyrownanie is None:
            wyrownanie = ["center"] * n
        if len(xs) != n or len(wyrownanie) != n:
            raise ValueError("Każda kolumna wymaga pozycji i wyrównania.")
        szer_pkt, wys_pkt = self.fig.get_size_inches() * 72
        formaty = formaty or {}

        def zawin(tekst, rozmiar):
            if not auto:
                return tekst
            return "\n".join(_wiersze(tekst, .93 * szer_pkt * szer / n, rozmiar, "bold"))

        def wysokosc(teksty, minimum, font):
            if not auto:
                return minimum
            wiersze = 1 + max(t.count("\n") for t in teksty)
            return max(minimum, (wiersze * font * 1.35 + 5) / wys_pkt)

        naglowki = [zawin(str(k), rozmiar_nag) for k in nazwy]
        wys_nag = wysokosc(naglowki, wys_nag, rozmiar_nag)

        def naglowek(fig):
            if tytul:
                fig.text(x, gora+.034, tytul, size=14, weight="bold")
            pas_tabeli(fig, gora-wys_nag, wys_nag, granat, x, szer)
            srodek = gora - wys_nag/2 if y_nag is None else y_nag
            for j, nazwa in enumerate(naglowki):
                fig.text(xs[j], srodek, nazwa, ha=wyrownanie[j], va="center",
                         size=rozmiar_nag, weight="bold", color="white", parse_math=False)
            return gora - wys_nag

        strona = self
        y = naglowek(strona.fig)
        numer = 0
        for i, rekord in enumerate(dane.itertuples(index=False, name=None)):
            teksty = []
            for nazwa, wartosc in zip(nazwy, rekord):
                tekst = "—" if pd.isna(wartosc) else str(formaty.get(nazwa, str)(wartosc))
                teksty.append(zawin(tekst, rozmiar))
            h = wysokosc(teksty, wys_wiersza, rozmiar)
            if h + wys_nag > wys + 1e-9:
                raise ValueError("Wiersz nie mieści się w panelu. Poszerz kolumny lub zmniejsz czcionkę.")
            if y - h < dol - 1e-9:
                strona = strona._kontynuacja()
                y = naglowek(strona.fig)
                numer = 0
            y -= h
            if i == wyroznij or numer % 2 == pas_od:
                pas_tabeli(strona.fig, y, h, "#DEEFEE" if i == wyroznij else "#F2F6F8", x, szer)
            if linie:
                pas_tabeli(strona.fig, y, .001, linia, x, szer)
            for j, tekst in enumerate(teksty):
                opcje = dict(size=rozmiar, weight="bold" if j in pogrub or i == wyroznij else "normal")
                if styl_komorki:
                    opcje.update(styl_komorki(nazwy[j], rekord[j]))
                strona.fig.text(xs[j], y+h/2, tekst, ha=wyrownanie[j], va="center",
                                parse_math=False, **opcje)
            numer += 1
        return y

    def _kontynuacja(self):
        strony = self.raport.strony
        kolejna = Strona(self.raport, *self.naglowki)
        strony.insert(strony.index(self) + 1, kolejna)
        return kolejna

    # 04. Wykresy liniowe, słupkowe i histogramy
    @rc_context(styl)
    def liniowy(self, dane, y, *, x=None, panel=1, pozycja=None, tytul="", jednostka="",
                kolor=morski, marker=None, grubosc=1.8, etykieta=None, wypelnienie=None,
                xlim=None, ylim=None, ax=None):
        """Kolejna seria na tej samej osi: s.liniowy(df, "Plan", ax=ax, kolor=koral)."""
        if ax is None:
            ax = self.panel(panel, pozycja, tytul)
        xs, ys = _etykiety(dane, x), dane[y]
        if wypelnienie is not None:
            poziom, ponad, ponizej = wypelnienie
            ax.axhline(poziom, color=granat, lw=.9)
            for barwa, maska in [(ponad, ys > poziom), (ponizej, ys <= poziom)]:
                ax.fill_between(xs, poziom, ys, where=maska, interpolate=True, color=barwa, alpha=.68)
        ax.plot(xs, ys, marker=marker, ms=4, color=kolor, lw=grubosc, label=etykieta)
        if jednostka:
            ax.yaxis.set_major_formatter(_format(jednostka))
        return _zakres(ax, xlim, ylim)

    @rc_context(styl)
    def slupkowy(self, dane, y, *, x=None, panel=1, pozycja=None, tytul="", jednostka="",
                 poziomy=False, kolor=morski, szerokosc=.65, etykiety=None, miejsca=None,
                 styl_etykiet=None, odstep=5, xlim=None, ylim=None):
        """miejsca=2 dodaje wartości na słupkach z dwoma miejscami po przecinku."""
        ax = self.panel(panel, pozycja, tytul, "x" if poziomy else "y")
        wartosci = dane[y].astype(float)
        kategorie = _etykiety(dane, x) if etykiety is None else etykiety
        p = np.arange(len(dane))
        if poziomy:
            slupki = ax.barh(p, wartosci, height=szerokosc, color=kolor)
            ax.set_yticks(p, kategorie)
            ax.set_ylim(len(dane)-.5, -.5)
        else:
            slupki = ax.bar(p, wartosci, width=szerokosc, color=kolor)
            ax.set_xticks(p, kategorie)
        if jednostka:
            (ax.xaxis if poziomy else ax.yaxis).set_major_formatter(_format(jednostka))
        if miejsca is not None:
            napisy = [_z_jednostka(liczba(v, miejsca), jednostka) if pd.notna(v) else "—" for v in wartosci]
            ax.bar_label(slupki, labels=napisy, padding=odstep,
                         **(styl_etykiet or dict(size=11, weight="bold")))
            ax.margins(**({"x": .2} if poziomy else {"y": .2}))
        return _zakres(ax, xlim, ylim)

    @rc_context(styl)
    def histogram(self, dane, wartosci, *, panel=1, pozycja=None, tytul="", jednostka="",
                  koszyki="auto", kolor=morski, xlim=None, ylim=None):
        """koszyki to liczba przedziałów, ich granice lub strategia NumPy, np. 'auto'."""
        ax = self.panel(panel, pozycja, tytul)
        ax.hist(dane[wartosci].dropna(), bins=koszyki, color=kolor, edgecolor="white")
        if jednostka:
            ax.xaxis.set_major_formatter(_format(jednostka))
        return _zakres(ax, xlim, ylim)

    # 05. Przedziały i heatmapy
    @rc_context(styl)
    def przedzialowy(self, dane, dol, gora, srodek=None, *, x=None, panel=1, pozycja=None,
                     tytul="", jednostka="", miejsca=1, etykiety=None, opis_przedzialu=None,
                     opis_srodka=None, odniesienie=None, xlim=None, ylim=None):
        """s.przedzialowy(df, "Min", "Max", "Mediana", x="Produkt", jednostka="PLN")"""
        ax = self.panel(panel, pozycja, tytul, "x")
        y = np.arange(len(dane))
        if odniesienie is not None:
            ax.axvline(odniesienie, color=szary, lw=.9, ls="--")
        ax.hlines(y, dane[dol], dane[gora], color=jasny, lw=12, label=opis_przedzialu)
        if srodek is not None:
            ax.scatter(dane[srodek], y, color=granat, s=60, zorder=3, label=opis_srodka)
        for i, (_, wiersz) in enumerate(dane.iterrows()):
            if pd.isna(wiersz[dol]) and pd.isna(wiersz[gora]):
                ax.text(.5, i, "brak danych", transform=ax.get_yaxis_transform(),
                        ha="center", va="center", size=10, color=szary, backgroundcolor="white")
                continue
            for pole, odstep, strona in [(dol, -5, "right"), (gora, 5, "left")]:
                if pd.notna(wiersz[pole]) and miejsca is not None:
                    tekst = _z_jednostka(liczba(wiersz[pole], miejsca), jednostka)
                    ax.annotate(tekst, (wiersz[pole], i), xytext=(odstep, 0), textcoords="offset points",
                                ha=strona, va="center", size=10)
        ax.set_yticks(y, _etykiety(dane, x) if etykiety is None else etykiety)
        ax.set_ylim(len(dane)-.5, -.5)
        ax.margins(x=.23)
        if jednostka:
            ax.xaxis.set_major_formatter(_format(jednostka))
        if opis_przedzialu or opis_srodka:
            ax.legend(loc="upper center", bbox_to_anchor=(.5, -.10), ncol=2)
        return _zakres(ax, xlim, ylim)

    @rc_context(styl)
    def heatmapa(self, dane, wiersze, kolumny, wartosci, *, panel=1, pozycja=None, tytul="",
                 jednostka="", miejsca=1, kolejnosc_wierszy=None, kolejnosc_kolumn=None,
                 pokaz_wiersze=True, opis=None, vmin=None, vmax=None, kolory=None):
        """s.heatmapa(df, "Region", "Rok", "Udział", jednostka="%")

        Jedna obserwacja na parę kategorii, w kolumnach lub w indeksie.
        Opcjonalne opis(wiersz) zwraca drugą linię tekstu w komórce.
        """
        if wiersze not in dane.columns or kolumny not in dane.columns:
            dane = dane.reset_index()
        tabela = dane.set_index([wiersze, kolumny])
        if not tabela.index.is_unique:
            raise ValueError("Heatmapa wymaga jednej wartości na parę kategorii. Najpierw zagreguj dane.")
        rows = dane[wiersze].unique() if kolejnosc_wierszy is None else kolejnosc_wierszy
        cols = dane[kolumny].unique() if kolejnosc_kolumn is None else kolejnosc_kolumn
        ax = self.panel(panel, pozycja, siatka=None)
        if tytul:
            ax.set_title(tytul, loc="center", fontsize=14, color="black", weight="bold", pad=15)
        if not len(rows) or not len(cols):
            ax.set_axis_off()
            ax.text(.5, .5, "Brak danych", ha="center", va="center")
            return ax
        siatka = tabela.reindex(pd.MultiIndex.from_product([rows, cols]))
        z = siatka[wartosci].to_numpy(dtype=float, na_value=np.nan).reshape(len(rows), len(cols))
        if vmin is None:
            vmin = min(0, np.nanmin(z)) if np.isfinite(z).any() else 0
        if vmax is None:
            vmax = np.nanmax(z) if np.isfinite(z).any() else vmin + 1
            if vmax <= vmin:
                vmax = vmin + 1
        paleta = kolory or ["#EDF6F4", "#93D6C8", "#16877F", "#103953"]
        skala = LinearSegmentedColormap.from_list("raport", paleta)
        skala.set_bad("#E8EAEC")
        ax.imshow(z, cmap=skala, aspect="auto", vmin=vmin, vmax=vmax)
        ax.set_xticks(range(len(cols)), cols)
        ax.set_yticks(range(len(rows)), rows if pokaz_wiersze else [""] * len(rows))
        ax.set_xticks(np.arange(len(cols)-1)+.5, minor=True)
        ax.set_yticks(np.arange(len(rows)-1)+.5, minor=True)
        ax.tick_params(which="minor", length=0)
        ax.grid(which="minor", color="white", lw=3)
        for (i, j), x in np.ndenumerate(z):
            if pd.isna(x):
                ax.text(j, i, "—", ha="center", va="center")
                continue
            kolor = "white" if x > vmin + .59 * (vmax-vmin) else granat
            ax.text(j, i-.13 if opis else i, _z_jednostka(liczba(x, miejsca), jednostka),
                    ha="center", va="center", size=13, weight="bold", color=kolor)
            if opis:
                ax.text(j, i+.19, opis(siatka.iloc[i * len(cols) + j]),
                        ha="center", va="center", size=9, color=kolor)
        return ax

    # 06. Pareto i autokorelacja
    @rc_context(styl)
    def pareto(self, dane, kolumna_wartosci, *, x=None, kolumna_udzialu=None, panel=1,
               pozycja=None, tytul="", jednostka="", prog=80, wyroznij=0, punkty=(),
               opis_osi=None, opis_udzialu="Skumulowany udział", format_x=str,
               max_etykiet=15, xlim=None, ylim=None, ylim_udzialu=(0, 105)):
        """Bez kolumna_udzialu sortuje malejąco i wyznacza udział procentowy.
        Jeśli podano gotowy udział, zachowuje kolejność i wartości z danych.
        """
        if kolumna_udzialu is None:
            dane = dane.dropna(subset=[kolumna_wartosci]).sort_values(
                kolumna_wartosci, ascending=False, kind="stable")
        kwoty = dane[kolumna_wartosci]
        ax = self.panel(panel, pozycja, tytul)
        if kwoty.empty:
            ax.text(.5, .5, "Brak danych", ha="center", va="center")
            return ax
        if kolumna_udzialu is None:
            if (kwoty < 0).any():
                raise ValueError("Do wyliczenia udziałów Pareto podaj wartości nieujemne.")
            suma = kwoty.sum()
            udzial = 100 * kwoty.cumsum() / suma if suma else kwoty * np.nan
        else:
            udzial = dane[kolumna_udzialu]
        etykiety = list(_etykiety(dane, x))
        p = np.arange(len(kwoty))
        ax.bar(p, kwoty, width=.8, color=np.where(p < wyroznij, koral, morski))
        ax.set_xlim(-.7, len(p)-.3)
        if kwoty.max() > 0:
            ax.set_ylim(0, kwoty.max()*1.1)
        ax.set_ylabel(opis_osi or _z_jednostka(str(kolumna_wartosci), jednostka), labelpad=10)
        ax.yaxis.set_major_formatter(_format())
        ticki = p[::max(1, math.ceil(len(p)/max_etykiet))]
        ax.set_xticks(ticki, [format_x(etykiety[j]) for j in ticki], rotation=40, ha="right")
        ax.tick_params(labelsize=10, pad=6)
        prawa = ax.twinx()
        prawa.set_ylim(ylim_udzialu)
        prawa.set_ylabel(opis_udzialu, labelpad=10)
        prawa.yaxis.set_major_formatter(_format("%", 0))
        if prog is not None:
            prawa.axhline(prog, color=szary, lw=1, ls="--")
        prawa.plot(p, udzial, color=granat, lw=2.2, marker="o" if len(p) < 70 else None, ms=3)
        for n in punkty:
            prawa.scatter(n-1, udzial.iloc[n-1], s=64, color=granat, edgecolor="white", zorder=4)
        return _zakres(ax, xlim, ylim)

    @rc_context(styl)
    def autokorelacja(self, dane, wartosci, *, x=None, opoznienia=None, panel=1,
                      pozycja=None, tytul="", opis_osi="r Pearsona", xlim=None, ylim=None,
                      brak="Brak danych do obliczenia korelacji."):
        """Gotowe współczynniki według x lub indeksu. Dla surowej serii podaj opóźnienia,
        np. s.autokorelacja(df, "Cena", opoznienia=range(1, 15)).
        """
        r = dane[wartosci].astype(float)
        if opoznienia is not None:
            r = pd.Series({k: r.autocorr(k) if abs(k) < len(r)-1 else np.nan for k in opoznienia})
        elif x is not None:
            r = pd.Series(r.to_numpy(), index=dane[x])
        ax = self.panel(panel, pozycja, tytul)
        ax.axhline(0, color=granat, lw=.9)
        ax.bar(r.index, r, color=np.where(r < 0, koral, morski), width=.72)
        ax.set_xticks(r.index)
        if len(r):
            ax.set_xlim(r.index.min()-.6, r.index.max()+.6)
        ax.set_ylabel(opis_osi)
        ax.yaxis.set_major_locator(MaxNLocator(nbins=5))
        ax.yaxis.set_major_formatter(_format("", 2))
        ax.tick_params(pad=5, labelsize=10)
        if r.isna().all():
            ax.text(.5, .7, brak, transform=ax.transAxes, ha="center", color=szary)
        elif r.isna().any():
            ax.scatter(r.index[r.isna()], np.zeros(r.isna().sum()), marker="x", color=szary)
        return _zakres(ax, xlim, ylim)


# 07. Tekst z automatycznym łamaniem wierszy i stron
def _wiersze(tekst, szerokosc, rozmiar, waga):
    # Mierzymy szerokość słów w używanej czcionce, żeby utrzymać prawy margines.
    font = FontProperties(size=rozmiar, weight=waga)
    miara = TextToPath()

    def szerokosc_tekstu(s):
        return miara.get_text_width_height_descent(s, font, ismath=False)[0]

    for akapit in tekst.split("\n"):
        wiersz = ""
        for slowo in akapit.split():
            proba = (wiersz + " " + slowo).strip()
            if szerokosc_tekstu(proba) > szerokosc:
                if wiersz:
                    yield wiersz
                while szerokosc_tekstu(slowo) > szerokosc:
                    koniec = 1
                    while koniec < len(slowo) and szerokosc_tekstu(slowo[:koniec+1]) <= szerokosc:
                        koniec += 1
                    yield slowo[:koniec]
                    slowo = slowo[koniec:]
                wiersz = slowo
            else:
                wiersz = proba
        if wiersz or not akapit:
            yield wiersz


class StronaTekstowa:
    """Dodawaj kolejno wskazniki, naglowek, akapit, punkt lub wyroznienie."""
    def __init__(self, raport, tytul, podtytul, uwaga, temat):
        self.strona = raport.dodaj_strone(tytul, podtytul, uwaga, temat=temat)
        self.szer, self.wys = self.strona.fig.get_size_inches() * 72
        self.y = self.wys * .74
        self.dol = self.wys * .125

    def _miejsce(self, wysokosc):
        if self.y - wysokosc < self.dol:
            self.strona = self.strona._kontynuacja()
            self.y = self.wys * .74

    def _tekst(self, x, tekst, rozmiar, kolor=granat, waga="normal"):
        self.strona.fig.text(x, self.y / self.wys, tekst, va="top", fontsize=rozmiar,
                             color=kolor, weight=waga, parse_math=False)

    def wskazniki(self, pary):
        self._miejsce(72)
        self.strona.kpi(pary, pozycja=(.055, 0, .89, self.y/self.wys), va="top", odstep=16/self.wys)
        self.y -= 52
        self.strona.fig.add_artist(Line2D([.055, .945], [self.y / self.wys] * 2, color=linia, lw=1))
        self.y -= 13

    @rc_context(styl)
    def naglowek(self, tekst):
        wiersze = list(_wiersze(tekst, .88 * self.szer, 15, "bold"))
        self._miejsce(22 * len(wiersze) + 40)
        for wiersz in wiersze:
            self._miejsce(22)
            self._tekst(.055, wiersz, 15, granat, "bold")
            self.y -= 22

    def akapit(self, tekst):
        self._blok(tekst)

    def punkt(self, tekst):
        self._blok(tekst, punkt=True)

    def wyroznienie(self, tekst):
        self._blok(tekst, ramka=True)

    @rc_context(styl)
    def _blok(self, tekst, punkt=False, ramka=False):
        x = .072 if punkt or ramka else .055
        waga = "bold" if ramka else "normal"
        szerokosc = (.935 - x - (.015 if ramka else 0)) * self.szer
        wiersze = list(_wiersze(tekst, szerokosc, 12.5, waga))
        odstep = 17
        zapas = 18 if ramka else 0
        # Krótki akapit przenosimy w całości. Dłuższy dzielimy pomiędzy stronami.
        if len(wiersze) <= 5:
            self._miejsce(len(wiersze) * odstep + zapas)
        pierwszy = True
        while wiersze:
            self._miejsce(odstep + zapas)
            ile = int((self.y - self.dol - zapas) / odstep)
            fragment, wiersze = wiersze[:ile], wiersze[ile:]
            if ramka:
                wysokosc = len(fragment) * odstep + zapas
                dol = (self.y - wysokosc) / self.wys
                for szer, kolor in [(.89, "#EDF6F4"), (.004, morski)]:
                    self.strona.fig.add_artist(Rectangle((.055, dol), szer, wysokosc / self.wys,
                                                   transform=self.strona.fig.transFigure, color=kolor, lw=0))
                self.y -= 9
            if punkt and pierwszy:
                self._tekst(.055, "•", 13, morski, "bold")
            for wiersz in fragment:
                self._tekst(x, wiersz, 12.5, granat, waga)
                self.y -= odstep
            if ramka:
                self.y -= 9
            pierwszy = False
        self.y -= 9


# ============================================================================
# 08. Raport HPR — od tego miejsca nazwy pól i treść dotyczą wyłącznie analizy ofert.
# Skrypt kupiec_fc_wagi_trend.py przekazuje gotowe wyniki do generuj_pdf().
# ============================================================================
def _calkowita(x):
    return liczba(x, 0)


def _kwota(x):
    return liczba(x, 2)


def _procent(x):
    return liczba(x, 2) + "%"


def struktura_ofert(raport, podsumowanie, struktura):
    dane = podsumowanie.iloc[0]

    # Starsze zestawienia nie zawierają danych o PPG, klientach i akceptacji.
    def wartosc(pole, formatowanie=_calkowita):
        x = dane.get(pole)
        return "—" if pd.isna(x) else formatowanie(x)

    wskazniki = [(pole, wartosc(pole)) for pole in (
        "Unikalne oferty", "Unikalne PPG", "Unikalni klienci (NIP)")]
    pelne = dane.get("Oferty z pełną obserwacją", dane["Unikalne oferty"])
    uwaga = (f"Akceptację liczymy od wyceny do wygaśnięcia wśród {_calkowita(pelne)} ofert z pełnym okresem obserwacji.")
    maksimum = struktura["Udział [%]"].max()
    na_strone = 8
    wysokosc = min(.055, .336 / max(1, min(len(struktura), na_strone)))

    for od in range(0, max(1, len(struktura)), na_strone):
        strona = raport.dodaj_strone(
            "Zakres analizy i struktura ofert",
            "Sprawdzamy, jak często premia za zmienność pokrywała wzrost kosztu zakupu do dnia wygaśnięcia oferty.",
            uwaga, temat="Zakres analizy")
        fig = strona.fig
        strona.kpi(wskazniki, xs=[.055, .212, .365], pozycja=(.055, .64, .5, .08),
                   kolor=granat, rozmiar_opisu=12, odstep=.056)
        strona.kpi([("Zaakceptowane oferty", wartosc("Zaakceptowane oferty")),
                    ("Odsetek akceptacji", wartosc("Odsetek akceptacji [%]", _procent))],
                   xs=[.561, .775], pozycja=(.561, .64, .38, .08),
                   rozmiar_opisu=12, odstep=.056)

        pas_tabeli(fig, .575, .052, "#F2F6F8")
        for x, pole in [(.075, "Dni wyceny"), (.348, "Pierwsza wycena"), (.655, "Ostatnia wycena")]:
            tekst = wartosc(pole) if pole == "Dni wyceny" else wartosc(pole, lambda d: d.strftime("%d.%m.%Y"))
            fig.text(x, .601, pole, va="center", color=szary, size=11)
            fig.text(x+.115, .601, tekst, va="center", weight="bold", size=12)

        fig.text(.055, .519, "Oferty według okresu ważności", weight="bold", size=14)
        fragment = struktura.iloc[od:od+na_strone][["Liczba ofert", "Udział [%]"]]
        fragment = fragment.rename(columns={"Udział [%]": "Udział"}).rename_axis("Ważność (dni)").reset_index()
        strona.tabela(fragment, pozycja=(.055, .105, .89, .39), xs=[.153, .36, .572],
                      wys_nag=.049, wys_wiersza=wysokosc, rozmiar_nag=12, pogrub=(0,), pas_od=None, linie=True,
                      rozmiar=12, formaty={"Liczba ofert": _calkowita, "Udział": _procent})
        # Wspólna skala także wtedy, gdy struktura zajmuje kilka stron.
        for i, udzial in enumerate(fragment["Udział"]):
            if pd.notna(udzial) and udzial > 0:
                y = .446 - (i + .5) * wysokosc
                pas_tabeli(fig, y-.007, .014, morski, .686, .224 * udzial / maksimum)


def wyniki_okresowe(raport, kwartaly, miesiace):
    # Łączymy wyniki sekcji 2 po okresie wygaśnięcia. Brak przekroczeń
    # pozostawia pustą próbę kwot, więc zamiast zera pokazujemy kreskę.
    n_kw = len(kwartaly[0])
    for od in range(0, n_kw + len(miesiace[0]), 16):
        strona = raport.dodaj_strone(
            "Premie i przekroczenia w czasie",
            "Premia to udział w cenie z premią. Kwota przekroczenia pokazuje, o ile koszt zakupu przewyższył tę cenę.",
            "Kwoty w PLN/MWh dotyczą wyłącznie ofert z przekroczeniem. Kreska oznacza brak danych do obliczenia statystyki.",
            temat="Wyniki według daty wygaśnięcia")
        y = .745
        x = [.07, .25, .385, .49, .63, .785, .928]
        for opis, (liczby, premie, kwoty) in [("Kwartał", kwartaly), ("Miesiąc", miesiace)]:
            start = od if opis == "Kwartał" else od - n_kw
            fragment = liczby.iloc[max(0, start):max(0, start+16)]
            if fragment.empty:
                continue
            dane = pd.DataFrame({
                opis: fragment.index,
                "Oferty": fragment["Liczba ofert"],
                "Przekroczenia": fragment["Liczba przekroczeń"],
                "Odsetek": fragment["Odsetek przekroczeń [%]"],
                "Mediana premii": premie.loc[fragment.index, "Mediana"],
                "Mediana (PLN/MWh)": kwoty.loc[fragment.index, "Mediana"],
                "P95 (PLN/MWh)": kwoty.loc[fragment.index, "95%"],
            })
            y = strona.tabela(
                dane, pozycja=(.055, .1, .89, y-.1), xs=x, wyrownanie=["left"] + ["right"]*6,
                wys_nag=.04, wys_wiersza=.031, pogrub=(0, 3),
                formaty={"Oferty": _calkowita, "Przekroczenia": _calkowita, "Odsetek": _procent,
                         "Mediana premii": _procent, "Mediana (PLN/MWh)": _kwota, "P95 (PLN/MWh)": _kwota})
            y -= .025


def tabele_percentyli(raport, porownanie):
    kolumny = ["N ofert", "N dat", "P50", "P90", "P95", "P99",
               "Mediana premii", "Odsetek przekroczeń [%]", "Średnie przekroczenie [%]"]
    naglowki = ["Dni", *kolumny[:6], "Mediana\npremii", "Odsetek\nprzekroczeń [%]", "Średnie\nprzekroczenie"]
    grupy = [("Struktura próby", 0, 3), ("Zmiany kosztu zakupu", 3, 7), ("Premia i przekroczenia", 7, 10)]
    brzegi = np.array([.055, .115, .195, .265, .345, .425, .505, .585, .685, .815, .945])
    srodki = (brzegi[:-1] + brzegi[1:]) / 2
    formaty = {k: _procent for k in naglowki[3:]}
    formaty.update({"N ofert": _calkowita, "N dat": _calkowita})

    def styl_percentyla(nazwa, wartosc):
        if nazwa == "Dni":
            return dict(size=13)
        if nazwa == "Mediana\npremii" and pd.notna(wartosc):
            return dict(color=morski, weight="bold")
        if nazwa == "Odsetek\nprzekroczeń [%]" and pd.notna(wartosc):
            return dict(color=koral, weight="bold")
        return {}

    for od in range(0, len(porownanie), 6):
        strona = raport.dodaj_strone(
            "Zmiana kosztu zakupu a przekroczenia ceny oferty",
            "P50 i P95 opisują zmianę kosztu względem wyceny bez premii. Przekroczenie występuje, gdy koszt zakupu przewyższa cenę z premią.",
            "N dat oznacza liczbę dni wyceny. Premię odniesiono do ceny bez premii. Odsetek przekroczeń dotyczy ofert o danej długości ważności.",
            temat="Koszt zakupu ofert")
        fig = strona.fig
        dane = porownanie.iloc[od:od+6][kolumny].reset_index()
        dane.columns = naglowki
        # Wspólne granice dla nagłówków grup i kolumn na każdej stronie.
        pas_tabeli(fig, .688, .055, "#214B60")
        for opis, start, koniec in grupy:
            fig.text((brzegi[start]+brzegi[koniec])/2, .7155, opis, ha="center", va="center",
                     size=12, weight="bold", color="white")
        dol = strona.tabela(
            dane, pozycja=(.055, .17, .89, .518), wys_nag=.074, wys_wiersza=.073, linie=True,
            xs=srodki, rozmiar=12, rozmiar_nag=11, pogrub=(0, naglowki.index("P95")),
            formaty=formaty, styl_komorki=styl_percentyla)
        for _, start, _ in grupy[1:]:
            pas_tabeli(fig, .614, .129, "white", brzegi[start]-.0008, .0016)
            pas_tabeli(fig, dol, .614-dol, linia, brzegi[start]-.0005, .001)
        fig.text(.055, .137, "Średnie przekroczenie liczymy tylko dla ofert z przekroczeniem. Dla każdej z nich dzielimy nadwyżkę kosztu przez cenę z premią.",
                 size=11, color=szary)


# 09. Stabilność i warunki rynkowe
def backtesting_percentyli(raport, okna):
    # Wspólna skala pozwala porównać odchylenia między grupami ofert.
    poziomy = okna.index.unique("Percentyle")
    pole = "Odchylenie [p.p.]"
    zakres = okna[pole].dropna()
    dol = min(-1, zakres.min()) * 1.15
    gora = max(1, zakres.max()) * 1.15
    for od in range(0, len(poziomy), 3):
        strona = raport.dodaj_strone(
            "Odchylenie od celu według percentyla oferty",
            "Czerwony obszar pokazuje, o ile odsetek przekroczeń przewyższył oczekiwany poziom. Poniżej zera przekroczeń było mniej.",
            "Data na osi oznacza koniec okna. Każde okno obejmuje 30 dni kalendarzowych, a dwa kolejne okna mają 29 wspólnych dni.",
            temat="Backtesting w oknach 30-dniowych")
        fig = strona.fig
        for i, poziom in enumerate(poziomy[od:od+3]):
            dane = okna.xs(poziom, level="Percentyle")
            ax = strona.liniowy(dane, pole, pozycja=(.19, .56-i*.202, .747, .155),
                                kolor=granat, grubosc=.75, wypelnienie=(0, koral, morski),
                                ylim=(dol, gora))
            fig.text(.055, .633-i*.202, f"P{100*poziom:.0f}", weight="bold", size=19)
            fig.text(.055, .593-i*.202, "Cel "+liczba(100*(1-poziom), 1)+"%", color=szary, size=11)
            ax.yaxis.set_major_formatter(_format("p.p.", 0))
            ax.tick_params(labelsize=10, pad=5)
            daty = dane.index[::max(1, math.ceil(len(dane)/10))]
            ax.set_xticks(daty, [d.strftime("%d.%m.%y") for d in daty])
            ax.margins(x=0)


# Ważność oferty
def waznosc_oferty(raport, df_premia_dni, df_percentyle, cel):
    # Rozkład zmian kosztu zakupu, udział premii oraz kalibracja dla różnych terminów.
    strona = raport.dodaj_strone(
        "Jak zmienia się ryzyko wraz z liczbą dni?",
        f"Po lewej pokazano środkowe 90% zmian kosztu zakupu. Po prawej przerywana linia oznacza wspólny cel {liczba(cel, 0)}% przekroczeń.",
        "Premię wyrażono jako średni procent końcowej ceny oferty. Odsetek przekroczeń dotyczy ofert o danej długości ważności.",
        temat="Ważność oferty")
    dni = df_premia_dni.index
    y = np.arange(len(dni))
    zmiany = df_percentyle.xs("%", level="Jednostka")[["P5", "P50", "P95"]].reindex(dni)
    strona.przedzialowy(zmiany, "P5", "P95", "P50", pozycja=(.103, .23, .332, .422),
                        tytul="Zmiany kosztu zakupu ofert", jednostka="%", odniesienie=0,
                        etykiety=[f"{d} d" for d in dni], opis_przedzialu="P5–P95", opis_srodka="Mediana")

    odsetki = df_premia_dni["Odsetek przekroczeń [%]"]
    ax = strona.panel(pozycja=[.52, .23, .315, .422], tytul="Odsetek ofert z przekroczeniem", siatka="x")
    ax.axvline(cel, color=granat, lw=1.6, ls="--", label=f"Cel {liczba(cel, 0)}%")
    ax.hlines(y, cel, odsetki, color="#B5C9CD", lw=3)
    ax.scatter(odsetki, y, color=koral, s=56, zorder=4, clip_on=False, label="Rzeczywisty")
    for i, d in enumerate(dni):
        x = odsetki.loc[d]
        prawo = x >= cel or x < cel / 2
        ax.annotate(liczba(x) + "%", (x, i), xytext=(9 if prawo else -9, 5), textcoords="offset points",
                    ha="left" if prawo else "right", va="center", color=koral, weight="bold", size=10)
        ax.text(1.19, i, liczba(df_premia_dni.loc[d, "Średnia premia [%]"], 2)+"%",
                transform=ax.get_yaxis_transform(), ha="center", va="center", weight="bold")
    ax.text(1.19, 1.055, "Śr. premia", transform=ax.transAxes, ha="center", weight="bold", color=szary)
    ax.set_yticks(y, [f"{d} d" for d in dni])
    ax.set_ylim(len(dni)-.5, -.5)
    ax.set_xlim(0, max(cel, odsetki.max()) * 1.24)
    ax.xaxis.set_major_formatter(_format("%", 0))
    ax.legend(loc="upper center", bbox_to_anchor=(.5, -.10), ncol=2)


# Warunki rynkowe
def warunki_rynkowe(raport, df_przekroczenia_zmiennosc_trend, df_przekroczenia_zmiennosc_dni,
                    df_bez_historii, poziomy_zmiennosci, dni):
    # Wspólna skala i liczebności ułatwiają porównywanie obu map.
    strona = raport.dodaj_strone(
        "Zależność skuteczności premii za ryzyko od warunków rynkowych\npanujących w momencie wystawienia oferty",
        "Kolor pokazuje odsetek ofert z przekroczeniem. Poniżej podano liczbę przekroczeń i liczbę ofert.",
        f"Zmienność i trend obejmują 20 zmian sesyjnych FC. Pominięto {len(df_bez_historii)} ofert bez notowania w dniu wyceny lub pełnej historii.",
        temat="Warunki rynkowe")
    fig = strona.fig
    fig.text(.056, .4625, "Zmienność", rotation=90, ha="center", va="center",
             size=14, color="black", weight="bold")
    tabele = [
        (df_przekroczenia_zmiennosc_trend, ["Spadkowy", "Boczny", "Wzrostowy"], "Trend cenowy", .164, .247),
        (df_przekroczenia_zmiennosc_dni, dni, "Ważność oferty w dniach", .446, .494),
    ]
    pole = "Odsetek przekroczeń [%]"
    maksimum = math.ceil(max([1] + [t[pole].max() for t, *_ in tabele]))
    for i, (tabela, kolejnosc, tytul, lewo, szerokosc) in enumerate(tabele):
        ax = strona.heatmapa(
            tabela.rename_axis(["Zmienność", "Kategoria"]), "Zmienność", "Kategoria", pole,
            pozycja=(lewo, .25, szerokosc, .425),
            tytul=tytul, jednostka="%", vmin=0, vmax=maksimum, pokaz_wiersze=i == 0,
            kolejnosc_wierszy=poziomy_zmiennosci, kolejnosc_kolumn=kolejnosc,
            opis=lambda w: f"{w['Liczba przekroczeń']:.0f} / {w['Liczba ofert']:.0f}")
    fig.colorbar(ax.images[0], cax=fig.add_axes([.32, .178, .46, .012]),
                 orientation="horizontal", format=_format("%", 0))
    fig.text(.055, .109, "Wagi odpowiadają udziałom miesięcy dostawy w wolumenie wycenionym do dnia sesji. Przy wagach 80% i 20% zmiany +2% i −1% dają łącznie +1,4%.",
             size=10.5, color=szary)


# 10. Ryzyko i koncentracja strat
def zakres_mwh(wiersz):
    dol, gora = wiersz["Dolna granica [MWh]"], wiersz["Górna granica [MWh]"]
    # Dla profili z dokładnością do 0,001 MWh interpolacja dodaje do dwóch cyfr.
    def granica(x):
        return liczba(x, 5).rstrip("0").rstrip(",")

    return granica(dol) if dol == gora else f"{granica(dol)}–{granica(gora)}"


def pytania_o_ryzyko(raport, dni, tabela, strata_razem):
    strona = raport.dodaj_strone(
        "Kiedy i przy jakim wolumenie pojawia się ryzyko?",
        "Porównujemy dni wygaśnięcia i grupy wyznaczone przez percentyle wolumenu unikalnych ofert.",
        "Różnice między grupami nie przesądzają o wpływie samego wolumenu na ryzyko. Każda oferta stanowi osobny scenariusz.",
        temat="Koncentracja ryzyka")
    fig = strona.fig

    def maksimum(pole, opis, miejsca, jednostka, brak):
        wyniki = tabela[pole].dropna()
        if wyniki.empty:
            return "Brak ofert z dostępnym wolumenem."
        if wyniki.max() == 0:
            return brak
        grupa = wyniki.idxmax()
        w = tabela.loc[grupa]
        return (f"{opis} {liczba(w[pole], miejsca)}{jednostka} w grupie {grupa} "
                f"({zakres_mwh(w)} MWh, n = {_calkowita(w['Liczba ofert'])}).")

    koncentracja = (f"Pięć dni z największą liczbą przekroczeń odpowiada za {liczba(dni['Udział 5 dni [%]'])}% przekroczeń."
                     if dni["Dni wygaśnięcia"] >= 5 else "")
    pytania = [
        ("Czy przekroczenia koncentrują się w konkretnych dniach?",
         f"Dni z przekroczeniem stanowiły {dni['Dni z przekroczeniem']} z {dni['Dni wygaśnięcia']} dni wygaśnięcia. {koncentracja}"
         if dni["Dni z przekroczeniem"] else "Nie odnotowano przekroczeń."),
        ("W której grupie najczęściej dochodziło do przekroczeń?",
         maksimum("Odsetek przekroczeń [%]", "Najwyższy odsetek wyniósł", 2, "%",
                  "W żadnej grupie nie odnotowano przekroczeń.")),
        ("Która grupa ma największą potencjalną stratę na MWh?",
         maksimum("Strata na MWh wszystkich ofert [PLN/MWh]", "Najwyższa strata jednostkowa wyniosła",
                  3, " PLN/MWh", "W żadnej grupie nie odnotowano dodatniej straty na MWh.")),
        ("Ile wyniosła łączna potencjalna strata?",
         f"Łącznie {liczba(strata_razem, 2)} zł. " +
         maksimum("Potencjalna strata [PLN]", "Największa kwota to", 2, " zł",
                  "W żadnej grupie nie odnotowano strat.") if not tabela.empty else "Brak wolumenu do wyliczenia strat."),
    ]
    for i, (pytanie, odpowiedz) in enumerate(pytania):
        y = .69 - i*.15
        fig.text(.055, y-.018, f"{i+1:02d}", size=23, color=morski, weight="bold")
        fig.text(.12, y, pytanie, size=15, weight="bold")
        fig.text(.12, y-.048, odpowiedz, size=11.5, color=szary)
        if i < len(pytania)-1:
            pas_tabeli(fig, y-.094, .0015, linia)


def ryzyko_wolumenu(raport, tabela):
    strona = raport.dodaj_strone(
        "Częstość przekroczeń i potencjalna strata na MWh",
        "Odsetek liczymy wśród wszystkich ofert w grupie. Sumę potencjalnych strat dzielimy przez cały wolumen grupy.",
        "Progi są wspólne dla wszystkich okresów ważności. Górna granica należy do grupy, a pierwsza grupa obejmuje także minimum. Pominięto puste grupy.",
        temat="Wolumen oferty")
    fig = strona.fig
    if tabela.empty:
        fig.text(.5, .47, "Brak ofert z dostępnym wolumenem.", ha="center", size=16)
        return
    for i, (pole, tytul, kolor, miejsca) in enumerate([
        ("Odsetek przekroczeń [%]", "Odsetek przekroczeń", morski, 2),
        ("Strata na MWh wszystkich ofert [PLN/MWh]", "Potencjalna strata [PLN/MWh]", koral, 3),
    ]):
        ax = strona.slupkowy(tabela, pole, poziomy=True, kolor=kolor, szerokosc=.45, miejsca=miejsca,
                             pozycja=(.392 + i*.296, .271, .255, .40), tytul=tytul,
                             jednostka="" if i else "%", etykiety=[""]*len(tabela),
                             xlim=(0, (tabela[pole].max() or 1)*1.32))
        ax.xaxis.set_major_locator(MaxNLocator(nbins=4))
        ax.xaxis.set_major_formatter(_format("" if i else "%"))
        ax.tick_params(axis="x", labelsize=10)
        if i == 0:
            for x, napis, ha in [(.055, "Grupa", "left"), (.235, "Wolumen [MWh]", "center"), (.36, "Oferty", "right")]:
                fig.text(x, .701, napis, weight="bold", size=12, ha=ha)
            for j, (grupa, w) in enumerate(tabela.iterrows()):
                y = .671 - (j+.5) * .40 / len(tabela)
                fig.text(.055, y, grupa, va="center", weight="bold", size=11)
                fig.text(.235, y, zakres_mwh(w), va="center", ha="center", size=11)
                fig.text(.36, y, _calkowita(w["Liczba ofert"]), va="center", ha="right", size=11)
    pas_tabeli(fig, .122, .075, "#F2F6F8")
    fig.text(.07, .152, "Wpływ powtórzeń", weight="bold", color=granat)
    fig.text(.22, .16, "Ponawianie ofert może zwiększać wpływ jednego klienta na wynik grupy.\n"
             "Wpływ powtórzeń oceniamy osobno według NIP klienta i punktu poboru gazu (PPG).",
             va="center", size=11.5, color=szary)


# Koncentracja strat
def koncentracja_strat(raport, df_przekroczenia_dzienne, df_przekroczenia_wolumen, strata_razem):
    pole_straty = "Potencjalna strata [PLN]"
    # Na tej stronie wybieramy dni o największej kwocie strat. W sekcji 5 decydowała liczba przekroczeń.
    ranking = df_przekroczenia_dzienne.nlargest(10, pole_straty)
    udzial = 100 * ranking[pole_straty].sum() / (strata_razem or np.nan)
    strona = raport.dodaj_strone(
        "Największe potencjalne straty według daty i wolumenu",
        f"Na {len(ranking)} dni o największej wartości strat przypada {liczba(udzial)}% łącznej kwoty "
        f"({liczba(ranking[pole_straty].sum(), 0)} zł z {liczba(strata_razem, 0)} zł)." if strata_razem
        else "W analizowanym okresie nie wystąpiły straty.",
        "Kwoty dotyczą hipotetycznej realizacji ofert po cenie FC z dnia wygaśnięcia. Ten sam PPG może wystąpić w kilku ofertach.",
        temat="Koncentracja ryzyka")
    fig = strona.fig
    ax = strona.panel(pozycja=[.055, .245, .421, .43], tytul="Dni o największej potencjalnej stracie", siatka=None)
    ax.set(xlim=(0, 100), ylim=(len(ranking)-.5, -1.5))
    ax.axis("off")
    for x, napis in [(10, "Wygaśnięcie"), (34, "Przekroczenia / oferty"), (77, "Potencjalna strata")]:
        ax.text(x, -1, napis, color=szary, size=10, ha="center", va="center")
    for i, (data, w) in enumerate(ranking.iterrows()):
        if i % 2 == 0:
            ax.axhspan(i-.5, i+.5, color="#F1F6F7", lw=0)
        ax.text(10, i, data.strftime("%d.%m.%Y"), ha="center", va="center", size=11)
        ax.text(34, i, f"{w['Liczba przekroczeń']:.0f} / {w['Liczba ofert']:.0f}", ha="center", va="center")
        ax.barh(i, 26*w[pole_straty]/(ranking[pole_straty].max() or 1), left=49, height=.42, color=koral)
        ax.text(99, i, liczba(w[pole_straty], 0)+" zł", ha="right", va="center", weight="bold", size=11)
    ax.text(0, -.16, "Ranking według kwoty straty w dniu wygaśnięcia.", transform=ax.transAxes, color=szary, size=11)

    if df_przekroczenia_wolumen.empty:
        fig.text(.71, .47, "Brak ofert z dostępnym wolumenem.", ha="center", size=13)
        return
    ax = strona.panel(pozycja=[.668, .245, .269, .43], tytul="Udział w wolumenie i stratach", siatka="x")
    wolumen = df_przekroczenia_wolumen["Wolumen [MWh]"]
    y = np.arange(len(wolumen))
    for przesuniecie, wartosci, kolor, opis in [
        (-.17, 100 * wolumen / wolumen.sum(), morski, "Wolumen"),
        (.17, df_przekroczenia_wolumen["Udział w stratach [%]"], koral, "Potencjalne straty"),
    ]:
        if wartosci.notna().any():
            slupki = ax.barh(y+przesuniecie, wartosci, height=.28, color=kolor, label=opis)
            ax.bar_label(slupki, labels=[liczba(x)+"%" for x in wartosci], padding=5, size=10)
    etykiety = [f"{grupa}   ·   n = {_calkowita(w['Liczba ofert'])}\n{zakres_mwh(w)} MWh"
                for grupa, w in df_przekroczenia_wolumen.iterrows()]
    ax.set_yticks(y, etykiety, fontsize=10)
    ax.invert_yaxis()
    ax.margins(x=.23, y=.04)
    ax.xaxis.set_major_locator(MaxNLocator(nbins=4))
    ax.xaxis.set_major_formatter(_format("%"))
    ax.legend(loc="upper center", bbox_to_anchor=(.5, -.11), ncol=2)


# Sekcja 7. Dwa porównania na odrębnych poziomach i koncentracja wśród NIP.
def struktura_klientow(raport, wazenie, top):
    strona = raport.dodaj_strone(
        "Czy wielokrotne wyceny tych samych klientów wpływają na wyniki?",
        "W każdym okresie ważności wyrównujemy łączną wagę każdego NIP lub PPG. Wynik porównujemy z tymi samymi wycenami bez wag.",
        "Analiza wrażliwości uzupełnia backtesting ofert. Przekroczenia obliczamy oddzielnie dla NIP i PPG z kwot w PLN przed zaokrągleniem.",
        temat="Struktura klientów")
    fig = strona.fig
    if wazenie.empty:
        fig.text(.055, .65, "Brak pozycji NIP i PPG.", color=szary)
        return

    baza, rowne = "Bez wag [%]", "Równe wagi [%]"
    zmiana = "Różnica [p.p.]"
    porownanie = wazenie[wazenie["Waga"].isin(["NIP", "PPG"])]
    razem = porownanie[porownanie["Dni"] == "Razem"].set_index("Poziom")
    okresy = porownanie[porownanie["Dni"] != "Razem"]
    najwieksza = okresy.loc[okresy[zmiana].abs().idxmax()]
    maksimum = max(1, okresy[[baza, rowne]].max().max() * 1.12)
    fig.text(.055, .711, "Odsetek przekroczeń według ważności oferty", size=14, weight="bold")

    # Wspólna skala i po dwa słupki dla każdej długości ważności.
    for i, poziom in enumerate(("NIP", "PPG")):
        dane = okresy[okresy["Poziom"] == poziom]
        x = np.arange(len(dane))
        ax = strona.panel(pozycja=(.093 + i*.256, .35, .218, .277))
        ax.set_title(poziom, loc="left", size=12, weight="bold", pad=10)
        ax.bar(x-.19, dane[baza], width=.36, color="#A1B8C5", label="Bez wag")
        ax.bar(x+.19, dane[rowne], width=.36, color=morski, label="Równe wagi")
        ax.set_xticks(x, [f"{d} d" for d in dane["Dni"]])
        ax.set_ylim(0, maksimum)
        ax.yaxis.set_major_locator(MaxNLocator(nbins=5))
        ax.yaxis.set_major_formatter(_format("%"))
        ax.tick_params(labelsize=10)
        if i == 0:
            ax.legend(loc="upper center", bbox_to_anchor=(1.08, -.16), ncol=2)

    # TOP wyznacza liczba wycen klienta, a oba udziały dotyczą tej samej grupy.
    klienci = top[(top["Poziom"] == "NIP") & (top["Dni"] == "Razem")]
    fig.text(.625, .711, "Najczęściej wyceniani klienci", size=14, weight="bold")
    fig.text(.625, .657, "Udział w wycenach i przekroczeniach na poziomie NIP", color=szary, size=11)
    ax = strona.panel(pozycja=(.684, .35, .252, .277), siatka="x")
    y = np.arange(len(klienci))
    for przesuniecie, pole, kolor, opis in [
        (-.18, "Udział wycen [%]", granat, "Wyceny"),
        (.18, "Udział przekroczeń [%]", koral, "Przekroczenia"),
    ]:
        wartosci = klienci[pole]
        slupki = ax.barh(y+przesuniecie, wartosci.fillna(0), color=kolor, height=.28, label=opis)
        napisy = [liczba(v, 1)+"%" if pd.notna(v) else "—" for v in wartosci]
        ax.bar_label(slupki, labels=napisy, padding=4, size=10, weight="bold")
    ax.set_yticks(y, [f"TOP {p}%" for p in klienci["TOP [%]"]])
    ax.invert_yaxis()
    ax.margins(x=.23)
    ax.xaxis.set_major_locator(MaxNLocator(nbins=4))
    ax.xaxis.set_major_formatter(_format("%"))
    ax.tick_params(labelsize=10)
    ax.legend(loc="upper center", bbox_to_anchor=(.43, -.16), ncol=2)

    def roznica(x):
        return ("+" if x > 0 else "") + liczba(x, 2) + " p.p."

    pary = []
    for poziom, w in razem.iterrows():
        pary.append((f"{poziom}  /  cała próba", f"{_procent(w[baza])} → {_procent(w[rowne])}   ({roznica(w[zmiana])})"))
    dni = najwieksza["Dni"]
    termin = "1 dzień" if dni == 1 else f"{dni} dni"
    pary.append(("Największa zmiana bezwzględna", f"{najwieksza['Poziom']}  ·  {termin}  ·  {roznica(najwieksza[zmiana])}"))
    pas_tabeli(fig, .119, .108, "#EDF6F4")
    strona.kpi(pary, pozycja=(.071, .12, .87, .074), xs=[.071, .369, .674],
               rozmiar=14, odstep=.045, kolor=granat)


# Sekcja 8. Porównanie opisowe. Szczegóły według ważności są w Excelu.
def akceptacja_ofert(raport, tabele):
    def razem(nazwa):
        dane = tabele[nazwa]
        return dane[dane["Dni"] == "Razem"] if not dane.empty else dane

    premia = razem("Akceptacja - premia")
    fc = razem("Akceptacja - FC")
    ryzyko = razem("Ryzyko a akceptacja")
    strona = raport.dodaj_strone(
        "Jak akceptacja ofert wiąże się z premią i ryzykiem?",
        "Porównujemy akceptację według udziału premii w koszcie początkowym oraz zmiany FC od wystawienia do wygaśnięcia oferty.",
        "Średnia i P95 dotyczą tylko dodatnich przekroczeń. Potencjalną stratę dzielimy przez cały wolumen grupy. Kwoty podano w PLN/MWh.",
        temat="Akceptacja ofert")
    fig = strona.fig
    if not ryzyko["Liczba ofert"].sum():
        fig.text(.055, .65, "Brak ofert z pełnym okresem obserwacji.", color=szary)
        return

    odsetek = "Akceptacja [%]"
    maksimum = max(5, fc[odsetek].max(), premia[odsetek].max() if not premia.empty else 0)
    prog = _format("%")(fc["Próg [%]"].iloc[0])
    for lewo, dane, tytul, kolor in [
        (.093, premia, "Akceptacja według udziału premii w koszcie początkowym", morski),
        (.57, fc, "Akceptacja według zmiany FC do wygaśnięcia", granat),
    ]:
        if dane.empty or dane[odsetek].isna().all():
            fig.text(lewo, .60, "Brak porównywalnych kosztów zakupu.", color=szary)
            continue
        if dane is premia:
            podpisy = [f"{liczba(a, 2)}–{liczba(b, 2)}%" for a, b in zip(dane["Min [%]"], dane["Max [%]"])]
        else:
            podpisy = [f"Spadek > {prog}", f"Stabilnie ±{prog}", f"Wzrost > {prog}"]
        etykiety = [f"{opis}\nn = {_calkowita(n)}" for opis, n in zip(podpisy, dane["Liczba ofert"])]
        ax = strona.slupkowy(dane, odsetek, tytul=tytul, jednostka="%", miejsca=1,
                             pozycja=(lewo, .474, .373, .206), kolor=kolor, szerokosc=.57,
                             etykiety=etykiety, ylim=(0, maksimum*1.23))
        ax.tick_params(labelsize=10, pad=5)
        ax.yaxis.set_major_locator(MaxNLocator(nbins=4))

    naglowki = ["Oferty", "Liczba ofert", "Przekroczenia", "Odsetek\nprzekroczeń", "Średnia\nnadwyżka",
                "P95\nnadwyżki", "Mediana\npremii", "Strata\nna MWh"]
    tabela = ryzyko[["Oferty", "Liczba ofert", "Przekroczenia", "Odsetek przekroczeń [%]",
                     "Średnie przekroczenie [PLN/MWh]", "P95 przekroczenia [PLN/MWh]",
                     "Mediana premii [%]", "Strata [PLN/MWh]"]].copy()
    tabela.columns = naglowki
    strona.tabela(tabela, pozycja=(.055, .17, .89, .195), wys_nag=.062, wys_wiersza=.058,
                  xs=[.067, .263, .371, .482, .59, .683, .787, .891], wyrownanie=["left"] + ["center"]*7,
                  pogrub=(0, 3, 7), rozmiar=11.5, pas_od=0,
                  formaty=dict(zip(naglowki[1:], [_calkowita, _calkowita, _procent, _kwota,
                                                   _kwota, _procent, lambda x: liczba(x, 3)])))

    if len(premia) > 1:
        niska, wysoka = premia[odsetek].iloc[[0, -1]]
        fig.text(.055, .13, f"Akceptacja w grupach z najniższą i najwyższą premią wyniosła "
                 f"{_procent(niska)} i {_procent(wysoka)}. Różnica to {liczba(abs(niska-wysoka), 2)} p.p.",
                 weight="bold", size=12, color=morski)


# Sekcja 9. Porównanie premii i zmian kosztu dla dwóch prób ofert.
def pokrycie_ryzyka(raport, wyniki):
    razem = wyniki[wyniki["Dni"] == "Razem"].set_index("Oferty")
    szczegoly = wyniki[wyniki["Dni"] != "Razem"]
    okresy = sorted(szczegoly["Dni"].unique())
    skala = 1_000_000 if razem["Suma premii [PLN]"].max() >= 1_000_000 else 1
    jednostka = "mln zł" if skala > 1 else "zł"
    maksimum = max(100, szczegoly["Pokrycie [%]"].max())

    for od in range(0, len(okresy), 7):
        dni = okresy[od:od+7]
        x = np.arange(len(dni))
        strona = raport.dodaj_strone(
            "Czy premie pokrywają wzrost kosztu zakupu?",
            f"Pokrycie to suma premii podzielona przez sumę wzrostów kosztu. Wynik netto to premie plus spadki kosztu minus wzrosty. Kwoty w {jednostka}.",
            "W próbie zaakceptowanych ofert uwzględniamy zakończone okresy obserwacji. Gdy koszt nie wzrósł, pokrycie jest nieokreślone.",
            temat="Finansowe pokrycie ryzyka")
        fig = strona.fig
        for lewo, proba, tytul in [(.055, "Wszystkie", "Wszystkie oferty"),
                                   (.525, "Zaakceptowane", "Oferty zaakceptowane")]:
            suma = razem.loc[proba]
            n = suma["Liczba ofert"]
            fig.text(lewo, .722, tytul, weight="bold", size=15)
            fig.text(lewo+.42, .722, f"n = {_calkowita(n)}", ha="right", color=szary, size=12)
            if not n:
                fig.text(lewo, .60, "Brak ofert zaakceptowanych z pełną obserwacją.", color=szary)
                continue

            # Kolory kwot w podsumowaniu odpowiadają słupkom poniżej.
            for i, (nazwa, pole, kolor) in enumerate([
                ("Suma premii", "Suma premii [PLN]", morski),
                ("Wzrost kosztu", "Wzrost kosztu [PLN]", koral),
                ("Pokrycie", "Pokrycie [%]", granat),
                ("Wynik netto", "Wynik netto [PLN]", granat),
            ]):
                wartosc = liczba(suma[pole] / skala, 2 if skala > 1 else 0)
                if pole == "Pokrycie [%]":
                    wartosc = liczba(suma[pole]) + "%" if pd.notna(suma[pole]) else "—"
                fig.text(lewo+i*.108, .674, nazwa, size=11, color=kolor, weight="bold")
                fig.text(lewo+i*.108, .635, wartosc, size=16, color=kolor, weight="bold")

            dane = szczegoly[szczegoly["Oferty"] == proba].set_index("Dni").reindex(dni)
            ax = strona.panel(pozycja=(lewo+.043, .42, .377, .162))
            for przesuniecie, pole, kolor in [
                (-.18, "Suma premii [PLN]", morski), (.18, "Wzrost kosztu [PLN]", koral)
            ]:
                kwoty = dane[pole] / skala
                slupki = ax.bar(x+przesuniecie, kwoty, width=.33, color=kolor)
                if skala > 1:
                    napisy = [liczba(v) if pd.notna(v) else "" for v in kwoty]
                    ax.bar_label(slupki, labels=napisy, padding=3, size=9, color=kolor)
            ax.margins(y=.18)
            ax.set_xlim(-.5, len(dni)-.5)
            ax.set_xticks([])
            ax.yaxis.set_major_locator(MaxNLocator(nbins=3))
            ax.yaxis.set_major_formatter(_format())
            ax.tick_params(labelsize=10, pad=5)

            ax = strona.panel(pozycja=(lewo+.043, .213, .377, .148), siatka=None)
            ax.axhline(100, color=szary, lw=1.3, ls="--", zorder=1)
            ax.plot(x, dane["Pokrycie [%]"], color=granat, lw=2, marker="o", ms=5)
            ax.set_xlim(-.5, len(dni)-.5)
            ax.set_ylim(0, maksimum*1.35)
            ax.set_yticks([100], ["100%"])
            ax.set_xticks(x, ["1 dzień" if d == 1 else f"{d} dni" for d in dni])
            ax.tick_params(labelsize=10, pad=5)
            for i, wartosc in enumerate(dane["Pokrycie [%]"]):
                if pd.notna(wartosc):
                    ax.annotate(liczba(wartosc, 0)+"%", (i, wartosc), xytext=(0, 8),
                                textcoords="offset points", ha="center", size=10, weight="bold",
                                bbox=dict(facecolor="white", edgecolor="none", pad=0.3))
                else:
                    ax.text(i, maksimum*.55, "—", ha="center", color=szary)
            pas_tabeli(fig, .113, .045, "#F2F6F8", x=lewo, szer=.42)
            fig.text(lewo+.005, .135, "Netto", va="center", size=10, weight="bold")
            for i, kwota in enumerate(dane["Wynik netto [PLN]"]):
                tekst = liczba(kwota/skala, 2 if skala > 1 else 0) if pd.notna(kwota) else "—"
                fig.text(lewo+.043+.377*(i+.5)/len(dni), .135, tekst,
                         ha="center", va="center", size=10, weight="bold")


# Sekcje 10 i 11. Zależność w czasie
def wynik_z_liczebnoscia(wartosc, n, jednostka=""):
    tekst = "—" if pd.isna(wartosc) else liczba(wartosc, 2 if jednostka else 3) + jednostka
    return f"{tekst}  ({liczba(n, 0)})"


def tabela_opoznien(strona, gora, wysokosc, naglowki, wiersze, szer_opisu, wyroznij=None):
    """Pierwsza kolumna opisuje próbę, kolejne odpowiadają opóźnieniom."""
    xs = np.linspace(.055 + szer_opisu, .945, len(naglowki))
    pozycje = [.067, *((xs[:-1] + xs[1:]) / 2)]
    strona.tabela(pd.DataFrame(wiersze, columns=naglowki), pozycja=(.055, .1, .89, gora-.1),
                  xs=pozycje, wyrownanie=["left"] + ["center"]*(len(naglowki)-1),
                  wys_nag=.037, wys_wiersza=wysokosc, rozmiar=10.5, pas_od=0,
                  pogrub=(0,), wyroznij=wyroznij)


def ryzyko_po_dniach(raport, wyniki, progi, minimum, autokorelacja):
    przed, po = progi.loc["Bez progu"], progi.loc["Po progu"]
    srednia = po["Średnia dzienna [%]"]

    def proc(x):
        return "—" if pd.isna(x) else liczba(x, 2) + "%"

    k = po["Pierwszy dzień na poziomie średniej lub poniżej"]
    wysokie = wyniki.loc["Wysokiego ryzyka", "Średni odsetek [%]"]
    if pd.notna(k):
        opis = (f"Po dniach wysokiego ryzyka średni odsetek po raz pierwszy nie przekroczył średniej historycznej "
                f"w {int(k)}. dniu ({proc(wysokie.at[int(k)])}).")
    elif wysokie.notna().all():
        opis = "Po dniach wysokiego ryzyka średni odsetek pozostawał powyżej średniej historycznej dla wszystkich 30 opóźnień."
    else:
        opis = "Brakuje par dni, aby określić, kiedy po dniach wysokiego ryzyka średni odsetek wraca do poziomu historycznego."
    strona = raport.dodaj_strone(
        "Jak długo utrzymuje się podwyższony odsetek przekroczeń?",
        opis, "Strzałki pokazują wpływ progu liczby ofert. Każdy dzień ma równą wagę. W nawiasach podano liczbę par dni. Małe grupy dają mniej stabilne wyniki.",
        temat="Dzienne odsetki przekroczeń")
    fig = strona.fig
    fig.text(.055, .732, f"Minimum ofert dziennie  {minimum}", color=morski, weight="bold", size=12)
    for x, pole, opis in [(.32, "P75 [%]", "P75"), (.51, "P90 [%]", "P90"), (.71, "Średnia dzienna [%]", "Średnia")]:
        fig.text(x, .732, f"{opis}   {proc(przed[pole])} → {proc(po[pole])}", size=11.5, weight="bold")

    korelacja = autokorelacja.at[1, "Autokorelacja"]
    liczba_par = autokorelacja.at[1, "Liczba par"]
    wynik = "r = " + liczba(korelacja, 3) if pd.notna(korelacja) else "brak zmienności lub za mało par"
    fig.text(.055, .685, f"Korelacja Pearsona dla opóźnienia 1 dnia   ·   {wynik}   ·   liczba par po zastosowaniu progu  {_calkowita(liczba_par)}",
             color=szary, size=11)
    ax = strona.panel(pozycja=(.091, .4, .852, .215))
    wiersze = []
    style = [(morski, "o", "≤ P75"), ("#A16508", "s", "> P75 do P90"), (koral, "^", "> P90")]
    for grupa, (kolor, marker, zakres) in zip(wyniki.index.unique("Grupa"), style):
        dane = wyniki.loc[grupa]
        strona.liniowy(dane, "Średni odsetek [%]", ax=ax, marker=marker, kolor=kolor, etykieta=grupa)
        wiersz = [f"{grupa}  ({zakres})"]
        for k, suffix in [(1, " bez progu"), (1, ""), (3, ""), (7, ""), (14, ""), (30, "")]:
            wiersz.append(wynik_z_liczebnoscia(dane.at[k, "Średni odsetek [%]" + suffix],
                                               dane.at[k, "Liczba par" + suffix], "%"))
        wiersze.append(wiersz)
    if pd.notna(srednia):
        ax.axhline(srednia, color=granat, ls="--", lw=1.5, label=f"Średnia historyczna {proc(srednia)}")
    if wyniki["Średni odsetek [%]"].isna().all():
        ax.text(.5, .72, "Brak par dni spełniających próg.", transform=ax.transAxes, ha="center", color=szary)
    ax.set_xticks(wysokie.index)
    ax.set_xlim(wysokie.index.min()-.5, wysokie.index.max()+.5)
    ax.set_ylim(0, max(1, ax.get_ylim()[1]))
    ax.yaxis.set_major_formatter(_format("%", 1))
    ax.yaxis.set_major_locator(MaxNLocator(nbins=5))
    ax.tick_params(pad=5, labelsize=10)
    ax.legend(loc="lower center", bbox_to_anchor=(.5, 1.01), ncol=4, fontsize=11)
    fig.text(.055, .324, "Średni odsetek według grupy dnia początkowego", weight="bold", size=12)
    fig.text(.945, .324, "Liczba dni kalendarzowych od wygaśnięcia", ha="right", color=szary, size=11)
    tabela_opoznien(strona, .306, .046,
                    ["Dni początkowe", "1 dzień bez progu", "1 dzień", "3 dni", "7 dni", "14 dni", "30 dni"],
                    wiersze, .242)


# Sekcja 13. Porównanie scenariuszy przed wnioskami.
def rekalibracja_premii(raport, wyniki, cel):
    pole = "Odsetek przekroczeń [%]"
    wszystkie = wyniki[wyniki["Oferty"] == "Wszystkie"]
    razem = wszystkie[wszystkie["Dni"] == "Razem"].set_index("Mnożnik")
    mnozniki = list(razem.index)
    etykiety = [liczba(m) for m in mnozniki]
    aktualny = mnozniki.index(1.0)
    okresy = sorted(wszystkie.loc[wszystkie["Dni"] != "Razem", "Dni"].unique())
    podtytul = (f"Przy obecnej premii odsetek przekroczeń wynosi {liczba(razem.at[1.0, pole], 2)}%. "
                f"Po podwyżce o 10% wyniósłby {liczba(razem.at[1.1, pole], 2)}% dla tej samej próby ofert.")

    for od in range(0, len(okresy), 7):
        dni = okresy[od:od+7]
        strona = raport.dodaj_strone(
            "Jak zmiana premii wpływa na ryzyko przekroczeń?",
            podtytul,
            "Zakładamy niezmienioną akceptację ofert, wolumeny i ceny FC. Mnożnik 1,0 oznacza obecną premię. Ciemniejsze pola oznaczają wyższy odsetek przekroczeń.",
            temat="Rekalibracja premii za zmienność")
        fig = strona.fig
        fig.text(.055, .719, "Odsetek przekroczeń według mnożnika", size=14, weight="bold")
        fig.text(.53, .719, "Wszystkie oferty według ważności", size=14, weight="bold")
        ax = strona.panel(pozycja=(.093, .387, .356, .242))
        ax.axvspan(.98, 1.02, color="#DFEDEE")
        for proba, kolor, marker in [("Wszystkie", morski, "o"), ("Zaakceptowane", koral, "s")]:
            seria = wyniki[(wyniki["Oferty"] == proba) & (wyniki["Dni"] == "Razem")]
            if seria[pole].notna().any():
                ax.plot(seria["Mnożnik"], seria[pole], marker=marker, lw=2, ms=5, color=kolor, label=proba)
        ax.axhline(cel, color=granat, ls="--", lw=1.2, label=f"Cel {liczba(cel, 0)}%", zorder=1)
        ax.set_xticks(mnozniki, etykiety)
        ax.get_xticklabels()[aktualny].set_weight("bold")
        ax.get_xticklabels()[aktualny].set_color(granat)
        ax.set_ylim(bottom=0)
        ax.yaxis.set_major_formatter(_format("%"))
        ax.yaxis.set_major_locator(MaxNLocator(nbins=5))
        ax.tick_params(labelsize=10)
        ax.legend(loc="lower center", bbox_to_anchor=(.5, 1.01), ncol=3, fontsize=10)

        siatka = wszystkie[wszystkie["Dni"].isin(dni)]
        ax = strona.heatmapa(siatka, "Dni", "Mnożnik", pole, jednostka="%", miejsca=1,
                             pozycja=(.53, .387, .415, .275), kolejnosc_wierszy=dni,
                             kolejnosc_kolumn=mnozniki, vmax=max(1, wszystkie[pole].max()))
        ax.set_xticks(range(len(mnozniki)), etykiety)
        ax.set_yticks(range(len(dni)), ["1 dzień" if d == 1 else f"{d} dni" for d in dni])
        ax.tick_params(labelsize=10)
        ax.add_patch(Rectangle((aktualny-.5, -.5), 1, len(dni), fill=False, lw=2.3, ec=koral, clip_on=False))
        ax.get_xticklabels()[aktualny].set_weight("bold")
        ax.get_xticklabels()[aktualny].set_color(koral)

        # Porównanie kwot dla całej próby przy każdym mnożniku.
        etykiety_kwot = ["Suma premii [zł]", "Potencjalna strata [zł]", "Pokrycie"]
        tabela = pd.DataFrame({"Wszystkie oferty": etykiety_kwot})
        for m, opis in zip(mnozniki, etykiety):
            w = razem.loc[m]
            tabela[opis] = [_calkowita(w["Suma premii [PLN]"]), _calkowita(w["Potencjalna strata [PLN]"]),
                             liczba(w["Pokrycie [%]"])+"%" if pd.notna(w["Pokrycie [%]"]) else "—"]
        strona.tabela(tabela, pozycja=(.055, .11, .89, .18), wys_nag=.041, wys_wiersza=.044,
                      xs=[.066, *np.linspace(.268, .89, 7)], wyrownanie=["left"]+["center"]*7,
                      pogrub=(0, aktualny+1), rozmiar=11, pas_od=0)


# Tutaj edytuj tekst wniosków HPR.
def dodaj_wnioski(raport, wynik_ofert, df_backtest_30_dni, opis_zrodla):
    # Liczby wstawiane do tekstu aktualizują się po każdym uruchomieniu analizy.
    oczekiwany = wynik_ofert["Cel [%]"]
    rzeczywisty = wynik_ofert["Odsetek [%]"]
    roznica = wynik_ofert["Odchylenie [p.p.]"]

    # Dopisz własne akapity w wybranym miejscu. Kolejność wywołań określa układ strony.
    opis = raport.dodaj_opis(
        temat="Podsumowanie",
        tytul="Wnioski i rekomendacje",
        podtytul="Jak często premia pokrywała wzrost kosztu zakupu w okresie ważności oferty?",
        uwaga=f"{opis_zrodla}  /  Wszystkie wyceny. Różnicę w punktach procentowych obliczono przed zaokrągleniem odsetków.",
    )
    opis.wskazniki([
        ("Odsetek przekroczeń", liczba(rzeczywisty, 2) + "%"),
        ("Oczekiwany odsetek", liczba(oczekiwany, 2) + "%"),
        ("Różnica względem założeń", ("+" if roznica > 0 else "") + liczba(roznica, 2) + " p.p."),
    ])

    opis.naglowek("Co oznacza wynik dla całej próby?")
    opis.akapit(
        f"W dniu wygaśnięcia cena z premią pokryła koszt zakupu według krzywej FC w "
        f"{liczba(100 - rzeczywisty, 2)}% ofert. W całej próbie odnotowano "
        f"{liczba(wynik_ofert['Przekroczenia'], 0)} przekroczeń na {liczba(wynik_ofert['Oferty'], 0)} ofert. "
        f"Dla wszystkich okresów ważności przyjęto wspólny poziom odniesienia {liczba(oczekiwany, 0)}%."
    )

    opis.naglowek("Co pokazują okresy 30-dniowe?")
    if not df_backtest_30_dni["Odchylenie [p.p.]"].notna().any():
        opis.akapit("W wybranym zakresie brakuje pełnych 30-dniowych okien z ofertami.")
        return
    koniec = df_backtest_30_dni["Odchylenie [p.p.]"].idxmax()
    okno = df_backtest_30_dni.loc[koniec]
    opis.akapit(
        f"W oknach 30-dniowych cel uwzględnia percentyle wygasających ofert. Od {okno['Początek okna']:%d.%m.%Y} do {koniec:%d.%m.%Y} wygasło "
        f"{liczba(okno['Liczba ofert'], 0)} ofert. Odsetek przekroczeń wyniósł "
        f"{liczba(okno['Odsetek przekroczeń [%]'], 2)}% przy oczekiwanych "
        f"{liczba(okno['Oczekiwany odsetek [%]'], 2)}%. W tym oknie różnica między wynikiem "
        f"a założeniem była najwyższa w całym badanym okresie i wyniosła "
        f"{liczba(okno['Odchylenie [p.p.]'], 2)} p.p."
    )
    opis.punkt("Sąsiednie okna mają 29 wspólnych dni. Ten sam skok cen może wpływać na wiele kolejnych wyników.")
    opis.wyroznienie(
        "Przed zmianą premii warto sprawdzić, czy odchylenie powtarza się dla tych samych terminów "
        "ważności ofert w innych okresach o podobnej zmienności i kierunku zmian cen FC."
    )


# Sekcja 14. Kolejność stron HPR
@rc_context(styl)
def generuj_pdf(
    plik_wykresy, *,
    df_podsumowanie, df_struktura, df_kwartalne, df_premia_kwartalna, df_przekroczenia_kwartalne,
    df_premia_miesieczna, df_przekroczenia_miesieczne,
    wynik_ofert, df_backtest_30_dni, df_okna_percentyle, df_miesieczne,
    df_premia_dni, df_percentyle, df_porownanie_dni, df_przekroczenia_zmiennosc_trend,
    df_przekroczenia_zmiennosc_dni, df_bez_historii, poziomy_zmiennosci,
    df_przekroczenia_dzienne, df_przekroczenia_wolumen, strata_razem,
    podsumowanie_dni, df_pokrycie, df_autokorelacja, df_rekalibracja,
    df_progi_ryzyka, df_ryzyko_po_dniach, min_ofert_dziennie,
    df_wazenie=None, df_top_klientow=None, rok=2025, zrodlo="SYMULACJA", akceptacja=None,
):
    """Zapisuje raport HPR na podstawie wyników przekazanych przez skrypt analizy."""
    opis_zrodla = f"{zrodlo} {rok}"
    raport = Raport("Premia za zmienność | Analiza ofert", naglowek=f"RYNEK ENERGII    /    {opis_zrodla}")
    cel = wynik_ofert["Cel [%]"]
    struktura_ofert(raport, df_podsumowanie, df_struktura)
    tabele_percentyli(raport, df_porownanie_dni.join(df_premia_dni["Odsetek przekroczeń [%]"]))
    waznosc_oferty(raport, df_premia_dni, df_percentyle, cel)
    wyniki_okresowe(
        raport,
        (df_kwartalne, df_premia_kwartalna, df_przekroczenia_kwartalne),
        (df_miesieczne, df_premia_miesieczna, df_przekroczenia_miesieczne),
    )
    backtesting_percentyli(raport, df_okna_percentyle)
    warunki_rynkowe(
        raport, df_przekroczenia_zmiennosc_trend, df_przekroczenia_zmiennosc_dni,
        df_bez_historii, poziomy_zmiennosci, df_premia_dni.index,
    )
    pytania_o_ryzyko(raport, podsumowanie_dni, df_przekroczenia_wolumen, strata_razem)
    koncentracja_strat(raport, df_przekroczenia_dzienne, df_przekroczenia_wolumen, strata_razem)
    ryzyko_wolumenu(raport, df_przekroczenia_wolumen)
    if df_wazenie is not None and df_top_klientow is not None:
        struktura_klientow(raport, df_wazenie, df_top_klientow)
    if akceptacja is not None:
        akceptacja_ofert(raport, akceptacja)
    pokrycie_ryzyka(raport, df_pokrycie)
    ryzyko_po_dniach(raport, df_ryzyko_po_dniach, df_progi_ryzyka, min_ofert_dziennie, df_autokorelacja)
    rekalibracja_premii(raport, df_rekalibracja, cel)
    dodaj_wnioski(raport, wynik_ofert, df_backtest_30_dni, opis_zrodla)
    raport.zapisz(plik_wykresy)
