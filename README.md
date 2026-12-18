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

## EFFE Studio: la piattaforma di studio

All'avvio si apre **EFFE Studio**: finestra desktop scura con navigazione superiore e nove moduli,
ognuno con una pagina funzionante. Le funzioni strategiche lavorano su **scenari di studio, mani
simulate e mani concluse**; non sono collegate alla lettura dello schermo.

| Modulo | Cosa fa |
|---|---|
| **Study** | Costruisci qualsiasi spot: giocatori (2–9), posizione dell'hero, blind, ante, stack per posto, carte, board, azioni e puntate in ordine. L'analisi mostra equity, pot odds, EV del call, SPR, outs, blocker, board texture, range advantage e nut advantage, frequenze e alternative con il tipo di riferimento, e le motivazioni con i numeri usati. Gli scenari si salvano e si riaprono. |
| **Custom Solutions** | Definisci range, board, piatto, stack, puntata da fronteggiare e bet sizing; *Game Tree* elenca tutte le linee dell'albero; il solver interno (CFR+, CFR, MCCFR) calcola strategia, EV ed exploitability; *Strategy Evaluator* confronta l'equilibrio con strategie alternative e con soluzioni salvate; *EV Calculator* per le formule esatte; equilibrio **push/fold** testa a testa fino a 25 BB. |
| **Custom Reports** | Report su tutto l'archivio, una mano, una posizione, una street, un range, un giocatore, una sessione o un insieme di mani: distribuzione delle mani, frequenze di azione, bet sizing, EV delle alternative ed errori, confronto con i range indicativi, tendenze degli avversari, andamento. Esportazione **PDF** e **CSV**. Ogni voce è marcata *Verificato*, *Stima* o *Dato mancante*. |
| **Trainer** | Mani simulate contro uno o più avversari: GTO-inspired (campiona dal riferimento EFFE), Tight, Loose, Passive, Aggressive, TAG, LAG, Random. I parametri di ogni profilo sono mostrati. Nessun suggerimento durante la mano; a fine mano la revisione di ogni decisione e il punteggio della sessione. |
| **Range Builder** | Matrice 13×13 con pesi, range di open, call, 3-bet, 4-bet, difesa BB e squeeze per posizione e numero di giocatori, range personalizzati, confronto A/B, intersezione, range advantage preflop, mappa dell'equity di ogni mano contro un range, import/export JSON. |
| **Drills** | Nove esercizi (difesa BB vs BTN, 3-bet pot in posizione, c-bet, check-raise, seconda puntata al turn, river bluff catching, value bet, stack corti, all-in) su tre livelli. Filtri per street, posizione, stack e tipo; progressione, storico, errori ricorrenti, completamento, punteggio, ripetizione degli esercizi sbagliati. |
| **Uploads** | Importa testo EFFE, hand history testuale in stile PokerStars, CSV, JSON e immagini (modulo Vision). Pipeline Input → Parsing → Normalization → Hand Reconstruction → Validation → Analysis con **schermata di validazione manuale**: una mano con errori non si salva. I dati assenti restano assenti. |
| **Hands** | Archivio con filtri (posizione, mano o range, street, risultato, tipo di azione, avversario, data, origine), pagina della mano, **replayer** azione per azione e street per street, analisi strategica salvata, confronto delle alternative in un punto, note, modifica della mano. |
| **Coaching** | Coach locale, senza servizi esterni: otto spiegazioni (bluff, check, equity e range, blocker, posizione, stack, bet sizing, value bet) calcolate su un esempio modificabile, con regole etichettate *Formula esatta*, *Definizione* o *Regola empirica*; spunti e piano di studio ricavati dalle tue decisioni registrate. |

La **Home** mostra i nove moduli, *Trainer Statistics*, *Analyzer Statistics*, *Progress Overview*,
*Recent Activity* e *Quick Actions* in una sola schermata (da 1280×720 in su).

### Che cosa sono i risultati strategici

EFFE non chiama «GTO» ciò che non lo è. Ogni risultato dichiara la sua classe:

