# EFFE — Poker Analysis & Study Software

EFFE è un software desktop di **studio e analisi per Texas Hold'em No-Limit**.
Funziona **completamente in locale e offline**: nessuna intelligenza artificiale, nessuna API
esterna, nessun cloud, nessun abbonamento. Ogni risultato è deterministico oppure una simulazione
Monte Carlo riproducibile tramite seed.

> EFFE è uno strumento di studio. Non si integra con le poker room e non agisce mai al posto tuo:
> la cattura schermo è sempre avviata da te. Usalo su simulatori, play-money, replay e immagini
> registrate: le poker room vietano gli assistenti in tempo reale durante le partite a soldi veri
> e possono chiudere l'account. Rispetta sempre i regolamenti della piattaforma.

## Download (Windows)

* **Release**: scarica `EFFE.exe` dalla pagina *Releases* del repository.
* **Build automatica**: ogni push su `main` esegue test e build su Windows (GitHub Actions →
  *Test & Build Windows* → artifact `EFFE-windows`).

`EFFE.exe` è un singolo file: non richiede installazione né Python. I dati utente vengono salvati in
`%APPDATA%\EFFE` (database SQLite, range, profili di calibrazione, template).

> Windows SmartScreen può avvisare perché l'eseguibile non è firmato digitalmente:
> *Ulteriori informazioni → Esegui comunque*.

## Funzionalità

| Modulo | Cosa fa |
|---|---|
| **Tavolo** (home) | **SCANSIONA** (F8 con EFFE attivo) cattura lo schermo e legge le carte da solo, senza calibrazione; **Incolla** (Ctrl+V) legge uno screenshot dagli appunti e, con *Auto* attivo, ogni Stamp / Win+Shift+S viene letto subito; si può anche trascinare un'immagine. Mostra la **mossa consigliata** (Rilancia, Punta, Chiama, Check, Fold con importo), equity animata, vinci/pareggi/perdi, outs e probabilità al turn/river, equity richiesta dalle pot odds e il motivo di ogni consiglio. Nuove carte in mano = nuova mano; board più lungo = strada successiva; *Nuovo tavolo* apre una nuova sessione. Tutto viene salvato nello storico. |
| **01 Hand Analyzer** | Selettore grafico delle 52 carte, 2 hole cards + 5 community, validazione e duplicati, migliore combinazione di 5 carte, categoria (High Card … Royal Flush), kicker, valore e motivazione, texture del board e nuts attuali. |
| **02 Probability Engine** | Equity, win/tie/lose contro 1–8 avversari (mano precisa, range pesato o random). Enumerazione **esatta** quando gestibile, altrimenti **Monte Carlo** con iterazioni, seed e margine d'errore al 95%. Outs, probabilità di miglioramento esatte, confronto con la regola del 2/4. |
| **03 Odds Calculator** | Pot odds, equity richiesta, EV, SPR, stack effettivo, implied e reverse implied odds, conversione chips ↔ BB. |
| **04 Range Lab** | Matrice 13×13 interattiva, range pesati, notazione standard (`22+, ATs+, KTs-K7s, AQo:50%`), copertura, confronto tra range, range per posizione (UTG, MP, CO, BTN, SB, BB), import/export JSON. |
| **05 Session Analytics** | SQLite locale: sessioni, mani, board, posizioni, stack, risultati. Statistiche (mani, profitto, mani vinte, BB/100, per posizione e per tipologia), grafico cumulativo, storico filtrabile. I dati reali, simulati e di studio sono distinti e non vengono mai inventati valori mancanti. |
| **06 Computer Vision** | Cattura schermo (MSS) o immagine da file, calibrazione degli slot trascinando rettangoli, riconoscimento con template matching OpenCV (nessuna AI), confidence e margine, correzione manuale, apprendimento di nuovi set di template dal tuo tavolo. |

Interfaccia in stile gioco mobile (pulsanti 3D, carte animate, anello equity, banner della mossa, toast): finestra 400×760, senza bordi, trascinabile, ridimensionabile, sempre in
primo piano (disattivabile), tema chiaro/scuro/sistema, navigazione a schede; posizione, dimensione
e preferenze vengono ricordate. I calcoli pesanti girano in un `QThread` separato e sono annullabili.

## Esecuzione da sorgente

