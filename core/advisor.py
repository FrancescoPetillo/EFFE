"""Decision helper: from the cards on the table to a suggested action.

The advice is plain poker arithmetic, stated with its reasons:

* **Preflop** – the hand's place among the 169 starting hands
  (:mod:`core.preflop`), the number of opponents and the size of the bet to
  call (in big blinds) give a standard open / call / fold suggestion.
* **Postflop** – equity is computed (exact or Monte Carlo) against opponents
  holding a realistic range (they did not fold preflop), then compared with
  thresholds that depend on the number of opponents, with the pot odds when
  pot and bet are known, and with the outs for drawing hands.

Amounts are in any unit (chips or big blinds) as long as pot, bet and big
blind use the same one.  The suggestion is a study aid, not a solver.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Sequence

from .cards import CardError, ensure_unique
from .equity import calculate_equity
from .evaluator import HandCategory, analyze
from .monte_carlo import EquityResult, ProgressFn, StopFn
from .outs import compute_outs
from .preflop import hand_percentile, top_range
from .ranges import hand_to_class

STYLES = {"tight": 0.25, "normal": 0.45, "loose": 0.75}
STYLE_LABELS = {"tight": "Prudenti", "normal": "Normali", "loose": "Larghi"}

CATEGORY_IT = {
    HandCategory.HIGH_CARD: "Carta alta",
    HandCategory.ONE_PAIR: "Coppia",
    HandCategory.TWO_PAIR: "Doppia coppia",
    HandCategory.THREE_OF_A_KIND: "Tris",
    HandCategory.STRAIGHT: "Scala",
    HandCategory.FLUSH: "Colore",
    HandCategory.FULL_HOUSE: "Full",
    HandCategory.FOUR_OF_A_KIND: "Poker",
    HandCategory.STRAIGHT_FLUSH: "Scala colore",
    HandCategory.ROYAL_FLUSH: "Scala reale",
}

STREETS = {0: "preflop", 3: "flop", 4: "turn", 5: "river"}
STREET_LABELS = {"preflop": "Preflop", "flop": "Flop", "turn": "Turn", "river": "River"}

# action -> (title, colour key used by the UI)
ACTIONS = {
    "raise": ("RILANCIA", "raise"),
    "bet": ("PUNTA", "bet"),
    "allin": ("ALL-IN", "raise"),
    "call": ("CHIAMA", "call"),
    "check": ("CHECK", "check"),
    "fold": ("FOLD", "fold"),
}

# postflop equity thresholds by number of opponents: (monster, strong, medium)
_THRESHOLDS = {1: (0.85, 0.65, 0.50), 2: (0.70, 0.50, 0.36), 3: (0.60, 0.42, 0.28)}


def thresholds(opponents: int) -> tuple[float, float, float]:
    return _THRESHOLDS.get(opponents, (0.55, 0.36, 0.23))


@dataclass
class Situation:
    hole: Sequence[int]
    board: Sequence[int] = ()
    opponents: int = 1
    pot: float | None = None        # everything in the middle, opponents' bets included
    to_call: float | None = None    # 0 = nobody bet; None = not given
    big_blind: float = 1.0
    style: str = "normal"

    @property
    def street(self) -> str:
        return STREETS[len(self.board)]

    def validate(self) -> None:
        if len(self.hole) != 2:
            raise CardError("Servono le 2 carte della tua mano")
        if len(self.board) not in STREETS:
            raise CardError("Il board deve avere 0, 3, 4 o 5 carte")
        ensure_unique(list(self.hole) + list(self.board))
        if not 1 <= self.opponents <= 9:
            raise ValueError("Avversari: da 1 a 9")
        if self.style not in STYLES:
            raise ValueError(f"Profilo avversari sconosciuto: {self.style}")
        for name, v in (("piatto", self.pot), ("puntata", self.to_call)):
            if v is not None and v < 0:
                raise ValueError(f"Il {name} non può essere negativo")
        if self.big_blind <= 0:
            raise ValueError("La big blind deve essere > 0")


@dataclass
class Advice:
    action: str
    detail: str
    strength: str                     # "monster" | "strong" | "medium" | "draw" | "weak"
    street: str
    equity: float
    win: float
    tie: float
    margin95: float | None
    method: str
    hand_label: str
    fair_share: float
    reasons: list[str] = field(default_factory=list)
    required: float | None = None     # break-even equity for the call
    max_call_pot: float = 0.0         # largest profitable call, as a fraction of the pot
    bet_size: float | None = None     # suggested amount (bet / raise-to), when the pot is known
    outs: int | None = None
    p_next: float | None = None
    p_river: float | None = None
    percentile: float | None = None   # preflop only: 0 = best hand
    hand_class: str = ""
    clarity: float = 0.5              # 0 = marginal decision, 1 = clear-cut

    @property
    def title(self) -> str:
        return ACTIONS[self.action][0]

    @property
    def tone(self) -> str:
        return ACTIONS[self.action][1]

    @property
    def strength_label(self) -> str:
        return {"monster": "Mostruosa", "strong": "Forte", "medium": "Discreta", "draw": "Progetto",
                "weak": "Debole"}[self.strength]


def _fmt(x: float) -> str:
    s = f"{x:.1f}".rstrip("0").rstrip(".")
    return s.replace(".", ",")


def _pct(x: float) -> str:
    return f"{x * 100:.0f}%"


def opponent_range(sit: Situation):
    """Range assumed for each opponent still in the hand."""
    if sit.street == "preflop":
        return None  # any two cards: what the opponents hold is unknown yet
    frac = STYLES[sit.style]
    return top_range(frac, name=f"Avversario {STYLE_LABELS[sit.style].lower()}")


def compute_equity(sit: Situation, iterations: int = 20_000, seed: int | None = 7,
                   progress: ProgressFn | None = None, should_stop: StopFn | None = None) -> EquityResult:
    opp = opponent_range(sit)
    return calculate_equity(tuple(sit.hole), [opp] * sit.opponents, board=list(sit.board),
                            method="auto", iterations=iterations, seed=seed, exact_limit=250_000,
                            progress=progress, should_stop=should_stop)


def advise(sit: Situation, equity: EquityResult | None = None, iterations: int = 20_000,
           progress: ProgressFn | None = None, should_stop: StopFn | None = None) -> Advice:
    """Suggested action for ``sit`` (computes equity unless given)."""
    sit.validate()
    eq_res = equity or compute_equity(sit, iterations, progress=progress, should_stop=should_stop)
    hero = eq_res.hero
    fair = 1.0 / (sit.opponents + 1)
    if sit.board:
        cat = analyze(sit.hole, sit.board).category
        hand_label = CATEGORY_IT[cat]
    else:
        hand_label = "Coppia servita" if (sit.hole[0] >> 2) == (sit.hole[1] >> 2) else "Carte di mano"
    adv = Advice(action="check", detail="", strength="weak", street=sit.street, equity=hero.equity,
                 win=hero.win, tie=hero.tie, margin95=hero.margin95, method=eq_res.method,
                 hand_label=hand_label, fair_share=fair, hand_class=hand_to_class(*sit.hole))
    e = hero.equity
    adv.max_call_pot = e / (1 - e) if e < 1 else float("inf")
    if sit.pot is not None and sit.to_call:
        adv.required = sit.to_call / (sit.pot + sit.to_call)

    if sit.street == "preflop":
        _preflop(sit, adv)
    else:
        if sit.street in ("flop", "turn"):
            o = compute_outs(sit.hole, sit.board)
            adv.outs, adv.p_next, adv.p_river = o.count, o.p_next_card, o.p_by_river
            cats = set(o.out_categories.values())
            draws = []
            if HandCategory.FLUSH in cats and sum(1 for c in o.out_categories.values()
                                                  if c == HandCategory.FLUSH) >= 7:
                draws.append("progetto colore")
            if HandCategory.STRAIGHT in cats and sum(1 for c in o.out_categories.values()
                                                     if c == HandCategory.STRAIGHT) >= 4:
                draws.append("progetto scala")
            if draws:
                adv.hand_label += " + " + " e ".join(draws)
        _postflop(sit, adv)
    return adv


# ---------------------------------------------------------------- preflop
def _preflop(sit: Situation, adv: Advice) -> None:
    pct = hand_percentile(*sit.hole)
    adv.percentile = pct
    n = sit.opponents
    bb = sit.big_blind
    playable = 0.22 / (1 + 0.12 * (n - 1))
    if pct <= 0.035:
        adv.strength = "monster"
    elif pct <= 0.10:
        adv.strength = "strong"
    elif pct <= playable:
        adv.strength = "medium"
    elif pct <= 0.40:
        adv.strength = "draw"   # speculative: small pairs, suited connectors
    else:
        adv.strength = "weak"
    from .preflop import ORDER

    adv.reasons.append(f"{adv.hand_class}: n° {ORDER.index(adv.hand_class) + 1} su 169 mani di partenza "
                       f"(top {max(1, round(pct * 100))}%)")
    adv.reasons.append(f"Equity contro {n} mano/i casuali: {_pct(adv.equity)} (quota equa {_pct(adv.fair_share)})")

    to_call = sit.to_call
    raised = to_call is not None and to_call > bb * 1.01
    if not raised:
        open_size = 3 * bb if to_call is None or to_call > 0 else 3 * bb
        if adv.strength in ("monster", "strong", "medium"):
            adv.action = "raise"
            adv.bet_size = open_size
            adv.detail = f"Apri a {_fmt(open_size)} (3 BB, +1 BB per ogni limper)"
            adv.clarity = {"monster": 1.0, "strong": 0.85, "medium": 0.6}[adv.strength]
            if adv.strength == "monster":
                adv.reasons.append("Mano premium: se rilanciano, rilancia ancora (3-bet) o vai all-in")
        elif to_call == 0:
            adv.action = "check"
            adv.detail = "Sei in big blind: guarda il flop gratis"
            adv.clarity = 0.8
        elif adv.strength == "draw" and n >= 2 and to_call is not None:
            adv.action = "call"
            adv.detail = "Entra economico: buona mano da piatto multiway"
            adv.clarity = 0.35
        else:
            adv.action = "fold"
            adv.detail = "Mano troppo debole per entrare"
            adv.clarity = 0.6 if adv.strength == "draw" else 0.9
        if to_call is None and adv.action != "fold":
            adv.reasons.append("Se qualcuno ha già rilanciato, inserisci la puntata da pagare")
        return

    raise_bb = to_call / bb
    adv.reasons.append(f"Devi pagare {_fmt(raise_bb)} BB")
    if adv.required is not None:
        adv.reasons.append(f"Pot odds: ti serve {_pct(adv.required)} di equity")
    if adv.strength == "monster":
        if raise_bb >= 25:
            adv.action, adv.detail = "allin", "Mano premium contro un rilancio grande: vai all-in"
        else:
            adv.action = "raise"
            adv.bet_size = 3 * to_call
            adv.detail = f"3-bet: rilancia a circa {_fmt(3 * to_call)}"
        adv.clarity = 1.0
    elif adv.strength == "strong" and raise_bb <= 10:
        adv.action = "call"
        adv.detail = "Mano forte: chiama (con AK/QQ+ valuta il 3-bet)"
        adv.clarity = 0.7
    elif adv.strength == "medium" and raise_bb <= 3.5 and n <= 2:
        adv.action, adv.detail, adv.clarity = "call", "Chiama il rilancio piccolo e gioca il flop", 0.4
    elif adv.strength == "draw" and raise_bb <= 3 and adv.hand_class[0] == adv.hand_class[1]:
        adv.action, adv.detail, adv.clarity = "call", "Coppia bassa: chiama per cercare il tris (set mining)", 0.35
    else:
        adv.action, adv.detail = "fold", "Contro un rilancio questa mano non basta"
        adv.clarity = 0.8


# ---------------------------------------------------------------- postflop
def _postflop(sit: Situation, adv: Advice) -> None:
    n = sit.opponents
    e = adv.equity
    mon, strong, med = thresholds(n)
    drawing = sit.street != "river" and adv.outs is not None and (
        adv.outs >= 8 or (adv.p_river or 0) >= (0.30 if sit.street == "flop" else 0.17))
    if e >= mon:
        adv.strength = "monster"
    elif e >= strong:
        adv.strength = "strong"
    elif e >= med:
        adv.strength = "medium"
    elif drawing:
        adv.strength = "draw"
    else:
        adv.strength = "weak"

    vs = f"contro {n} avversari" if n > 1 else "contro 1 avversario"
    adv.reasons.append(f"Equity {_pct(e)} {vs} (quota equa {_pct(adv.fair_share)})")
    adv.reasons.append(f"Hai: {adv.hand_label}")
    if adv.outs:
        when = "al turn" if sit.street == "flop" else "al river"
        adv.reasons.append(f"{adv.outs} outs: {_pct(adv.p_next or 0)} {when}"
                           + (f", {_pct(adv.p_river or 0)} entro il river" if sit.street == "flop" else ""))

    pot = sit.pot
    to_call = sit.to_call or 0.0
    if to_call == 0:
        frac = {"monster": 0.75, "strong": 0.66, "medium": 0.33, "draw": 0.5}.get(adv.strength)
        if adv.strength in ("monster", "strong"):
            adv.action = "bet"
            adv.detail = f"Punta {_pct(frac)} del piatto per valore"
            adv.clarity = 0.9 if adv.strength == "monster" else 0.75
        elif adv.strength == "medium" and n == 1:
            adv.action = "bet"
            adv.detail = "Puntata piccola (1/3 del piatto) per valore e protezione"
            adv.clarity = 0.45
        elif adv.strength == "draw" and n == 1 and sit.street == "flop":
            adv.action = "bet"
            adv.detail = "Semi-bluff: punta metà piatto, hai molte carte buone"
            adv.clarity = 0.4
        else:
            adv.action = "check"
            adv.detail = {"medium": "Check: mano da showdown, controlla il piatto",
                          "draw": "Check: prendi la carta gratis se possibile",
                          "weak": "Check, e lascia se puntano forte"}.get(adv.strength, "Check")
            adv.clarity = 0.6
        if adv.action == "bet" and pot:
            adv.bet_size = round(pot * frac, 2)
            adv.detail += f" (≈ {_fmt(adv.bet_size)})"
        if adv.max_call_pot >= 2:
            adv.reasons.append("Se puntano, puoi chiamare qualsiasi puntata normale")
        else:
            adv.reasons.append(f"Se puntano, chiama fino al {_pct(adv.max_call_pot)} del piatto")
        return

    # facing a bet
    req = adv.required
    if req is None:
        req = 0.4  # bet size unknown in relation to the pot: assume ~2/3 pot
        adv.reasons.append("Piatto non indicato: considero una puntata di circa 2/3 del piatto")
    else:
        adv.reasons.append(f"Pot odds: ti serve {_pct(req)} di equity, ne hai {_pct(e)}")
    edge = e - req
    if adv.strength == "monster" or (adv.strength == "strong" and n == 1 and e >= 0.75):
        adv.action = "raise"
        adv.bet_size = round(3 * to_call, 2)
        adv.detail = f"Rilancia a circa {_fmt(adv.bet_size)} (3× la puntata)"
        adv.clarity = 0.9
    elif edge >= 0.02:
        adv.action = "call"
        adv.detail = "Chiama: l'equity supera il prezzo da pagare"
        adv.clarity = min(1.0, 0.4 + edge * 3)
    elif adv.strength == "draw" and e >= req * 0.75:
        adv.action = "call"
        adv.detail = "Chiama per le implied odds: se chiudi il progetto vinci un piatto grande"
        adv.clarity = 0.3
    else:
        adv.action = "fold"
        adv.detail = "Lascia: il prezzo è troppo alto per la tua equity"
        adv.clarity = min(1.0, 0.4 + (-edge) * 3)
