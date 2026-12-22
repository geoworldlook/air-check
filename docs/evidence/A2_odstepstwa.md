# A2: odstępstwa od protokołu

Protokół `A2_protokol_korekta.md` ma sumę kontrolną i nie jest zmieniany. Odstępstwa zapisujemy tutaj, z datą i powodem.

## 2026-12-22: korekta z pierwszego przebiegu dnia zostawała przy nowszej prognozie surowej

- **Co:** protokół (§5) mówi, że skorygowana prognoza na jutro jest zapisywana w dniu wydania razem z prognozą surową.
  Potok działa kilka razy dziennie. Gdy późniejszy przebieg tego samego dnia zapisał nowszą prognozę surową, korekta
  zostawała z pierwszego przebiegu, więc oba zapisy nie dotyczyły tej samej prognozy.
- **Od kiedy do kiedy:** dni wydania od 2026-11-17 do wdrożenia wersji 1.5.2.
- **Skala:** 823 stacjodni z zapisaną i przeliczoną korektą (dni wydania do 2026-12-21). W 455 prognoza surowa zmieniła
  się w ciągu dnia; w 171 z nich korekta różni się od właściwej o ponad 1 µg/m³, w 38 o ponad 5. Tam, gdzie prognoza się
  nie zmieniła (368), największa różnica to 0,5 µg/m³.
- **Najgorszy dzień:** wydanie 2026-12-15. Dostawca zwrócił rano same zera, więc korekty na 2026-12-16 powstały
  z prognozy równej zeru i zostały (np. Brescia 11,2 µg/m³ przy prognozie surowej 77,1).
- **Co zmieniliśmy (1.5.2):** nowsza prognoza surowa dostaje w tym samym dniu nową korektę. Metoda, okno, `lag = 2`
  i hipotezy bez zmian. Prognozy równe zeru są odrzucane przed zapisem.
- **Czego nie zmieniliśmy:** wartości zapisanych w `data/forecast/live_2026.csv`. Przeliczone są osobno:
  `A2_korekta_przeliczona.csv` (skrypt `notebooks/experiments/A2_przeliczenie_korekty.py`, tylko dane z dnia wydania).
- **Jak policzymy werdykt:** H-A3 i H-A4 rozstrzygamy na wartościach **zapisanych**, bo takie były publikowane. Obok
  podajemy ten sam wynik na wartościach przeliczonych. Jeśli się różnią, raportujemy oba.
- **Co wiedzieliśmy, zapisując to odstępstwo:** wynik przejściowy (dni docelowe 2026-11-18 – 2026-12-21, 26 stacji).
  Zapisana korekta wygrywa z regułą w 12 stacjach, a z prognozą surową w 17. Przeliczona odpowiednio w 15 i 19.
  Wybór wartości zapisanych jako głównych jest więc wyborem mniej korzystnym dla korekty.
