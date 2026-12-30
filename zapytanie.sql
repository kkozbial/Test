
-- SQL 1. Wyceny ofert z kosztem FC na koniec okresu ważności.
;WITH cte AS (
    SELECT
        [Nr_Oferty], [Data_wyceny], [Rodzaj_oferty], [Podrodzaj],
        [Liczba_dni_wanoci_oferty], [TerminWaznosciOferty],
        SUM([Wolumen_razem_MWh]) AS [Wolumen_razem_MWh],
        SUM([K_Zakup_TGE_PLNzaMWh] * [Wolumen_razem_MWh]) AS [Koszt_poczatkowy_PLN],
        SUM([K_Zmiennosc_PLNzaMWh] * [Wolumen_razem_MWh]) AS [Premia_PLN],
        SUM([202601_MWh]) AS [202601_MWh],
        SUM([202602_MWh]) AS [202602_MWh],
        SUM([202603_MWh]) AS [202603_MWh],
        SUM([202604_MWh]) AS [202604_MWh],
        SUM([202605_MWh]) AS [202605_MWh],
        SUM([202606_MWh]) AS [202606_MWh],
        SUM([202607_MWh]) AS [202607_MWh],
        SUM([202608_MWh]) AS [202608_MWh],
        SUM([202609_MWh]) AS [202609_MWh],
        SUM([202610_MWh]) AS [202610_MWh],
        SUM([202611_MWh]) AS [202611_MWh],
        SUM([202612_MWh]) AS [202612_MWh],
        SUM([202701_MWh]) AS [202701_MWh],
        SUM([202702_MWh]) AS [202702_MWh],
        SUM([202703_MWh]) AS [202703_MWh],
        SUM([202704_MWh]) AS [202704_MWh],
        SUM([202705_MWh]) AS [202705_MWh],
        SUM([202706_MWh]) AS [202706_MWh],
        SUM([202707_MWh]) AS [202707_MWh],
        SUM([202708_MWh]) AS [202708_MWh],
        SUM([202709_MWh]) AS [202709_MWh],
        SUM([202710_MWh]) AS [202710_MWh],
        SUM([202711_MWh]) AS [202711_MWh],
        SUM([202712_MWh]) AS [202712_MWh],
        SUM([202801_MWh]) AS [202801_MWh],
        SUM([202802_MWh]) AS [202802_MWh],
        SUM([202803_MWh]) AS [202803_MWh],
        SUM([202804_MWh]) AS [202804_MWh],
        SUM([202805_MWh]) AS [202805_MWh],
        SUM([202806_MWh]) AS [202806_MWh],
        SUM([202807_MWh]) AS [202807_MWh],
        SUM([202808_MWh]) AS [202808_MWh],
        SUM([202809_MWh]) AS [202809_MWh],
        SUM([202810_MWh]) AS [202810_MWh],
        SUM([202811_MWh]) AS [202811_MWh],
        SUM([202812_MWh]) AS [202812_MWh],
        SUM([202901_MWh]) AS [202901_MWh],
        SUM([202902_MWh]) AS [202902_MWh],
        SUM([202903_MWh]) AS [202903_MWh],
        SUM([202904_MWh]) AS [202904_MWh],
        SUM([202905_MWh]) AS [202905_MWh],
        SUM([202906_MWh]) AS [202906_MWh],
        SUM([202907_MWh]) AS [202907_MWh],
        SUM([202908_MWh]) AS [202908_MWh],
        SUM([202909_MWh]) AS [202909_MWh],
        SUM([202910_MWh]) AS [202910_MWh],
        SUM([202911_MWh]) AS [202911_MWh],
        SUM([202912_MWh]) AS [202912_MWh],
        SUM([203001_MWh]) AS [203001_MWh]
    FROM [UZUPELNIJ_BAZE_WYCEN].[hza].[wyceny_SWI_2026]
    WHERE [Data_wyceny] >= '20260101'
      AND [Data_wyceny] < '20270101'
      AND ([Rodzaj_oferty] LIKE 'prze%' OR [Rodzaj_oferty] LIKE 'sta%')
      AND [Liczba_dni_wanoci_oferty] <> 0
      AND ([Taryfa] NOT LIKE '%bs%' OR [Taryfa] NOT LIKE '%bz%')
      AND [Wolumen_razem_MWh] IS NOT NULL
      AND [K_Zakup_TGE_PLNzaMWh] IS NOT NULL
      AND [K_Zmiennosc_PLNzaMWh] IS NOT NULL
    GROUP BY
        [Nr_Oferty], [Data_wyceny], [Rodzaj_oferty], [Podrodzaj],
        [Liczba_dni_wanoci_oferty], [TerminWaznosciOferty]
), krzywe AS (
    SELECT DISTINCT CAST([Data] AS date) AS [Data],
        [M01_26], [M02_26], [M03_26], [M04_26], [M05_26], [M06_26],
        [M07_26], [M08_26], [M09_26], [M10_26], [M11_26], [M12_26],
        [M01_27], [M02_27], [M03_27], [M04_27], [M05_27], [M06_27],
        [M07_27], [M08_27], [M09_27], [M10_27], [M11_27], [M12_27],
        [M01_28], [M02_28], [M03_28], [M04_28], [M05_28], [M06_28],
        [M07_28], [M08_28], [M09_28], [M10_28], [M11_28], [M12_28],
        [M01_29], [M02_29], [M03_29], [M04_29], [M05_29], [M06_29],
        [M07_29], [M08_29], [M09_29], [M10_29], [M11_29], [M12_29],
        [M01_30]
    FROM [UZUPELNIJ_BAZE_FC].[fc].[curve_M]
), ceny AS (
    SELECT krzywe.*, COUNT(*) OVER (PARTITION BY [Data]) AS [Warianty_FC]
    FROM krzywe
), koszty AS (
    -- Zero tylko dla miesięcy bez wolumenu. Brak wymaganej ceny daje NULL.
    SELECT a.*,
        CASE WHEN COALESCE(a.[202601_MWh], 0) = 0 THEN 0 ELSE a.[202601_MWh] * f.[M01_26] END +
        CASE WHEN COALESCE(a.[202602_MWh], 0) = 0 THEN 0 ELSE a.[202602_MWh] * f.[M02_26] END +
        CASE WHEN COALESCE(a.[202603_MWh], 0) = 0 THEN 0 ELSE a.[202603_MWh] * f.[M03_26] END +
        CASE WHEN COALESCE(a.[202604_MWh], 0) = 0 THEN 0 ELSE a.[202604_MWh] * f.[M04_26] END +
        CASE WHEN COALESCE(a.[202605_MWh], 0) = 0 THEN 0 ELSE a.[202605_MWh] * f.[M05_26] END +
        CASE WHEN COALESCE(a.[202606_MWh], 0) = 0 THEN 0 ELSE a.[202606_MWh] * f.[M06_26] END +
        CASE WHEN COALESCE(a.[202607_MWh], 0) = 0 THEN 0 ELSE a.[202607_MWh] * f.[M07_26] END +
        CASE WHEN COALESCE(a.[202608_MWh], 0) = 0 THEN 0 ELSE a.[202608_MWh] * f.[M08_26] END +
        CASE WHEN COALESCE(a.[202609_MWh], 0) = 0 THEN 0 ELSE a.[202609_MWh] * f.[M09_26] END +
        CASE WHEN COALESCE(a.[202610_MWh], 0) = 0 THEN 0 ELSE a.[202610_MWh] * f.[M10_26] END +
        CASE WHEN COALESCE(a.[202611_MWh], 0) = 0 THEN 0 ELSE a.[202611_MWh] * f.[M11_26] END +
        CASE WHEN COALESCE(a.[202612_MWh], 0) = 0 THEN 0 ELSE a.[202612_MWh] * f.[M12_26] END +
        CASE WHEN COALESCE(a.[202701_MWh], 0) = 0 THEN 0 ELSE a.[202701_MWh] * f.[M01_27] END +
        CASE WHEN COALESCE(a.[202702_MWh], 0) = 0 THEN 0 ELSE a.[202702_MWh] * f.[M02_27] END +
        CASE WHEN COALESCE(a.[202703_MWh], 0) = 0 THEN 0 ELSE a.[202703_MWh] * f.[M03_27] END +
        CASE WHEN COALESCE(a.[202704_MWh], 0) = 0 THEN 0 ELSE a.[202704_MWh] * f.[M04_27] END +
        CASE WHEN COALESCE(a.[202705_MWh], 0) = 0 THEN 0 ELSE a.[202705_MWh] * f.[M05_27] END +
        CASE WHEN COALESCE(a.[202706_MWh], 0) = 0 THEN 0 ELSE a.[202706_MWh] * f.[M06_27] END +
        CASE WHEN COALESCE(a.[202707_MWh], 0) = 0 THEN 0 ELSE a.[202707_MWh] * f.[M07_27] END +
        CASE WHEN COALESCE(a.[202708_MWh], 0) = 0 THEN 0 ELSE a.[202708_MWh] * f.[M08_27] END +
        CASE WHEN COALESCE(a.[202709_MWh], 0) = 0 THEN 0 ELSE a.[202709_MWh] * f.[M09_27] END +
        CASE WHEN COALESCE(a.[202710_MWh], 0) = 0 THEN 0 ELSE a.[202710_MWh] * f.[M10_27] END +
        CASE WHEN COALESCE(a.[202711_MWh], 0) = 0 THEN 0 ELSE a.[202711_MWh] * f.[M11_27] END +
        CASE WHEN COALESCE(a.[202712_MWh], 0) = 0 THEN 0 ELSE a.[202712_MWh] * f.[M12_27] END +
        CASE WHEN COALESCE(a.[202801_MWh], 0) = 0 THEN 0 ELSE a.[202801_MWh] * f.[M01_28] END +
        CASE WHEN COALESCE(a.[202802_MWh], 0) = 0 THEN 0 ELSE a.[202802_MWh] * f.[M02_28] END +
        CASE WHEN COALESCE(a.[202803_MWh], 0) = 0 THEN 0 ELSE a.[202803_MWh] * f.[M03_28] END +
        CASE WHEN COALESCE(a.[202804_MWh], 0) = 0 THEN 0 ELSE a.[202804_MWh] * f.[M04_28] END +
        CASE WHEN COALESCE(a.[202805_MWh], 0) = 0 THEN 0 ELSE a.[202805_MWh] * f.[M05_28] END +
        CASE WHEN COALESCE(a.[202806_MWh], 0) = 0 THEN 0 ELSE a.[202806_MWh] * f.[M06_28] END +
        CASE WHEN COALESCE(a.[202807_MWh], 0) = 0 THEN 0 ELSE a.[202807_MWh] * f.[M07_28] END +
        CASE WHEN COALESCE(a.[202808_MWh], 0) = 0 THEN 0 ELSE a.[202808_MWh] * f.[M08_28] END +
        CASE WHEN COALESCE(a.[202809_MWh], 0) = 0 THEN 0 ELSE a.[202809_MWh] * f.[M09_28] END +
        CASE WHEN COALESCE(a.[202810_MWh], 0) = 0 THEN 0 ELSE a.[202810_MWh] * f.[M10_28] END +
        CASE WHEN COALESCE(a.[202811_MWh], 0) = 0 THEN 0 ELSE a.[202811_MWh] * f.[M11_28] END +
        CASE WHEN COALESCE(a.[202812_MWh], 0) = 0 THEN 0 ELSE a.[202812_MWh] * f.[M12_28] END +
        CASE WHEN COALESCE(a.[202901_MWh], 0) = 0 THEN 0 ELSE a.[202901_MWh] * f.[M01_29] END +
        CASE WHEN COALESCE(a.[202902_MWh], 0) = 0 THEN 0 ELSE a.[202902_MWh] * f.[M02_29] END +
        CASE WHEN COALESCE(a.[202903_MWh], 0) = 0 THEN 0 ELSE a.[202903_MWh] * f.[M03_29] END +
        CASE WHEN COALESCE(a.[202904_MWh], 0) = 0 THEN 0 ELSE a.[202904_MWh] * f.[M04_29] END +
        CASE WHEN COALESCE(a.[202905_MWh], 0) = 0 THEN 0 ELSE a.[202905_MWh] * f.[M05_29] END +
        CASE WHEN COALESCE(a.[202906_MWh], 0) = 0 THEN 0 ELSE a.[202906_MWh] * f.[M06_29] END +
        CASE WHEN COALESCE(a.[202907_MWh], 0) = 0 THEN 0 ELSE a.[202907_MWh] * f.[M07_29] END +
        CASE WHEN COALESCE(a.[202908_MWh], 0) = 0 THEN 0 ELSE a.[202908_MWh] * f.[M08_29] END +
        CASE WHEN COALESCE(a.[202909_MWh], 0) = 0 THEN 0 ELSE a.[202909_MWh] * f.[M09_29] END +
        CASE WHEN COALESCE(a.[202910_MWh], 0) = 0 THEN 0 ELSE a.[202910_MWh] * f.[M10_29] END +
        CASE WHEN COALESCE(a.[202911_MWh], 0) = 0 THEN 0 ELSE a.[202911_MWh] * f.[M11_29] END +
        CASE WHEN COALESCE(a.[202912_MWh], 0) = 0 THEN 0 ELSE a.[202912_MWh] * f.[M12_29] END +
        CASE WHEN COALESCE(a.[203001_MWh], 0) = 0 THEN 0 ELSE a.[203001_MWh] * f.[M01_30] END AS [Koszt_FC_PLN]
    FROM cte AS a
    LEFT JOIN ceny AS f
        ON f.[Data] = CAST(a.[TerminWaznosciOferty] AS date)
       AND f.[Warianty_FC] = 1
)
SELECT koszty.*,
    ROUND([Koszt_FC_PLN] / NULLIF([Wolumen_razem_MWh], 0), 2) AS [k_zakupu_termin_waznosci_MWh],
    ROUND([Koszt_poczatkowy_PLN] / NULLIF([Wolumen_razem_MWh], 0), 2) AS [K_Zakup_TGE_PLNzaMWh],
    ROUND([Premia_PLN] / NULLIF([Wolumen_razem_MWh], 0), 2) AS [K_Zmiennosc_PLNzaMWh],
    ROUND([Koszt_poczatkowy_PLN] / NULLIF([Wolumen_razem_MWh], 0), 2)
        + ROUND([Premia_PLN] / NULLIF([Wolumen_razem_MWh], 0), 2) AS [K_Zakup_TGE_PLNzaMWh_+_premia]
