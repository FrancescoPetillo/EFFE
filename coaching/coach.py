"""Personal coaching: insights derived from the user's own stored data.

An insight is produced only when the data supports it (minimum sample sizes
are stated in each rule); otherwise the coach says that data is insufficient.
"""

from __future__ import annotations

from dataclasses import dataclass

from analytics.study_stats import StudyLog
from study.reference import ERROR_LABELS

MIN_DECISIONS = 8          # sample needed before judging a position / street
MIN_ERRORS = 3             # occurrences before an error is called recurring
STREETS = {0: "Preflop", 1: "Flop", 2: "Turn", 3: "River"}

ERROR_ADVICE = {
    "overfold": ("Foldi mani che il riferimento continua.", "Confronta le pot odds con l'equity richiesta prima "
                 "di foldare: molte difese sono profittevoli anche con mani medie.", "equity_range",
                 ["bb_vs_btn", "river_bluffcatch"]),
    "overcall": ("Chiami con mani che il riferimento folda.", "Contro puntate grandi serve più equity: controlla "
                 "equity richiesta e range che punta.", "sizing", ["river_bluffcatch", "allin"]),
    "passive": ("Chiami dove il riferimento rilancia.", "Con le mani più forti e con i migliori blocker il "
                "rilancio guadagna di più del call.", "blockers", ["check_raise", "bb_vs_btn"]),
    "missed_bet": ("Fai check dove il riferimento punta.", "Rivedi quando il tuo range ha vantaggio sul board e "
                   "quali mani peggiori chiamano.", "value", ["cbet", "value_bet"]),
    "overaggressive": ("Punti o rilanci dove il riferimento è passivo.", "Senza vantaggio di range o di nuts il "
                       "check protegge il tuo range.", "check", ["cbet", "threebet_ip"]),
    "spew": ("Aggressione con mani da fold.", "Scegli i bluff tra le mani con poco valore allo showdown e buoni "
             "blocker.", "bluff", ["check_raise"]),
    "sizing": ("La dimensione scelta è lontana da quella del riferimento.", "Collega la dimensione alla forma del "
               "range: polarizzato grande, lineare piccolo.", "sizing", ["cbet", "value_bet"]),
}


@dataclass
class Insight:
    title: str
    evidence: str               # the numbers behind it
    advice: str
    concept: str | None = None  # key in coaching.concepts.CONCEPTS
    drills: list[str] | None = None
    severity: int = 1           # 1 info, 2 attention, 3 priority