Requisiti: Python 3.12 (testato anche con 3.14).

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate    Linux/macOS: source .venv/bin/activate
pip install -r requirements-dev.txt -c constraints.txt   # versioni bloccate, come in CI
python main.py
```

## Test

```bash
python -m pytest -q                 # suite completa (239 test)
python -m pytest -q -m "not slow"   # salta le verifiche esaustive (~20 s in meno)
```

Su sistemi senza display impostare `QT_QPA_PLATFORM=offscreen` per i test GUI.

Verifiche indipendenti incluse:

* **Evaluator**: enumerazione di tutte le 2.598.960 mani da 5 carte → frequenze da manuale
  (1.302.540 High Card … 40 Straight Flush, di cui 4 Royal) e 7.462 classi distinte; confronto con
  un evaluator di riferimento ingenuo e separato (`tests/reference_evaluator.py`) su migliaia di
  mani casuali da 7 carte.
* **Equity**: l'enumerazione esatta coincide con un brute force basato sull'evaluator di
  riferimento; AsAh vs KdKc preflop = 81,06% win / 0,38% tie su 1.712.304 board (valori pubblicati
  di PokerStove/Equilab); Monte Carlo entro il margine statistico dichiarato.
* **Odds**: formule verificate con casi numerici e punti di break-even.
* **SQLite**: persistenza tra connessioni, vincoli, cascate, filtri.
* **Vision**: riconoscimento di tutte e 52 le carte, carte scalate, slot vuoti, apprendimento di un
  set di template con stile diverso.

## Build dell'eseguibile Windows

```bash
pip install -r requirements-dev.txt -c constraints.txt
pyinstaller EFFE.spec --noconfirm --clean     # → dist/EFFE.exe
```

`tools/make_icon.py` rigenera l'icona, `tools/make_templates.py` il set di template predefinito.

## Uso rapido

0. **Tavolo**: premi **SCANSIONA** (o Stamp con *Auto* attivo). EFFE legge le tue 2 carte e il
   board, poi mostra la mossa. Indica quanti avversari sono in gioco e, se vuoi le pot odds, piatto e
   puntata da pagare (stessa unità della big blind). Se una carta è letta male cliccala e correggila:
   EFFE memorizza la correzione e la lettura successiva su quel tavolo sarà più precisa.
1. **Mano**: clicca sugli slot per scegliere le carte (clic destro per svuotare) oppure scrivi
   `AsKd Qh7c2d` nell'inserimento rapido.
2. **Equity**: aggiungi avversari come *Random*, *Mano* o *Range* (es. `QQ+, AKs`) e scegli
   *Auto*, *Esatto* o *Monte Carlo*. Il risultato indica sempre se è **ESATTO** o una **STIMA**.
3. **Odds**: inserisci pot e call; *Usa ultima equity calcolata* importa l'equity appena calcolata.
4. **Range**: scegli la posizione, dipingi la matrice (peso con lo slider), confronta con un'altra
   posizione, esporta in JSON o invia il range alla pagina Equity.
5. **Sessioni**: crea una sessione (origine reale/simulata/studio), registra mani, consulta storico
   e statistiche.
6. **Vision**: *Cattura* o *Apri immagine* → crea un profilo → *Disegna slot* per ogni carta →
   *Riconosci carte*. Per un tavolo reale: correggi manualmente le carte e premi *Impara template*
   finché il set non copre il mazzo; da lì il riconoscimento è automatico per quel layout.

### Lettura automatica delle carte (pagina Tavolo)

Non serve calibrare. EFFE lavora sempre sullo screenshot alla risoluzione originale: cerca i simboli
scuri dentro le zone chiare (gli indici valore + seme negli angoli delle carte, anche quando le carte
sono sovrapposte, inclinate o coperte in parte), li confronta con un archivio di glifi disegnati con i
font di sistema e con forme di semi, e usa il colore per distinguere i semi (supporta i mazzi a 4
colori). I semi piccoli vengono confrontati anche in scala di grigi e verificati col seme grande al
centro della carta. Il board è la riga di 3–5 carte più vicina al centro, la tua mano la coppia più
in basso. Con più monitor SCANSIONA li legge tutti e usa quello con il tavolo.

* Vengono inserite **solo le carte lette con sicurezza**; quelle incerte sono segnalate ("5s?") con
  le alternative, mai inventate. Carte lette due volte o un board di 1–2 carte vengono scartati.
* Se trova solo il board lo inserisce comunque e dice cosa manca; con la stessa mano un board letto
  più corto non cancella turn e river già presenti.
* Le carte che hai inserito **a mano** non vengono sostituite senza conferma.
* **Dettagli lettura** mostra lo screenshot con i riquadri (verde = sicura, arancio = incerta,
  rosso = valore senza seme, azzurro = area del tavolo), le confidenze di valore e seme, i passaggi
  (zone chiare, simboli, coppie) e il motivo di ogni errore. Le ultime 10 scansioni (screenshot,
  overlay e rapporto JSON) restano solo sul PC in `%APPDATA%\EFFE\debug`.
* Le correzioni manuali vengono salvate in `%APPDATA%\EFFE\glyphs` e rendono più precisa la lettura
  successiva.
* **Calibrazione (pagina Vision)**: *Seleziona area tavolo* limita la lettura al tavolo; *Lettura
  automatica* mostra i risultati sull'immagine; *Crea slot dalle carte trovate* salva le posizioni
  delle carte nel profilo. SCANSIONA usa il profilo scelto (area e slot sono relativi, quindi
  valgono a qualunque risoluzione). Se serve, resta disponibile il vecchio riconoscimento a template.

### Nota sulla Computer Vision (calibrazione manuale)

Il set di template **predefinito** è generato da EFFE (`vision/synthetic.py`) e riconosce le carte
disegnate in quello stile (usato nei test). Ogni client di poker disegna le carte in modo diverso:
per uno specifico tavolo occorre creare un set di template con *Impara template*. Le coordinate
degli slot sono relative all'immagine, quindi il profilo resta valido se la finestra cambia scala
mantenendo le proporzioni.

## Architettura

```
EFFE/
├── main.py                    entry point
├── core/                      logica matematica pura (nessuna dipendenza da Qt/OpenCV)
│   ├── cards.py  deck.py      carte (int 0–51), parsing, validazione, mazzo con seed
│   ├── evaluator.py           valutatore 5–7 carte a bitmask + analisi descrittiva
│   ├── fast_eval.py           valutatore vettoriale NumPy (stessi punteggi) per l'enumerazione esatta
│   ├── monte_carlo.py         specifiche giocatori, campionamento, Monte Carlo
│   ├── equity.py              enumerazione esatta + selezione automatica del metodo
│   ├── outs.py                outs e probabilità esatte di miglioramento
│   ├── odds.py                pot odds, EV, SPR, implied/reverse implied
│   ├── ranges.py              matrice 169, range pesati, notazione, JSON, preset posizioni
│   └── board_analyzer.py      texture del board, nuts
├── vision/                    OpenCV/MSS: cattura, lettura automatica (auto_detect, glyphs), calibrazione
├── database/                  SQLite (schema versionato) e modelli
├── analytics/                 storico mani, sessioni, report, table_tracker (tavolo → mani → strade)
├── app/                       GUI PySide6 (window, navigation, theme, pages/, components/)
├── tests/                     pytest (core, analytics, vision, GUI offscreen)
└── assets/                    icone SVG, icona dell'app
```

`core` è utilizzabile da solo, ad esempio:

```python
from core.cards import parse_cards
from core.equity import calculate_equity
from core.ranges import Range