| Classe | Significato | Dove compare |
|---|---|---|
| **Equity simulation** | Probabilità di vincere allo showdown contro i range indicati (esatta o Monte Carlo). Non dice come giocare. | Equity, range advantage, decisioni davanti a un all-in |
| **Heuristic strategy** | Range indicativi preflop, oppure modello a **una sola street** su flop e turn (le carte future entrano solo attraverso l'equity, senza puntate successive). | Preflop, flop, turn |
| **Approximate equilibrium** | Equilibrio di Nash approssimato di un gioco astratto dichiarato (dimensioni e rilanci limitati), con **exploitability misurata**: river testa a testa e push/fold preflop. | River, push/fold |
| **Solver-derived equilibrium** | Equilibrio dell'albero completo calcolato da un solver esterno. EFFE **non ne include uno**: l'interfaccia `strategy.solver_api.SolverBackend` permette di registrarne uno. | Solo con un backend registrato |

Metriche di studio (niente punteggi inventati):

* **Accuratezza** = decisioni corrette o accettabili / decisioni valutate rispetto al riferimento.
* **Punteggio** = media dei punteggi 0–100 delle singole decisioni.
* **EV perso** in BB, solo dove il riferimento ha un EV; le decisioni senza riferimento affidabile
  sono contate a parte e non entrano nelle percentuali.
* **Tempo di studio** = tempo con la pagina di un modulo aperta.

### Formati di importazione

Testo EFFE (più mani nello stesso file si separano con una riga `---`):

```
players: 6
blinds: 0.5/1
stacks: 100
hero: BTN AsKd
PREFLOP
CO: raise 2.5
BTN: raise 7.5
CO: call
FLOP Kh 7d 2c
CO: check
BTN: bet 33%
CO: fold
```

CSV (prima riga di intestazione; JSON: lista di oggetti con gli stessi campi, oppure mani `effe-hand`):
`played_at, players, sb, bb, ante, stacks, hero, hero_cards, preflop, flop, flop_actions, turn,
turn_actions, river, river_actions, winner, notes`. Le azioni di una street sono separate da `|`
(`CO: raise 2.5 | BTN: call`). Se una colonna manca (per esempio gli stack), la schermata di validazione lo
segnala come avviso e mostra il valore predefinito usato, da confermare o correggere.

Hand history testuale: formato in stile PokerStars (cash game No-Limit Hold'em). Il rake non è
modellato: il risultato è calcolato sul piatto senza rake e la mano riporta un avviso.

Immagini: Vision legge **solo le carte**. Posizioni, stack, blind e azioni restano `??` nella
schermata di validazione finché non li inserisci.

## Strumenti classici

Il menu **Strumenti** di EFFE Studio apre la finestra compatta delle versioni precedenti, invariata:

| Modulo | Cosa fa |
|---|---|
| **Tavolo** | **SCANSIONA** (F8 con EFFE attivo) cattura lo schermo e legge le carte da solo, senza calibrazione; **Incolla** (Ctrl+V) legge uno screenshot dagli appunti e, con *Auto* attivo, ogni Stamp / Win+Shift+S viene letto subito; si può anche trascinare un'immagine. Mostra la **mossa consigliata** (Rilancia, Punta, Chiama, Check, Fold con importo), equity animata, vinci/pareggi/perdi, outs e probabilità al turn/river, equity richiesta dalle pot odds e il motivo di ogni consiglio. Nuove carte in mano = nuova mano; board più lungo = strada successiva; *Nuovo tavolo* apre una nuova sessione. Tutto viene salvato nello storico. |
| **01 Hand Analyzer** | Selettore grafico delle 52 carte, 2 hole cards + 5 community, validazione e duplicati, migliore combinazione di 5 carte, categoria (High Card … Royal Flush), kicker, valore e motivazione, texture del board e nuts attuali. |
| **02 Probability Engine** | Equity, win/tie/lose contro 1–8 avversari (mano precisa, range pesato o random). Enumerazione **esatta** quando gestibile, altrimenti **Monte Carlo** con iterazioni, seed e margine d'errore al 95%. Outs, probabilità di miglioramento esatte, confronto con la regola del 2/4. |
| **03 Odds Calculator** | Pot odds, equity richiesta, EV, SPR, stack effettivo, implied e reverse implied odds, conversione chips ↔ BB. |
| **04 Range Lab** | Matrice 13×13 interattiva, range pesati, notazione standard (`22+, ATs+, KTs-K7s, AQo:50%`), copertura, confronto tra range, range per posizione (UTG, MP, CO, BTN, SB, BB), import/export JSON. |
| **05 Session Analytics** | SQLite locale: sessioni, mani, board, posizioni, stack, risultati. Statistiche (mani, profitto, mani vinte, BB/100, per posizione e per tipologia), grafico cumulativo, storico filtrabile. I dati reali, simulati e di studio sono distinti e non vengono mai inventati valori mancanti. |
| **06 Computer Vision** | Cattura schermo (MSS) o immagine da file, calibrazione degli slot trascinando rettangoli, riconoscimento con template matching OpenCV (nessuna AI), confidence e margine, correzione manuale, apprendimento di nuovi set di template dal tuo tavolo. |

Finestra compatta in stile gioco mobile (pulsanti 3D, carte animate, anello equity, banner della mossa, toast): finestra 400×760, senza bordi, trascinabile, ridimensionabile, sempre in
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
python -m pytest -q                 # suite completa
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

## Uso rapido (strumenti classici)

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
│   ├── board_analyzer.py      texture del board, nuts
│   ├── preflop.py             classifica delle 169 mani
│   └── range_presets.py       range indicativi per situazione e posizione
├── table/                     posizioni 2–9 giocatori, configurazione del tavolo, motore della mano
│                              (blind, ante, side pot, all-in) deterministico e riproducibile
├── strategy/                  teoria in forma chiusa (alpha, MDF, sizing geometrico), matrici di equity
│                              range contro range, CFR / CFR+ / MCCFR, interfaccia dei backend solver
├── study/                     scenari, lettura dello spot, strategia di riferimento, valutazione
│                              di una decisione, revisione di una mano
├── solver/                    Game Tree Builder, Range Manager, Action Space Generator, EV Calculator,
│                              Strategy Evaluator, Solver Interface, equilibrio push/fold
├── ranges/                    statistiche dei range, intersezione, equity preflop, libreria SQLite
├── trainer/                   profili degli avversari (parametri dichiarati) e sessione di allenamento
├── drills/                    catalogo degli esercizi, livelli, progressione, ripetizione degli errori
├── uploads/                   pipeline di importazione (testo, hand history, CSV, JSON, immagini)
├── hands/                     archivio delle mani, filtri, esportazione in testo, replayer
├── coaching/                  spiegazioni dei concetti e spunti dai dati dell'utente
├── reports/                   report con stato verificato / stima / mancante, CSV e PDF
├── vision/                    OpenCV/MSS: cattura, lettura automatica (auto_detect, glyphs), calibrazione
├── database/                  SQLite (schema versionato) e modelli
├── analytics/                 decisioni valutate e attività di studio (study_stats), storico e sessioni
├── app/studio/                EFFE Studio: tema, widget condivisi, finestra, Home e le nove pagine
├── app/                       strumenti classici (window, navigation, theme, pages/, components/)
├── tests/                     pytest (core, motore della mano, solver, moduli di studio, vision, GUI offscreen)
└── assets/                    icone, tabella di equity preflop (assets/data)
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

* **Nessun solver completo multi-street.** Su flop e turn il riferimento è un modello a una street:
  utile per confrontare opzioni, non è una soluzione GTO e non considera le puntate successive. Il
  river e il push/fold sono equilibri approssimati di alberi con poche dimensioni di puntata.
* Il solver interno è **testa a testa**. Negli spot multiway Study mostra equity, pot odds e range
  indicativi; le decisioni postflop multiway non hanno frequenze di riferimento.
* I profili del Trainer sono modelli a regole con parametri dichiarati, non riproduzioni di
  giocatori reali; il profilo *GTO-inspired* campiona dal riferimento EFFE, con i limiti sopra.
* I range avversari non dichiarati sono quelli indicativi dedotti dalle azioni preflop: dopo più
  puntate postflop i range reali sono più stretti e l'equity mostrata tende a essere ottimistica
  (la valutazione lo segnala e non assegna mai un errore grave in questi casi).
* La tabella di equity preflop (169×169) è una simulazione Monte Carlo con seed fisso
  (`tools/make_preflop_equity.py`), precisa a circa ±1%.
* Importazione: rake, straddle, run-it-twice e formati diversi da quelli elencati non sono gestiti;
  le mani non ricostruibili vengono rifiutate con il motivo, non corrette in silenzio.
* I calcoli pesanti girano in thread separati e sono annullabili; la revisione di una mano richiede
  da meno di un secondo a qualche secondo, MCCFR e il profilo GTO-inspired sono i più lenti.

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