def build_insights(log: StudyLog) -> list[Insight]:
    s = log.summary()
    out: list[Insight] = []
    o = s.overall
    if o.graded < MIN_DECISIONS:
        return [Insight("Dati insufficienti",
                        f"{o.graded} decisioni valutate su {o.total} registrate (ne servono almeno {MIN_DECISIONS}).",
                        "Gioca alcune mani nel Trainer o completa qualche Drill: il coach usa solo i tuoi dati "
                        "reali e non formula giudizi senza un campione minimo.", drills=["bb_vs_btn", "cbet"])]
    for tag, n in s.error_tags.most_common():
        if n < MIN_ERRORS or tag not in ERROR_ADVICE:
            continue
        what, advice, concept, drills = ERROR_ADVICE[tag]
        spots = [sp for (t, sp), k in s.error_spots.most_common() if t == tag][:2]
        out.append(Insight(f"Errore ricorrente: {ERROR_LABELS.get(tag, tag)}",
                           f"{n} volte su {o.graded} decisioni valutate ({n / o.graded:.0%})"
                           + (f"; spot più frequenti: {', '.join(spots)}" if spots else "") + f". {what}",
                           advice, concept, drills, 3 if n / o.graded >= 0.15 else 2))
    pos = [(p, b) for p, b in s.by_position.items() if b.graded >= MIN_DECISIONS]
    if len(pos) >= 2:
        worst = min(pos, key=lambda x: x[1].accuracy)
        best = max(pos, key=lambda x: x[1].accuracy)
        if best[1].accuracy - worst[1].accuracy >= 0.10:
            out.append(Insight(f"Posizione più debole: {worst[0]}",
                               f"Accuratezza {worst[1].accuracy:.0%} su {worst[1].graded} decisioni, contro "
                               f"{best[1].accuracy:.0%} da {best[0]} ({best[1].graded} decisioni).",
                               "Allena gli spot giocati da questa posizione e rivedi i range di riferimento "
                               "nel Range Builder.", "position",
                               ["bb_vs_btn"] if worst[0] in ("BB", "SB") else ["cbet"], 2))
    st = [(k, b) for k, b in s.by_street.items() if b.graded >= MIN_DECISIONS]
    if len(st) >= 2:
        worst = min(st, key=lambda x: x[1].accuracy)
        best = max(st, key=lambda x: x[1].accuracy)
        if best[1].accuracy - worst[1].accuracy >= 0.10:
            drills = {0: ["bb_vs_btn", "short_stack"], 1: ["cbet", "check_raise"], 2: ["cbet"],
                      3: ["river_bluffcatch", "value_bet"]}[worst[0]]
            out.append(Insight(f"Street più debole: {STREETS.get(worst[0], worst[0])}",
                               f"Accuratezza {worst[1].accuracy:.0%} su {worst[1].graded} decisioni, contro "
                               f"{best[1].accuracy:.0%} al {STREETS.get(best[0], best[0]).lower()}.",
                               "Concentra i prossimi esercizi su questa street.", None, drills, 2))
    if o.ev_n >= MIN_DECISIONS:
        out.append(Insight("EV perso rispetto al riferimento",
                           f"{o.ev_loss_bb:.1f} BB in {o.ev_n} decisioni con EV disponibile "
                           f"({o.ev_loss_bb / o.ev_n:.2f} BB per decisione).",
                           "Il valore dipende dai range assegnati: usalo per confrontare periodi diversi, non "
                           "come misura assoluta.", severity=1))
    days = sorted(s.by_day.items())
    if len(days) >= 2:
        half = len(days) // 2
        def acc(chunk):
            g = sum(b.graded for _d, b in chunk)
            return (sum(b.correct + b.acceptable for _d, b in chunk) / g, g) if g else (None, 0)
        a1, n1 = acc(days[:half])
        a2, n2 = acc(days[half:])
        if a1 is not None and a2 is not None and min(n1, n2) >= MIN_DECISIONS:
            trend = "in crescita" if a2 > a1 + 0.02 else "in calo" if a2 < a1 - 0.02 else "stabile"
            out.append(Insight(f"Andamento: {trend}",
                               f"Accuratezza {a1:.0%} nei primi {half} giorni di studio ({n1} decisioni), "
                               f"{a2:.0%} nei successivi ({n2} decisioni).",
                               "Continua con sessioni brevi e regolari; ripeti gli esercizi sbagliati.", severity=1))
    if not out:
        out.append(Insight("Nessun punto debole evidente",
                           f"Accuratezza {o.accuracy:.0%} su {o.graded} decisioni valutate, nessun errore "
                           f"ripetuto almeno {MIN_ERRORS} volte.",
                           "Alza il livello dei Drill o cambia profilo avversario nel Trainer."))
    out.sort(key=lambda i: -i.severity)
    return out


def study_plan(log: StudyLog, drills=None) -> list[dict]:
    """Next exercises, ordered: open errors first, then drills linked to insights, then untouched drills."""
    from drills import DRILLS

    plan: list[dict] = []
    seen: set[str] = set()
    progress = drills.all_progress() if drills is not None else {}
    for key, p in progress.items():
        if p.open_errors:
            plan.append({"drill": key, "title": DRILLS[key].title,
                         "reason": f"{p.open_errors} esercizi sbagliati da ripetere", "action": "retry"})
            seen.add(key)
    for ins in build_insights(log):
        for key in ins.drills or []:
            if key in DRILLS and key not in seen:
                plan.append({"drill": key, "title": DRILLS[key].title, "reason": ins.title, "action": "practice"})
                seen.add(key)
    for key, p in progress.items():
        if key not in seen and p.attempts == 0:
            plan.append({"drill": key, "title": DRILLS[key].title, "reason": "mai provato", "action": "practice"})
            seen.add(key)
    return plan[:8]
