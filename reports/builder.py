"""Report model and builder.

Every line of a report carries a **status**:

* ``verified`` – counted or computed exactly from recorded data (hands,
  actions, results, exact enumerations);
* ``estimate`` – depends on a model: Monte Carlo equity, indicative ranges,
  the one-street heuristic, an approximate equilibrium;
* ``missing`` – the data needed is not in the selection; the report says what
  is missing instead of filling the gap.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import datetime

from analytics.reports import hand_type
from core import range_presets as charts
from core.ranges import Range, RangeError
from hands.store import HandQuery, HandStore, StoredHand
from study.reference import ERROR_LABELS, GRADE_LABELS, KIND_LABELS
from study.review import reviews_from
from table.actions import ActionType, Street

STATUS_LABELS = {"verified": "Verificato", "estimate": "Stima", "missing": "Dato mancante"}
SMALL_SAMPLE = 20
STREETS = ("Preflop", "Flop", "Turn", "River")


@dataclass
class Item:
    label: str
    value: str
    status: str = "verified"
    note: str = ""


@dataclass
class Section:
    title: str
    items: list[Item] = field(default_factory=list)
    table: tuple[list[str], list[list[str]]] | None = None
    table_status: str = "verified"
    chart: dict | None = None          # {"type": "bar"|"line", "labels": [...], "values": [...], "title": str}
    note: str = ""

    def add(self, label: str, value: str, status: str = "verified", note: str = "") -> None:
        self.items.append(Item(label, value, status, note))


@dataclass
class ReportScope:
    """What the report covers (all optional filters are combined)."""

    title: str = "Report"
    hand_id: int | None = None
    hand_ids: list[int] | None = None
    position: str | None = None
    street: int | None = None
    range_text: str | None = None
    player: str | None = None
    session_tag: str | None = None
    date_from: str | None = None
    date_to: str | None = None

    def query(self) -> HandQuery:
        ids = [self.hand_id] if self.hand_id is not None else self.hand_ids
        return HandQuery(position=self.position or None, street=self.street, hand=self.range_text or None,
                         opponent=self.player or None, session_tag=self.session_tag or None,
                         date_from=self.date_from or None, date_to=self.date_to or None, ids=ids)

    def describe(self) -> list[str]:
        out = []
        if self.hand_id is not None:
            out.append(f"Mano #{self.hand_id}")
        if self.hand_ids is not None:
            out.append(f"Insieme di {len(self.hand_ids)} mani")
        if self.position:
            out.append(f"Posizione {self.position}")
        if self.street is not None:
            out.append(f"Mani arrivate almeno al {STREETS[self.street].lower()}")
        if self.range_text:
            out.append(f"Range {self.range_text}")
        if self.player:
            out.append(f"Giocatore {self.player}")
        if self.session_tag:
            out.append(f"Sessione {self.session_tag}")
        if self.date_from or self.date_to:
            out.append(f"Periodo {self.date_from or '…'} → {self.date_to or '…'}")
        return out or ["Tutte le mani in archivio"]


@dataclass
class Report:
    title: str
    created_at: str
    scope: list[str]
    hands: int
    sections: list[Section] = field(default_factory=list)

    def counts(self) -> dict[str, int]:
        c = Counter()
        for s in self.sections:
            for i in s.items:
                c[i.status] += 1
            if s.table:
                c[s.table_status] += 1
        return dict(c)


def _pct(n: float, d: float) -> str:
    return f"{n / d:.0%}" if d else "—"


def _sample_note(n: int) -> str:
    return f"campione piccolo ({n})" if 0 < n < SMALL_SAMPLE else ""


def _player_stats(hands: list[StoredHand]) -> dict[str, dict]:
    """Per player name: hands seen, VPIP, PFR, postflop bets/raises/calls, showdowns."""
    out: dict[str, dict] = defaultdict(lambda: Counter())
    for h in hands:
        eng = h.record.engine()
        names = [s.name for s in h.record.config.seats]
        vpip, pfr = set(), set()
        for a in eng.actions:
            if a.type.is_post:
                continue
            st = out[names[a.seat]]
            if a.street == Street.PREFLOP:
                if a.type in (ActionType.CALL, ActionType.BET, ActionType.RAISE):
                    vpip.add(a.seat)
                if a.type.is_aggressive:
                    pfr.add(a.seat)
            else:
                if a.type.is_aggressive:
                    st["post_aggr"] += 1
                elif a.type == ActionType.CALL:
                    st["post_call"] += 1
                elif a.type == ActionType.FOLD:
                    st["post_fold"] += 1
        for i, name in enumerate(names):
            if h.record.config.seats[i].sitting_out:
                continue
            st = out[name]
            st["hands"] += 1
            st["vpip"] += i in vpip
            st["pfr"] += i in pfr
            if eng.reached_showdown and not eng.players[i].folded:
                st["showdown"] += 1
    return out


def build_report(store: HandStore, scope: ReportScope, log=None) -> Report:
    hands = store.query(scope.query())
    rep = Report(scope.title, datetime.now().isoformat(sep=" ", timespec="minutes"), scope.describe(), len(hands))
    if not hands:
        s = Section("Selezione vuota")
        s.add("Mani", "0", "missing", "Nessuna mano in archivio corrisponde ai filtri scelti.")
        rep.sections.append(s)
        return rep
    hero_name = hands[0].record.config.seats[hands[0].record.config.hero_seat].name

    # ---- 1. summary
    s = Section("Sintesi")
    known = [h for h in hands if h.result_bb is not None]
    s.add("Mani nella selezione", str(len(hands)))
    s.add("Mani con risultato registrato", f"{len(known)} su {len(hands)}",
          "verified" if len(known) == len(hands) else "missing" if not known else "verified",
          "" if len(known) == len(hands) else f"{len(hands) - len(known)} mani senza risultato: escluse dai totali")
    if known:
        net = sum(h.result_bb for h in known)
        s.add("Risultato netto", f"{net:+.1f} BB", note=_sample_note(len(known)))
        s.add("BB/100", f"{net / len(known) * 100:+.1f}", note=_sample_note(len(known)) or "somma dei risultati registrati")
        s.add("Mani vinte", f"{sum(h.result_bb > 0 for h in known)} ({_pct(sum(h.result_bb > 0 for h in known), len(known))})")
    else:
        s.add("Risultato netto", "—", "missing", "Nessuna mano della selezione ha un risultato determinabile.")
    src = Counter(h.record.source for h in hands)
    s.add("Origine", ", ".join(f"{n} {k}" for k, n in src.items()))
    rep.sections.append(s)

    # ---- 2. hand distribution
    s = Section("Distribuzione delle mani")
    with_cards = [h for h in hands if h.hero_class]
    if with_cards:
        types = Counter(hand_type(h.hero_class) for h in with_cards)
        classes = Counter(h.hero_class for h in with_cards)
        s.table = (["Tipo di mano", "Mani", "Quota"],
                   [[t, str(n), _pct(n, len(with_cards))] for t, n in types.most_common()])
        s.chart = {"type": "bar", "title": "Mani per tipo", "labels": [t for t, _ in types.most_common()],
                   "values": [n for _, n in types.most_common()]}
        s.add("Classi di mano diverse", str(len(classes)))
        s.add("Più frequenti", ", ".join(f"{k} ×{n}" for k, n in classes.most_common(6)))
        pos = Counter(h.hero_position for h in hands)
        s.add("Per posizione", ", ".join(f"{k} {n}" for k, n in pos.most_common()))
    if len(with_cards) < len(hands):
        s.add("Mani senza carte dell'hero", str(len(hands) - len(with_cards)), "missing",
              "Escluse dalla distribuzione e dall'analisi strategica.")
    rep.sections.append(s)

    # ---- 3. action frequencies
    s = Section("Frequenze di azione")
    stats = _player_stats(hands)
    me = stats.get(hero_name, Counter())
    if me["hands"]:
        s.add("VPIP (mani giocate volontariamente)", _pct(me["vpip"], me["hands"]), note=_sample_note(me["hands"]))
        s.add("PFR (rilancio preflop)", _pct(me["pfr"], me["hands"]), note=_sample_note(me["hands"]))
    by_street: dict[int, Counter] = defaultdict(Counter)
    sizes: dict[int, list[float]] = defaultdict(list)
    for h in hands:
        seat = h.record.config.hero_seat
        for a in h.record.engine().actions:
            if a.seat != seat or a.type.is_post:
                continue
            by_street[int(a.street)][a.label if a.type.is_aggressive else a.type.value] += 1
            if a.type.is_aggressive and a.pct_pot is not None and a.street != Street.PREFLOP:
                sizes[int(a.street)].append(a.pct_pot)
    rows = []
    for st in sorted(by_street):
        tot = sum(by_street[st].values())
        for act, n in by_street[st].most_common():
            rows.append([STREETS[min(st, 3)], act, str(n), _pct(n, tot)])
    s.table = (["Street", "Azione dell'hero", "Volte", "Quota nella street"], rows)
    rep.sections.append(s)

    # ---- 4. bet sizing
    s = Section("Bet sizing")
    if any(sizes.values()):
        rows = []
        for st in sorted(sizes):
            v = sorted(sizes[st])
            small = sum(x < 0.4 for x in v)
            mid = sum(0.4 <= x < 0.8 for x in v)
            big = sum(x >= 0.8 for x in v)
            rows.append([STREETS[st], str(len(v)), f"{sum(v) / len(v):.0%}", f"{v[len(v) // 2]:.0%}",
                         str(small), str(mid), str(big)])
        s.table = (["Street", "Puntate", "Media (% piatto)", "Mediana", "< 40%", "40–80%", "≥ 80%"], rows)
    else:
        s.add("Puntate postflop dell'hero", "0", "missing", "Nessuna puntata o rilancio postflop nella selezione.")
    rep.sections.append(s)

    # ---- 5. strategic analysis (EV of alternatives, errors)
    s = Section("EV delle alternative ed errori")
    analysed = [h for h in hands if h.analysis]
    reviews = [(h, r) for h in analysed for r in reviews_from(h.analysis)]
    if not analysed:
        s.add("Mani analizzate", f"0 su {len(hands)}", "missing",
              "Apri le mani in Hands e premi «Analizza» (o usa «Analizza la selezione» in questa pagina).")
    else:
        s.add("Mani analizzate", f"{len(analysed)} su {len(hands)}",
              "verified" if len(analysed) == len(hands) else "missing",
              "" if len(analysed) == len(hands) else "Le altre non hanno un'analisi salvata.")
        graded = [r for _h, r in reviews if r.graded]
        s.add("Decisioni dell'hero", str(len(reviews)))
        s.add("Decisioni valutate", f"{len(graded)} ({len(reviews) - len(graded)} senza riferimento affidabile)")
        if graded:
            good = sum(r.grade in ("correct", "acceptable") for r in graded)
            s.add("Coerenti con il riferimento", f"{good} ({_pct(good, len(graded))})", "estimate",
                  "riferimento: range indicativi, modello a una street, equilibrio approssimato o equity")
            ev = [r.ev_loss_bb for r in graded if r.ev_loss_bb is not None]
            if ev:
                s.add("EV perso rispetto all'azione migliore", f"{sum(ev):.2f} BB in {len(ev)} decisioni", "estimate",
                      "vale per i range assegnati; le decisioni preflop da chart non hanno EV")
            kinds = Counter(r.kind for _h, r in reviews)
            s.add("Tipo di riferimento usato", ", ".join(f"{KIND_LABELS[k]}: {n}" for k, n in kinds.most_common()))
            errs = sorted(((h, r) for h, r in reviews if r.is_error),
                          key=lambda hr: -(hr[1].ev_loss_bb or 0))
            s.table = (["Mano", "Street", "Spot", "Scelta", "Riferimento", "Giudizio", "EV perso (BB)", "Tipo errore"],
                       [[f"#{h.id} {h.hero_class}", STREETS[min(r.street, 3)], r.spot, r.chosen_label, r.best_label,
                         GRADE_LABELS[r.grade], "—" if r.ev_loss_bb is None else f"{r.ev_loss_bb:.2f}",
                         ERROR_LABELS.get(r.error_tag, "")] for h, r in errs[:25]])
            s.table_status = "estimate"
            tags = Counter(r.error_tag for _h, r in errs if r.error_tag)
            if tags:
                s.chart = {"type": "bar", "title": "Errori per tipo",
                           "labels": [ERROR_LABELS.get(t, t) for t, _ in tags.most_common()],
                           "values": [n for _, n in tags.most_common()]}
    rep.sections.append(s)

    # ---- 6. range analysis & strategy comparison
    s = Section("Analisi dei range e confronto tra strategie")
    opens: dict[str, list[int]] = defaultdict(lambda: [0, 0])          # position -> [opportunities, opens]
    played: dict[str, Range] = {}
    for h in hands:
        cfg = h.record.config
        seat = cfg.hero_seat
        first_in = True
        for a in h.record.engine().actions:
            if a.type.is_post or a.street != Street.PREFLOP:
                continue
            if a.seat == seat:
                if first_in and cfg.hero_position != "BB":
                    opens[cfg.hero_position][0] += 1
                    if a.type.is_aggressive:
                        opens[cfg.hero_position][1] += 1
                        if h.hero_class:
                            played.setdefault(cfg.hero_position, Range()).set(h.hero_class, 1.0)
                break
            if a.type != ActionType.FOLD:
                first_in = False
    rows = []
    for pos, (opp, n) in sorted(opens.items()):
        try:
            chart = charts.open_range(pos, 6)
            ref = f"{chart.coverage():.0%}"
            outside = [hc for hc, _w in played.get(pos, Range()).items() if chart.weight(hc) == 0]
        except (RangeError, KeyError):
            ref, outside = "—", []
        rows.append([pos, str(opp), str(n), _pct(n, opp), ref, ", ".join(outside[:8]) or "—"])
    if rows:
        s.table = (["Posizione", "Occasioni first-in", "Open", "Frequenza", "Range indicativo (6-max)",
                    "Open fuori dal range indicativo"], rows)
        s.table_status = "estimate"
        s.note = ("La frequenza osservata è un conteggio verificato; il confronto usa i range indicativi EFFE "
                  "(non un solver) ed è significativo solo con molte occasioni per posizione.")
    else:
        s.add("Occasioni di apertura first-in", "0", "missing", "Nessuna mano in cui l'hero poteva aprire per primo.")
    if scope.range_text:
        try:
            r = Range.parse(scope.range_text)
            inside = sum(1 for h in with_cards if r.weight(h.hero_class) > 0)
            s.add("Range selezionato", f"{r.coverage():.1%} delle mani ({r.combo_count():.0f} combo)")
            s.add("Mani della selezione nel range", f"{inside} su {len(with_cards)}")
        except RangeError as exc:
            s.add("Range selezionato", scope.range_text, "missing", f"Notazione non valida: {exc}")
    rep.sections.append(s)

    # ---- 7. opponents
    s = Section("Tendenze degli avversari")
    rows = []
    for name, st in sorted(stats.items(), key=lambda kv: -kv[1]["hands"]):
        if name == hero_name or not st["hands"]:
            continue
        if scope.player and scope.player.lower() not in name.lower():
            continue
        agg = st["post_aggr"]
        passive = st["post_call"]
        rows.append([name, str(st["hands"]), _pct(st["vpip"], st["hands"]), _pct(st["pfr"], st["hands"]),
                     f"{agg / passive:.1f}" if passive else ("∞" if agg else "—"), str(st["showdown"]),
                     "campione piccolo" if st["hands"] < SMALL_SAMPLE else ""])
    if rows:
        s.table = (["Giocatore", "Mani", "VPIP", "PFR", "Aggressività postflop (bet+raise / call)", "Showdown",
                    "Affidabilità"], rows[:30])
        s.note = "Conteggi verificati sulle mani in archivio. Con meno di 20 mani le percentuali sono solo indicative."
    else:
        s.add("Avversari", "—", "missing", "Nessun avversario con mani registrate nella selezione.")
    rep.sections.append(s)

    # ---- 8. performance over time
    s = Section("Evoluzione delle performance")
    dated = sorted(known, key=lambda h: h.record.played_at)
    if len(dated) >= 2:
        cum, acc = [], 0.0
        for h in dated:
            acc += h.result_bb
            cum.append(round(acc, 2))
        s.chart = {"type": "line", "title": "Risultato cumulativo (BB)", "labels": [str(i + 1) for i in range(len(cum))],
                   "values": cum}
        days: dict[str, list[float]] = defaultdict(list)
        for h in dated:
            days[h.record.played_at[:10]].append(h.result_bb)
        s.table = (["Giorno", "Mani", "Risultato (BB)"],
                   [[d, str(len(v)), f"{sum(v):+.1f}"] for d, v in sorted(days.items())][-30:])
    else:
        s.add("Andamento dei risultati", "—", "missing", "Servono almeno due mani con risultato registrato.")
    if reviews:
        per_day: dict[str, list[bool]] = defaultdict(list)
        for h, r in reviews:
            if r.graded:
                per_day[h.record.played_at[:10]].append(r.grade in ("correct", "acceptable"))
        if per_day:
            s.add("Accuratezza per giorno", ", ".join(f"{d}: {_pct(sum(v), len(v))} ({len(v)})"
                                                      for d, v in sorted(per_day.items())[-8:]), "estimate")
    rep.sections.append(s)
    return rep
