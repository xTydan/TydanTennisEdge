# TENNISEDGE

Prywatny model meczów tenisa, głównie z niższych turniejów ITF (M15, M25, W15, W35 i wyżej): szansa każdego zawodnika, sety i gemy, porównane z kursami bukmacherów. Działa na tej samej zasadzie co CS2EDGE i NBAEDGE.

Strona: https://xtydan.github.io/TydanTennisEdge/

## Jak liczy

1. **Cała sieć meczów naraz.** Rating każdego zawodnika jest dopasowany wspólnie z ratingami wszystkich jego rywali, od 2017 r. i ponad 37 tys. osób. Liczy się nie tylko kto wygrał, ale też gemy i punkty przy serwisie, a tam, gdzie były, także dawne kursy.
2. **Kilka pamięci.** Osobne ratingi z krótką i długą pamięcią (od 4 miesięcy do 3 lat), osobno mączka i twarda. Zawodnik z małą liczbą meczów jest ściągany do wartości typowej dla takich debiutów: poziom turnieju, kwalifikacje, dzika karta, kraj.
3. **Forma i zmęczenie.** Wyniki powyżej i poniżej oczekiwań, przerwy, liczba gemów z ostatnich dni, krecze, doświadczenie na tym poziomie i na tej nawierzchni.
4. **Zwycięzca.** Uczenie maszynowe (LightGBM) łączy to wszystko. Patrzy na mecz z obu stron, więc kolejność zawodników nic nie zmienia.
5. **Sety i gemy.** Mecz rozgrywany punkt po punkcie tak, żeby zgadzał się z szansą na zwycięstwo i z tym, jak mocno liczy się tu serwis. Daje szanse na 2:0, 2:1, każdą liczbę gemów i każdy handicap. To kalkulator, nie typy: w liczbie gemów rynek był dokładniejszy od modelu.
6. **Uczciwa szansa.** Model połączony z kursami. Pinnacle liczy się najmocniej, bo ma najniższą marżę. Im bliżej meczu, tym więcej wagi dostają kursy.
7. **Typ i stawka.** Typ powstaje, gdy średni zysk przy najlepszym kursie polskiego bukmachera wynosi co najmniej 5%, kurs mieści się między 1.25 a 5.00, a obaj zawodnicy mają w archiwum co najmniej 8 meczów. Stawka to jedna czwarta Kelly'ego: od 0,5 do 3 jednostek na typ i ok. 15 na dzień. Jednostka to 1% budżetu. Strona liczy z podatkiem 12% albo bez niego.

## Czy działa

Każdy rok prognozuje model, który widział tylko wcześniejsze lata. Log loss: mniej znaczy lepiej.

| Mecze ITF, 2025–2026 | Mecze | Trafność | Log loss |
|---|---|---|---|
| Model | 155 321 | 76,0% | 0,4827 |
| Elo (prosty ranking) | 155 321 | 73,9% | 0,5202 |

| Mecze z kursem z archiwum, 2025–2026 | Trafność | Log loss |
|---|---|---|
| Model | 70,6% | 0,5628 |
| Pinnacle (55 351 meczów) | 70,7% | 0,5638 |
| Model + rynek | 70,8% | 0,5602 |
| Model | 73,5% | 0,5219 |
| Marathonbet (89 846 meczów) | 73,2% | 0,5283 |
| Model + rynek | 73,7% | 0,5191 |

Gdy model daje faworytowi 70–80%, wygrywa on w 75,0% meczów, a przy 90–100% w 95,6%.

Te same zasady typów na dawnych kursach (2022–2026, lepszy z Pinnacle i Marathonbet) dały zwrot +20,8% po podatku na 4 717 typach i +14,9% bez podatku na 34 934 typach. **To górna granica, nie obietnica.** Archiwalne kursy pochodzą z różnych chwil między otwarciem a startem meczu i nie wiadomo, czy dało się je zagrać. Na 1 011 meczach z grudnia 2026 r. z pełną historią kursów model był wyraźnie lepszy od kursów otwarcia Pinnacle (log loss 0,476 wobec 0,491), ale trochę gorszy od kursów tuż przed startem (0,471). Przewaga jest więc wcześnie, a w ostatniej chwili znika. Limity na meczach ITF są niskie.

Prawdziwy sprawdzian to zakładka **Historia**: każda prognoza jest zapisana przed meczem, a typ liczy się po kursie z chwili, gdy pierwszy raz się pojawił. Obok wyniku widać, czy kurs był lepszy od ostatniego przed startem.

## Skąd dane

| Co | Źródło |
|---|---|
| Wyniki, drabinki, statystyki serwisu, dawne kursy od 2017 r. | projekt [scottypbets2-del/tennis](https://github.com/scottypbets2-del/tennis), który czyta drabinki ITF co ok. 30 minut |
| Bieżące kursy, u których można grać | Superbet, Betfan, Fuksiarz, LV BET, Etoto (gdy ma mecze ITF) |
| Bieżące kursy do porównania | Pinnacle, Unibet |

Żadne źródło nie wymaga klucza ani logowania. Bukmacherzy, którzy nie wpuszczają automatów (STS, Fortuna, Betclic, forBET), są pominięci. Ich kurs można sprawdzić ręcznie: przy każdym typie jest najniższy kurs, przy którym jeszcze warto grać. Pobrane pliki leżą tylko w pamięci podręcznej GitHub Actions, w repozytorium są prognozy i wyniki.

Gdyby projekt z drabinkami przestał działać, strona pokaże to na zakładce Model i nie będzie nowych meczów. Do wymiany jest wtedy jeden plik, `tennisedge/archive.py`.

## Co robi się samo

- `pages.yml`: nowe wyniki, kursy, prognozy i publikacja strony, co ok. 30 minut przez całą dobę. Dwa razy dziennie zapisuje historię w `data/`.
- `timer.yml`: budzik poprzedniego. GitHub uruchamia zadania z harmonogramu tylko kilka razy na dobę, więc każde odświeżenie samo zamawia następne.
- `train.yml`: raz w miesiącu uczy model od nowa. Jeśli nowy wypada gorzej, zostaje stary.
- `tests.yml`: testy po każdej zmianie kodu.

Żeby zatrzymać odświeżanie, wystarczy wyłączyć `Refresh` i `Timer` w zakładce Actions.

## Uruchomienie u siebie

```bash
pip install -r requirements.txt
python -m tennisedge.build --out site      # pierwsze uruchomienie pobiera ok. 300 MB
python -m http.server -d site 8000
python -m tennisedge.odds                  # co teraz podają bukmacherzy
python -m tennisedge.learn                 # uczenie od nowa, ok. 6 minut
python -m pytest
```

## Pliki

- `tennisedge/`: model i zbieranie danych. Kolejność czytania: `archive`, `ratings`, `form`, `forecast`, `score`, `odds`, `fixtures`, `market`, `journal`, `players`, `build`. Uczenie: `learn`.
- `models/`: nauczony model i raport z testów.
- `data/journal.json`, `data/matches/`: zapis prognoz i typów z wynikami.
- `web/`: strona. Zasady zakładów są w `rules.js` i test pilnuje, żeby były takie same jak w `market.py`.