FROM koszty;




-- SQL 2. Pozycje NIP/PPG z kwotami przed zaokrągleniem.
;WITH pozycje AS (
    SELECT
        [Nr_Oferty], [Data_wyceny], [Rodzaj_oferty], [Podrodzaj],
        [Liczba_dni_wanoci_oferty], [TerminWaznosciOferty],
        [NIP], [Nr_PPG], [Taryfa], [Wolumen_razem_MWh],
        [K_Zakup_TGE_PLNzaMWh], [K_Zmiennosc_PLNzaMWh],
        [202601_MWh], [202602_MWh], [202603_MWh], [202604_MWh], [202605_MWh], [202606_MWh],
        [202607_MWh], [202608_MWh], [202609_MWh], [202610_MWh], [202611_MWh], [202612_MWh],
        [202701_MWh], [202702_MWh], [202703_MWh], [202704_MWh], [202705_MWh], [202706_MWh],
        [202707_MWh], [202708_MWh], [202709_MWh], [202710_MWh], [202711_MWh], [202712_MWh],
        [202801_MWh], [202802_MWh], [202803_MWh], [202804_MWh], [202805_MWh], [202806_MWh],
        [202807_MWh], [202808_MWh], [202809_MWh], [202810_MWh], [202811_MWh], [202812_MWh],
        [202901_MWh], [202902_MWh], [202903_MWh], [202904_MWh], [202905_MWh], [202906_MWh],
        [202907_MWh], [202908_MWh], [202909_MWh], [202910_MWh], [202911_MWh], [202912_MWh],
        [203001_MWh]
    FROM [UZUPELNIJ_BAZE_WYCEN].[hza].[wyceny_SWI_2026]
    WHERE [Data_wyceny] >= '20260101'
      AND [Data_wyceny] < '20270101'
      AND ([Rodzaj_oferty] LIKE 'prze%' OR [Rodzaj_oferty] LIKE 'sta%')
      AND [Liczba_dni_wanoci_oferty] <> 0
      AND ([Taryfa] NOT LIKE '%bs%' OR [Taryfa] NOT LIKE '%bz%')
      AND [Wolumen_razem_MWh] IS NOT NULL
      AND [K_Zakup_TGE_PLNzaMWh] IS NOT NULL
      AND [K_Zmiennosc_PLNzaMWh] IS NOT NULL
), krzywe AS (
    SELECT DISTINCT CAST([Data] AS date) AS [Data],
        [M01_26], [M02_26], [M03_26], [M04_26], [M05_26], [M06_26],
        [M07_26], [M08_26], [M09_26], [M10_26], [M11_26], [M12_26],
        [M01_27], [M02_27], [M03_27], [M04_27], [M05_27], [M06_27],
        [M07_27], [M08_27], [M09_27], [M10_27], [M11_27], [M12_27],
        [M01_28], [M02_28], [M03_28], [M04_28], [M05_28], [M06_28],
        [M07_28], [M08_28], [M09_28], [M10_28], [M11_28], [M12_28],
        [M01_29], [M02_29], [M03_29], [M04_29], [M05_29], [M06_29],
        [M07_29], [M08_29], [M09_29], [M10_29], [M11_29], [M12_29],
        [M01_30]
    FROM [UZUPELNIJ_BAZE_FC].[fc].[curve_M]
), ceny AS (
    SELECT krzywe.*, COUNT(*) OVER (PARTITION BY [Data]) AS [Warianty_FC]
    FROM krzywe
)
SELECT p.*,
    p.[K_Zakup_TGE_PLNzaMWh] * p.[Wolumen_razem_MWh] AS [Koszt_poczatkowy_PLN],
    p.[K_Zmiennosc_PLNzaMWh] * p.[Wolumen_razem_MWh] AS [Premia_PLN],
    CASE WHEN COALESCE(p.[202601_MWh], 0) = 0 THEN 0 ELSE p.[202601_MWh] * f.[M01_26] END +
    CASE WHEN COALESCE(p.[202602_MWh], 0) = 0 THEN 0 ELSE p.[202602_MWh] * f.[M02_26] END +
    CASE WHEN COALESCE(p.[202603_MWh], 0) = 0 THEN 0 ELSE p.[202603_MWh] * f.[M03_26] END +
    CASE WHEN COALESCE(p.[202604_MWh], 0) = 0 THEN 0 ELSE p.[202604_MWh] * f.[M04_26] END +
    CASE WHEN COALESCE(p.[202605_MWh], 0) = 0 THEN 0 ELSE p.[202605_MWh] * f.[M05_26] END +
    CASE WHEN COALESCE(p.[202606_MWh], 0) = 0 THEN 0 ELSE p.[202606_MWh] * f.[M06_26] END +
    CASE WHEN COALESCE(p.[202607_MWh], 0) = 0 THEN 0 ELSE p.[202607_MWh] * f.[M07_26] END +
    CASE WHEN COALESCE(p.[202608_MWh], 0) = 0 THEN 0 ELSE p.[202608_MWh] * f.[M08_26] END +
    CASE WHEN COALESCE(p.[202609_MWh], 0) = 0 THEN 0 ELSE p.[202609_MWh] * f.[M09_26] END +
    CASE WHEN COALESCE(p.[202610_MWh], 0) = 0 THEN 0 ELSE p.[202610_MWh] * f.[M10_26] END +
    CASE WHEN COALESCE(p.[202611_MWh], 0) = 0 THEN 0 ELSE p.[202611_MWh] * f.[M11_26] END +
    CASE WHEN COALESCE(p.[202612_MWh], 0) = 0 THEN 0 ELSE p.[202612_MWh] * f.[M12_26] END +
    CASE WHEN COALESCE(p.[202701_MWh], 0) = 0 THEN 0 ELSE p.[202701_MWh] * f.[M01_27] END +
    CASE WHEN COALESCE(p.[202702_MWh], 0) = 0 THEN 0 ELSE p.[202702_MWh] * f.[M02_27] END +
    CASE WHEN COALESCE(p.[202703_MWh], 0) = 0 THEN 0 ELSE p.[202703_MWh] * f.[M03_27] END +
    CASE WHEN COALESCE(p.[202704_MWh], 0) = 0 THEN 0 ELSE p.[202704_MWh] * f.[M04_27] END +
    CASE WHEN COALESCE(p.[202705_MWh], 0) = 0 THEN 0 ELSE p.[202705_MWh] * f.[M05_27] END +
    CASE WHEN COALESCE(p.[202706_MWh], 0) = 0 THEN 0 ELSE p.[202706_MWh] * f.[M06_27] END +
    CASE WHEN COALESCE(p.[202707_MWh], 0) = 0 THEN 0 ELSE p.[202707_MWh] * f.[M07_27] END +
    CASE WHEN COALESCE(p.[202708_MWh], 0) = 0 THEN 0 ELSE p.[202708_MWh] * f.[M08_27] END +
    CASE WHEN COALESCE(p.[202709_MWh], 0) = 0 THEN 0 ELSE p.[202709_MWh] * f.[M09_27] END +
    CASE WHEN COALESCE(p.[202710_MWh], 0) = 0 THEN 0 ELSE p.[202710_MWh] * f.[M10_27] END +
    CASE WHEN COALESCE(p.[202711_MWh], 0) = 0 THEN 0 ELSE p.[202711_MWh] * f.[M11_27] END +
    CASE WHEN COALESCE(p.[202712_MWh], 0) = 0 THEN 0 ELSE p.[202712_MWh] * f.[M12_27] END +
    CASE WHEN COALESCE(p.[202801_MWh], 0) = 0 THEN 0 ELSE p.[202801_MWh] * f.[M01_28] END +
    CASE WHEN COALESCE(p.[202802_MWh], 0) = 0 THEN 0 ELSE p.[202802_MWh] * f.[M02_28] END +
    CASE WHEN COALESCE(p.[202803_MWh], 0) = 0 THEN 0 ELSE p.[202803_MWh] * f.[M03_28] END +
    CASE WHEN COALESCE(p.[202804_MWh], 0) = 0 THEN 0 ELSE p.[202804_MWh] * f.[M04_28] END +
    CASE WHEN COALESCE(p.[202805_MWh], 0) = 0 THEN 0 ELSE p.[202805_MWh] * f.[M05_28] END +
    CASE WHEN COALESCE(p.[202806_MWh], 0) = 0 THEN 0 ELSE p.[202806_MWh] * f.[M06_28] END +
    CASE WHEN COALESCE(p.[202807_MWh], 0) = 0 THEN 0 ELSE p.[202807_MWh] * f.[M07_28] END +
    CASE WHEN COALESCE(p.[202808_MWh], 0) = 0 THEN 0 ELSE p.[202808_MWh] * f.[M08_28] END +
    CASE WHEN COALESCE(p.[202809_MWh], 0) = 0 THEN 0 ELSE p.[202809_MWh] * f.[M09_28] END +
    CASE WHEN COALESCE(p.[202810_MWh], 0) = 0 THEN 0 ELSE p.[202810_MWh] * f.[M10_28] END +
    CASE WHEN COALESCE(p.[202811_MWh], 0) = 0 THEN 0 ELSE p.[202811_MWh] * f.[M11_28] END +
    CASE WHEN COALESCE(p.[202812_MWh], 0) = 0 THEN 0 ELSE p.[202812_MWh] * f.[M12_28] END +
    CASE WHEN COALESCE(p.[202901_MWh], 0) = 0 THEN 0 ELSE p.[202901_MWh] * f.[M01_29] END +
    CASE WHEN COALESCE(p.[202902_MWh], 0) = 0 THEN 0 ELSE p.[202902_MWh] * f.[M02_29] END +
    CASE WHEN COALESCE(p.[202903_MWh], 0) = 0 THEN 0 ELSE p.[202903_MWh] * f.[M03_29] END +
    CASE WHEN COALESCE(p.[202904_MWh], 0) = 0 THEN 0 ELSE p.[202904_MWh] * f.[M04_29] END +
    CASE WHEN COALESCE(p.[202905_MWh], 0) = 0 THEN 0 ELSE p.[202905_MWh] * f.[M05_29] END +
    CASE WHEN COALESCE(p.[202906_MWh], 0) = 0 THEN 0 ELSE p.[202906_MWh] * f.[M06_29] END +
    CASE WHEN COALESCE(p.[202907_MWh], 0) = 0 THEN 0 ELSE p.[202907_MWh] * f.[M07_29] END +
    CASE WHEN COALESCE(p.[202908_MWh], 0) = 0 THEN 0 ELSE p.[202908_MWh] * f.[M08_29] END +
    CASE WHEN COALESCE(p.[202909_MWh], 0) = 0 THEN 0 ELSE p.[202909_MWh] * f.[M09_29] END +
    CASE WHEN COALESCE(p.[202910_MWh], 0) = 0 THEN 0 ELSE p.[202910_MWh] * f.[M10_29] END +
    CASE WHEN COALESCE(p.[202911_MWh], 0) = 0 THEN 0 ELSE p.[202911_MWh] * f.[M11_29] END +
    CASE WHEN COALESCE(p.[202912_MWh], 0) = 0 THEN 0 ELSE p.[202912_MWh] * f.[M12_29] END +
    CASE WHEN COALESCE(p.[203001_MWh], 0) = 0 THEN 0 ELSE p.[203001_MWh] * f.[M01_30] END AS [Koszt_FC_PLN]