r = calculate_equity(tuple(parse_cards("AsKs")), [Range.parse("QQ+, AKo")],
                     board=parse_cards("Kh 7d 2c"))
print(r.method_label(), r.hero.equity)
```

## Limiti noti

* L'enumerazione esatta preflop testa-a-testa (1,7 milioni di board) richiede ~3 s con il valutatore
  vettoriale NumPy; in modalità *Auto* si usa Monte Carlo (100.000 simulazioni ≈ 1,5 s); *Esatto* resta disponibile manualmente.
* I range preimpostati per posizione sono indicativi (non output di solver) e modificabili.
* La lettura automatica è stata verificata su tavoli generati che imitano un client (carte a
  ventaglio, targhetta che copre le carte, chat, pulsanti; font, dimensioni e mazzi a 4 colori
  diversi, su Linux e Windows), non sui client reali. Non legge il seme quando è coperto (indici col
  seme solo in basso); con finestre piccole i semi dell'indice sotto i ~12 px, soprattutto su carte
  inclinate, distinguono male picche e fiori. In questi casi la carta viene segnalata come incerta o
  mancante, mai inventata, e si corregge a mano.
* Il consiglio è aritmetica di poker (equity contro range realistici, pot odds, outs, classifica
  preflop), non l'output di un solver: non conosce posizione, stack e tendenze degli avversari.
* La finestra è senza bordi nativi: lo snap di Windows funziona trascinando dalla barra del titolo,
  il ridimensionamento dai bordi o dall'angolo in basso a destra.
