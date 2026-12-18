"""Concept library.

Every explanation is made of

* **rules** – statements with their status: ``formula`` (closed form, exact),
  ``definition`` (a convention EFFE uses) or ``heuristic`` (rule of thumb);
* **facts** – numbers computed now by the engine on the example shown (the
  user can change hand, board and ranges), each tagged with how it was
  obtained.

Nothing is asserted as a mathematical truth unless it is a formula or an
exact computation.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable

import numpy as np

from core import range_presets as charts
from core.cards import card_pretty, parse_cards
from core.equity import calculate_equity
from core.preflop import top_range
from core.ranges import Range, class_size
from strategy import theory
from strategy.hand_strength import analyze_strength
from strategy.matrix import equity_matrix, expand

RULE_LABELS = {"formula": "Formula esatta", "definition": "Definizione", "heuristic": "Regola empirica"}
FACT_LABELS = {"exact": "Calcolo esatto", "estimate": "Stima Monte Carlo", "chart": "Range indicativi",
               "solver": "Equilibrio approssimato", "formula": "Formula"}


@dataclass
class Rule:
    text: str
    status: str            # formula | definition | heuristic


@dataclass
class Fact:
    label: str
    value: str
    source: str            # key of FACT_LABELS
    note: str = ""


@dataclass
class Explanation:
    title: str
    summary: str
    rules: list[Rule] = field(default_factory=list)
    facts: list[Fact] = field(default_factory=list)
    table: tuple[list[str], list[list[str]]] | None = None      # header, rows
    takeaway: str = ""
    related_drills: list[str] = field(default_factory=list)


@dataclass
class Concept:
    key: str
    title: str
    question: str
    inputs: dict[str, str]                 # field -> default text (hand, board, range, ...)
    build: Callable[[dict], Explanation]
    heavy: bool = False


def _pc(x: float, d: int = 0) -> str:
    return f"{x * 100:.{d}f}%"


def _cards(text: str, n: tuple[int, ...]) -> list[int]:
    cards = parse_cards(text)
    if len(cards) not in n:
        raise ValueError(f"Servono {' o '.join(map(str, n))} carte: {text!r}")
    return cards


def _river_split(hero: tuple[int, int], board: list[int], villain: Range):
    """Villain's river range sorted by strength, with the hero's result against each combo."""
    vc, vw = expand(villain, list(board) + list(hero))
    hc = np.asarray([sorted(hero)], dtype=np.int16)
    em = equity_matrix(hc, vc, board)
    e = em.equity[0].astype(np.float64)
    return vc, vw, e


# --------------------------------------------------------------------------- 1. bluff candidates
def _bluff(inp: dict) -> Explanation:
    hole = _cards(inp["hand"], (2,))
    board = _cards(inp["board"], (5,))
    villain = Range.parse(inp["range"])
    hs = analyze_strength(hole, board)
    vc, vw, e = _river_split(tuple(hole), board, villain)
    eq = float((e * vw).sum() / vw.sum())
    # how the hero's cards thin the villain's strongest hands (top 30% of the range by strength)
    all_c, all_w = expand(villain, board)
    from strategy.matrix import _scores
    sc = _scores(all_c, np.asarray(board, dtype=np.int16))
    order = np.argsort(-sc)
    cum = np.cumsum(all_w[order])
    strong = order[cum <= 0.30 * cum[-1]] if len(order) else order
    hset = set(hole)
    blocked = float(sum(all_w[i] for i in strong if int(all_c[i][0]) in hset or int(all_c[i][1]) in hset))
    strong_w = float(all_w[strong].sum())
    weak = order[cum > 0.60 * cum[-1]]
    blocked_weak = float(sum(all_w[i] for i in weak if int(all_c[i][0]) in hset or int(all_c[i][1]) in hset))
    weak_w = float(all_w[weak].sum())
    pot, bet = 100.0, 75.0
    ex = Explanation(
        "Perché una mano è adatta a un bluff",
        "Un buon bluff ha poco valore allo showdown (facendo check perderebbe quasi sempre) e toglie "
        "all'avversario combinazioni forti con cui chiamerebbe, senza togliergli quelle che folderebbe.",
        [Rule(f"Un bluff puro di {bet:g} in un piatto di {pot:g} è in pareggio se l'avversario folda "
              f"{_pc(theory.alpha(pot, bet))} delle volte: α = bet / (pot + bet).", "formula"),
         Rule("Valore allo showdown basso = poco da perdere rinunciando al check.", "heuristic"),
         Rule("Blocker utili: carte che riducono le combinazioni forti del range che chiama; blocker dannosi: "
              "carte che riducono le combinazioni che folderebbero.", "heuristic")],
        [Fact("Mano", f"{' '.join(card_pretty(c) for c in hole)} · {hs.title}", "exact"),
         Fact("Equity allo showdown contro il range", _pc(eq, 1), "exact",
              "più è bassa, meno si rinuncia trasformando la mano in bluff"),
         Fact("Combo forti dell'avversario (top 30% del range) bloccate",
              f"{blocked:.1f} su {strong_w:.1f} ({_pc(blocked / strong_w if strong_w else 0)})", "exact"),
         Fact("Combo deboli dell'avversario (ultimo 40%) bloccate",
              f"{blocked_weak:.1f} su {weak_w:.1f} ({_pc(blocked_weak / weak_w if weak_w else 0)})", "exact",
              "bloccarne molte è un difetto: sono le mani che folderebbero"),
         ] + [Fact("Blocker", b, "exact") for b in hs.blockers],
        takeaway=("Equity allo showdown sotto il 25% e blocker sulle mani forti: candidata naturale al bluff."
                  if eq < 0.25 and strong_w and blocked / strong_w >= 0.08 else
                  "Con questa equity allo showdown il check conserva valore: come bluff è una scelta meno "
                  "naturale." if eq >= 0.25 else
                  "Poco valore allo showdown ma pochi blocker utili: bluff possibile, non ideale."),
        related_drills=["value_bet", "river_bluffcatch"])
    return ex


# --------------------------------------------------------------------------- 2. when to check
def _check(inp: dict) -> Explanation:
    from solver import SolveJob, classify, run_job

    job = SolveJob(board=inp["board"], hero_range=inp["hero_range"], villain_range=inp["range"],
                   pot=float(inp.get("pot", 6)), stack=float(inp.get("stack", 97)), iterations=250)
    res = run_job(job)
    from study.analysis import range_edge
    edge = range_edge(res)
    check = next((a.range_frequency for a in res.actions if a.kind == "check"), 0.0)
    facts = [Fact("Equity di range (hero vs avversario)", f"{_pc(edge.hero_equity, 1)} vs {_pc(edge.villain_equity, 1)}",
                  "exact" if res.matrix.exact else "estimate"),
             Fact("Mani con equity ≥ 80%", f"{_pc(edge.hero_nutted, 1)} del tuo range vs "
                                           f"{_pc(edge.villain_nutted, 1)} del suo", "exact" if res.matrix.exact else "estimate",
                  "definizione di nut advantage usata da EFFE"),
             Fact("Frequenza di check del modello", _pc(check), "solver" if len(res.matrix.hero) and
                  len(parse_cards(inp["board"])) == 5 else "estimate", classify(res).label)]
    for a in res.actions:
        if a.kind != "check":
            facts.append(Fact(a.label, _pc(a.range_frequency), "estimate", "frequenza sul range"))
    return Explanation(
        "Quando un check può essere preferibile",
        "Il check è favorito quando il tuo range non ha vantaggio (di equity o di mani fortissime) sul board, "
        "quando la mano ha valore allo showdown ma poche mani peggiori la chiamerebbero, o quando puntare "
        "ti esporrebbe a un rilancio che non puoi sostenere.",
        [Rule("Range advantage = differenza tra l'equity dei due range sul board.", "definition"),
         Rule("Nut advantage = differenza tra le quote di mani con equity ≥ 80% nei due range.", "definition"),
         Rule("Senza vantaggio di range o di nuts la frequenza di puntata scende e cresce quella di check.",
              "heuristic")],
        facts,
        takeaway=(f"Su questo board il modello fa check {_pc(check)} delle volte: "
                  + ("il check è l'azione principale del range." if check >= 0.5 else
                     "puntare resta l'azione più frequente, ma una parte del range fa check.")),
        related_drills=["cbet", "threebet_ip"])


# --------------------------------------------------------------------------- 3. equity vs range
def _equity_range(inp: dict) -> Explanation:
    hole = tuple(_cards(inp["hand"], (2,)))
    board = _cards(inp["board"], (0, 3, 4, 5)) if inp.get("board", "").strip() else []
    rows, facts = [], []
    for name, r in (("Mano casuale", None), ("Top 40%", top_range(0.40)), ("Top 20%", top_range(0.20)),
                    ("Top 10%", top_range(0.10)), ("Top 4%", top_range(0.04)),
                    ("Range inserito", Range.parse(inp["range"]) if inp.get("range", "").strip() else None)):
        if name == "Range inserito" and r is None:
            continue
        res = calculate_equity(hole, [r], board, method="auto", iterations=40_000, seed=11)
        rows.append([name, _pc(res.hero.equity, 1), "esatto" if res.is_exact else
                     f"stima ±{_pc(res.hero.margin95 or 0, 1)}"])
        if name in ("Mano casuale", "Top 4%"):
            facts.append(Fact(f"Equity contro {name.lower()}", _pc(res.hero.equity, 1),
                              "exact" if res.is_exact else "estimate"))
    spread = float(rows[0][1].rstrip("%")) - float(rows[4][1].rstrip("%"))
    return Explanation(
        "Come cambia l'equity con il range avversario",
        "L'equity non è una proprietà della mano: dipende dalle mani che l'avversario può avere. Più il suo "
        "range è stretto e forte, più scende l'equity delle mani medie.",
        [Rule("Equity = probabilità di vincere + metà della probabilità di pareggiare, a carte scoperte fino "
              "al river.", "definition"),
         Rule("Per chiamare serve equity ≥ call / (piatto + call).", "formula")],
        facts, (["Range avversario", "Equity", "Metodo"], rows),
        takeaway=f"Tra una mano casuale e il top 4% questa mano perde {spread:.0f} punti di equity.",
        related_drills=["allin", "bb_vs_btn"])


# --------------------------------------------------------------------------- 4. blockers
def _blockers(inp: dict) -> Explanation:
    hole = _cards(inp["hand"], (2,))
    board = _cards(inp["board"], (3, 4, 5))
    villain = Range.parse(inp["range"])
    hs = analyze_strength(hole, board)
    free = villain.combos(board)
    held = villain.combos(list(board) + list(hole))
    rows = []
    by_class_free: dict[str, float] = {}
    by_class_held: dict[str, float] = {}
    from core.ranges import hand_to_class
    for wc in free:
        k = hand_to_class(*wc.cards)
        by_class_free[k] = by_class_free.get(k, 0) + wc.weight
    for wc in held:
        k = hand_to_class(*wc.cards)
        by_class_held[k] = by_class_held.get(k, 0) + wc.weight
    for k, n in sorted(by_class_free.items(), key=lambda kv: kv[1] - by_class_held.get(kv[0], 0), reverse=True):
        lost = n - by_class_held.get(k, 0)
        if lost > 1e-9:
            rows.append([k, f"{n:.1f}", f"{by_class_held.get(k, 0):.1f}", f"−{lost:.1f}"])
    tot_free, tot_held = sum(by_class_free.values()), sum(by_class_held.values())
    facts = [Fact("Combo del range sul board", f"{tot_free:.1f}", "exact"),
             Fact("Combo rimaste con le tue carte", f"{tot_held:.1f} (−{tot_free - tot_held:.1f})", "exact"),
             Fact("Combo di nuts disponibili all'avversario",
                  f"{hs.nut_combos} (ne blocchi {hs.nut_combos_blocked})", "exact")]
    facts += [Fact("Blocker", b, "exact") for b in hs.blockers]
    return Explanation(
        "Perché un blocker è importante",
        "Le carte che hai in mano non possono essere nelle mani dell'avversario. Togliendo combinazioni a una "
        "parte precisa del suo range cambi la proporzione tra mani forti e deboli che ti trovi davanti.",
        [Rule("Una coppia in mano ha 6 combo, una mano suited 4, una offsuit 12; ogni carta nota ne elimina "
              "una parte calcolabile.", "formula"),
         Rule("Bloccare le mani forti dell'avversario favorisce bluff e bluff-catch leggeri; bloccare le sue "
              "mani deboli li sfavorisce.", "heuristic")],
        facts, (["Mano avversaria", "Combo senza blocker", "Con le tue carte", "Differenza"], rows[:14]),
        takeaway=f"Le tue due carte tolgono {tot_free - tot_held:.1f} combo "
                 f"({_pc((tot_free - tot_held) / tot_free if tot_free else 0)}) al range inserito.",
        related_drills=["river_bluffcatch"])


# --------------------------------------------------------------------------- 5. position
def _position(inp: dict) -> Explanation:
    n = int(inp.get("players", 6))
    from table.positions import position_names
    rows = []
    for pos in position_names(n):
        if pos == "BB":
            continue
        r = charts.open_range(pos, n)
        behind = len(position_names(n)) - 1 - position_names(n).index(pos)
        rows.append([pos, _pc(r.coverage(), 1), f"{r.combo_count():.0f}", str(behind)])
    first, last = rows[0], next(r for r in rows if r[0] == "BTN")
    return Explanation(
        "Come interpretare la posizione",
        "Chi agisce dopo vede le azioni degli altri prima di decidere e ha meno giocatori alle spalle che "
        "possono svegliarsi con una mano forte. Per questo i range di apertura si allargano avvicinandosi al "
        "bottone.",
        [Rule("Più giocatori devono ancora parlare, più è probabile che almeno uno abbia una mano forte.",
              "formula"),
         Rule("In posizione si realizza una quota maggiore della propria equity (si controlla la dimensione del "
              "piatto e si vede un'azione in più).", "heuristic")],
        [Fact(f"Open da {first[0]}", f"{first[1]} delle mani", "chart"),
         Fact("Open dal bottone", f"{last[1]} delle mani", "chart"),
         Fact("P(almeno una mano top 10% tra chi deve parlare) da " + first[0],
              _pc(1 - 0.9 ** int(first[3]), 0), "formula", f"1 − 0,9^{first[3]}"),
         Fact("Stessa probabilità dal bottone", _pc(1 - 0.9 ** int(last[3]), 0), "formula", f"1 − 0,9^{last[3]}")],
        (["Posizione", "Open (% mani)", "Combo", "Giocatori alle spalle"], rows),
        takeaway="I range sono indicativi (non output di un solver): servono a vedere la tendenza, non il "
                 "valore esatto.",
        related_drills=["bb_vs_btn", "cbet"])


# --------------------------------------------------------------------------- 6. stack depth
def _stacks(inp: dict) -> Explanation:
    from solver import pushfold

    hole = _cards(inp["hand"], (2,))
    from core.ranges import hand_to_class
    hc = hand_to_class(*hole)
    rows, facts = [], []
    if pushfold.available():
        for s in (6.0, 10.0, 15.0, 20.0, 25.0):
            sol = pushfold.solve(s)
            rows.append([f"{s:g} BB", _pc(pushfold.coverage(sol.push)), _pc(pushfold.coverage(sol.call)),
                         _pc(sol.frequency(hc, "push")), f"{sol.ev(hc, 'push'):+.2f} BB"])
        facts.append(Fact(f"{hc}: push dallo small blind", " · ".join(f"{r[0]} {r[3]}" for r in rows), "solver",
                          "equilibrio del gioco push/fold heads-up"))
    spr_rows = [(1, "stack impegnato"), (4, "top pair è una mano da stack"), (10, "servono doppie coppie o meglio"),
                (20, "contano nuts e progetti forti")]
    for spr, txt in spr_rows:
        g = theory.geometric_fraction(spr, 3)
        facts.append(Fact(f"SPR {spr}", f"puntata geometrica su 3 street: {_pc(g)} del piatto", "formula", txt))
    return Explanation(
        "Come cambia una decisione con stack differenti",
        "Con stack corti conta l'equity all-in e i range di push si allargano; con stack profondi contano le "
        "puntate future, quindi mani che fanno nuts e posizione valgono di più mentre le coppie singole "
        "perdono valore.",
        [Rule("SPR = stack effettivo / piatto.", "definition"),
         Rule("Puntata geometrica: frazione costante f del piatto su n street che porta all-in al river, "
              "f = ((1 + 2·SPR)^(1/n) − 1) / 2.", "formula"),
         Rule("Soglie di SPR per impegnare lo stack con top pair / doppia coppia.", "heuristic")],
        facts, (["Stack", "Push SB", "Call BB", f"Push con {hc}", f"EV push {hc}"], rows) if rows else None,
        takeaway="I range di push/fold sono l'equilibrio di un gioco semplificato (solo all-in o fold).",
        related_drills=["short_stack", "allin"])


# --------------------------------------------------------------------------- 7. bet sizing
def _sizing(inp: dict) -> Explanation:
    pot = float(inp.get("pot", 100))
    rows = []
    for f in (0.25, 0.33, 0.5, 0.66, 0.75, 1.0, 1.5, 2.0):
        t = theory.bet_theory(pot, f * pot)
        rows.append([_pc(f), _pc(t.alpha, 1), _pc(t.mdf, 1), _pc(t.caller_equity, 1), _pc(t.bluff_share, 1),
                     f"{t.value_per_bluff:.2f} : 1"])
    return Explanation(
        "Come valutare un bet sizing",
        "La dimensione fissa il prezzo che offri: più punti, più l'avversario deve foldare per non farti "
        "guadagnare con i bluff, e più bluff puoi avere per ogni mano di valore. Puntate grandi vanno con "
        "range polarizzati, piccole con range che vogliono essere chiamati da molte mani peggiori.",
        [Rule("α = bet / (pot + bet): frequenza di fold che rende in pareggio un bluff puro.", "formula"),
         Rule("MDF = pot / (pot + bet): difesa minima che impedisce il bluff automatico.", "formula"),
         Rule("Equity richiesta a chi chiama = bet / (pot + 2·bet).", "formula"),
         Rule("Un range polarizzato rende indifferente un bluff-catcher con una quota di bluff pari a "
              "bet / (pot + 2·bet).", "formula"),
         Rule("Sizing grandi con vantaggio di nuts, piccoli con vantaggio di range diffuso.", "heuristic")],
        [Fact("Piatto di riferimento", f"{pot:g}", "formula")],
        (["Puntata (% piatto)", "α (fold necessari)", "MDF", "Equity per chiamare", "Bluff nel range", "Valore : bluff"],
         rows),
        takeaway="Le formule valgono per una singola puntata con range polarizzato contro bluff-catcher: sono "
                 "un riferimento, non una strategia completa.",
        related_drills=["cbet", "value_bet"])


# --------------------------------------------------------------------------- 8. value betting
def _value(inp: dict) -> Explanation:
    hole = tuple(_cards(inp["hand"], (2,)))
    board = _cards(inp["board"], (5,))
    villain = Range.parse(inp["range"])
    frac = float(inp.get("bet", 0.66))
    vc, vw, e = _river_split(hole, board, villain)
    from strategy.matrix import _scores
    sc = _scores(vc, np.asarray(board, dtype=np.int16))
    order = np.argsort(-sc)
    mdf = theory.mdf(1.0, frac)
    cum = np.cumsum(vw[order])
    calling = order[cum <= mdf * cum[-1] + 1e-9]
    if not len(calling):
        calling = order[:1]
    eq_all = float((e * vw).sum() / vw.sum())
    eq_call = float((e[calling] * vw[calling]).sum() / vw[calling].sum())
    worse = float(vw[calling][e[calling] > 0.5].sum())
    better = float(vw[calling][e[calling] < 0.5].sum())
    ok = eq_call > 0.5
    return Explanation(
        "Come riconoscere una situazione favorevole al value betting",
        "Una value bet guadagna quando, tra le mani che chiamano, quelle peggiori della tua sono più di quelle "
        "migliori. Non basta essere avanti contro tutto il range: conta il range che chiama.",
        [Rule("Una puntata al river è di valore se l'equity contro il range che chiama supera il 50%.", "formula"),
         Rule(f"Ipotesi usata per il range che chiama: l'avversario difende la quota MDF = pot / (pot + bet) "
              f"= {_pc(mdf)} con le sue mani migliori.", "definition")],
        [Fact("Equity contro tutto il range", _pc(eq_all, 1), "exact"),
         Fact(f"Equity contro il range che chiama una puntata del {_pc(frac)}", _pc(eq_call, 1), "exact",
              "showdown esatto contro il top MDF del range"),
         Fact("Combo che chiamano e perdono", f"{worse:.1f}", "exact"),
         Fact("Combo che chiamano e vincono", f"{better:.1f}", "exact")],
        takeaway=(f"Contro il range che chiama hai {_pc(eq_call, 1)}: la puntata è di valore sotto questa ipotesi."
                  if ok else f"Contro il range che chiama hai solo {_pc(eq_call, 1)}: sotto questa ipotesi puntare "
                             "isola le mani migliori (meglio check, o una dimensione più piccola)."),
        related_drills=["value_bet"])


CONCEPTS: dict[str, Concept] = {c.key: c for c in (
    Concept("bluff", "Mani adatte al bluff", "Perché una mano è adatta a un bluff?",
            {"hand": "As5s", "board": "Ks 9s 4d 7c 2h", "range": "KQs, KJs, KTs, AKo, KQo, 99, 77, 44, QQ, JJ, TT, "
             "A9s, T9s, 98s, QJs"}, _bluff),
    Concept("check", "Quando fare check", "Quando un check può essere preferibile?",
            {"board": "8h 7h 6d", "hero_range": "22+, A2s+, K9s+, QTs+, JTs, AJo+, KQo",
             "range": "99-22, AJs-A2s, K9s+, Q9s+, J9s+, T8s+, 97s+, 86s+, 75s+, 65s, 54s, ATo+, KJo+"},
            _check, heavy=True),
    Concept("equity_range", "Equity e range", "Come cambia l'equity con il range avversario?",
            {"hand": "AhJd", "board": "", "range": "TT+, AQs+, AKo"}, _equity_range),
    Concept("blockers", "Blocker", "Perché un blocker è importante?",
            {"hand": "AsKd", "board": "Ks 9s 4s", "range": "AA, KK, 99, 44, AKs, AKo, KQs, AQs, AJs, ATs, QJs, "
             "JTs, T9s"}, _blockers),
    Concept("position", "Posizione", "Come interpretare la posizione?", {"players": "6"}, _position),
    Concept("stacks", "Profondità di stack", "Come cambia una decisione con stack differenti?",
            {"hand": "Kh9d"}, _stacks, heavy=True),
    Concept("sizing", "Bet sizing", "Come valutare un bet sizing?", {"pot": "100"}, _sizing),
    Concept("value", "Value betting", "Come riconoscere una situazione favorevole al value betting?",
            {"hand": "AhKd", "board": "Kc 8d 4s 2h 9c", "bet": "0.66",
             "range": "KQs, KJs, KTs, K9s, AKo, KQo, KJo, QQ, JJ, TT, 99, 88, A8s, 98s, 87s, 44, T9s"}, _value),
)}


def explain(key: str, inputs: dict | None = None) -> Explanation:
    c = CONCEPTS[key]
    data = dict(c.inputs)
    data.update({k: v for k, v in (inputs or {}).items() if v is not None})
    return c.build(data)


def class_total(r: Range) -> float:
    return sum(class_size(hc) * w for hc, w in r.items())