FROM pozycje AS p
LEFT JOIN ceny AS f
    ON f.[Data] = CAST(p.[TerminWaznosciOferty] AS date)
   AND f.[Warianty_FC] = 1;


-- SQL 3. Pierwsza akceptacja w okresie ważności oferty, także po końcu roku wyceny.
;WITH okna AS (
    SELECT DISTINCT [Nr_Oferty],
        CAST([Data_wyceny] AS date) AS [Od],
        CAST([TerminWaznosciOferty] AS date) AS [Do]
    FROM [UZUPELNIJ_BAZE_WYCEN].[hza].[wyceny_SWI_2026]
    WHERE [Data_wyceny] >= '20260101'
      AND [Data_wyceny] < '20270101'
      AND ([Rodzaj_oferty] LIKE 'prze%' OR [Rodzaj_oferty] LIKE 'sta%')
      AND [Liczba_dni_wanoci_oferty] <> 0
      AND ([Taryfa] NOT LIKE '%bs%' OR [Taryfa] NOT LIKE '%bz%')
      AND [Wolumen_razem_MWh] IS NOT NULL
      AND [K_Zakup_TGE_PLNzaMWh] IS NOT NULL
      AND [K_Zmiennosc_PLNzaMWh] IS NOT NULL
)
SELECT o.[Nr_Oferty], MIN(a.[UZUPELNIJ_KOLUMNE_DATY_AKCEPTACJI]) AS [Data_akceptacji]
FROM [UZUPELNIJ_BAZE_AKCEPTACJI].[UZUPELNIJ_SCHEMAT].[UZUPELNIJ_TABELE_ZAAKCEPTOWANYCH] AS a
JOIN okna AS o ON o.[Nr_Oferty] = a.[Nr_Oferty]
WHERE a.[UZUPELNIJ_KOLUMNE_DATY_AKCEPTACJI] >= o.[Od]
  AND CAST(a.[UZUPELNIJ_KOLUMNE_DATY_AKCEPTACJI] AS date) <= o.[Do]
GROUP BY o.[Nr_Oferty];


-- SQL 4. Pełna historia krzywych FC dla miesięcy profilu wyceny.
SELECT DISTINCT CAST([Data] AS date) AS [Data],
        [M01_26], [M02_26], [M03_26], [M04_26], [M05_26], [M06_26],
        [M07_26], [M08_26], [M09_26], [M10_26], [M11_26], [M12_26],
        [M01_27], [M02_27], [M03_27], [M04_27], [M05_27], [M06_27],
        [M07_27], [M08_27], [M09_27], [M10_27], [M11_27], [M12_27],
        [M01_28], [M02_28], [M03_28], [M04_28], [M05_28], [M06_28],
        [M07_28], [M08_28], [M09_28], [M10_28], [M11_28], [M12_28],
        [M01_29], [M02_29], [M03_29], [M04_29], [M05_29], [M06_29],
        [M07_29], [M08_29], [M09_29], [M10_29], [M11_29], [M12_29],
        [M01_30]
FROM [UZUPELNIJ_BAZE_FC].[fc].[curve_M];
