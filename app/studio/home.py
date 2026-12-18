"""Home dashboard: the nine modules, trainer and analyzer statistics, progress, activity, quick actions."""

from __future__ import annotations

from datetime import datetime, timedelta

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QFrame, QGridLayout, QLabel

from analytics.study_stats import MODULE_LABELS, format_duration

from . import icons, theme as T
from .widgets import BarChart, BasePage, Panel, Ring, Stat, btn, clear_layout, hbox, lbl, pct, vbox

MODULES = [  # column by column, as in the reference layout
    [("study", "Study", "Costruisci e analizza qualsiasi spot"),
     ("solutions", "Custom Solutions", "Alberi, range e CFR sul tuo spot"),
     ("reports", "Custom Reports", "Report su mani, sessioni e range")],
    [("trainer", "Trainer", "Gioca mani contro profili configurati"),
     ("ranges", "Range Builder", "Matrice 13×13, pesi e confronto"),
     ("drills", "Drills", "Esercizi mirati con progressione")],
    [("uploads", "Uploads", "Importa mani da testo, CSV, JSON, immagini"),
     ("hands", "Hands", "Archivio, filtri e replayer")],
]
MODULES[2].append(("coaching", "Coaching", "Spiegazioni e piano di studio dai tuoi dati"))


class ModuleCard(QFrame):
    clicked = Signal(str)

    def __init__(self, key: str, title: str, text: str) -> None:
        super().__init__()
        self.key = key
        self.setObjectName("ModuleCard")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAccessibleName(title)
        ic = QLabel()
        ic.setPixmap(icons.pixmap(key, T.MODULE_COLORS[key], 22))
        ic.setFixedSize(38, 38)
        ic.setAlignment(Qt.AlignmentFlag.AlignCenter)
        ic.setStyleSheet(f"background: {T.SURFACE3}; border-radius: 10px;")
        self.metric_lbl = lbl("", "tiny")
        name = lbl(title, "h2")
        self.setLayout(hbox(ic, (vbox(hbox(name, None, self.metric_lbl), lbl(text, "muted"), spacing=1), 1),
                            spacing=12, margins=(14, 10, 14, 10)))
        self.setMinimumHeight(62)

    def mouseReleaseEvent(self, e) -> None:  # noqa: N802
        if e.button() == Qt.MouseButton.LeftButton and self.rect().contains(e.position().toPoint()):
            self.clicked.emit(self.key)


class HomePage(BasePage):
    module = ""
    title = "Home"
    subtitle = "Studio, simulazione e revisione di mani concluse · tutto in locale"

    def __init__(self, ctx) -> None:
        super().__init__(ctx)
        self.root.setSpacing(10)
        grid = QGridLayout()
        grid.setSpacing(10)
        self.cards: dict[str, ModuleCard] = {}
        for col, column in enumerate(MODULES):
            for row, (key, title, text) in enumerate(column):
                card = ModuleCard(key, title, text)
                card.clicked.connect(lambda k: self.ctx.go(k))
                self.cards[key] = card
                grid.addWidget(card, row, col)
            grid.setColumnStretch(col, 1)
        self.root.addLayout(grid)

        # ---- statistics row
        self.trainer = Panel("Trainer Statistics")
        self.t_ring = Ring(66, T.GREEN)
        self.t_stats = [Stat("Decisioni"), Stat("Punteggio medio"), Stat("EV perso")]
        self.t_note = lbl("", "tiny", wrap=True)
        self.trainer.add(hbox(self.t_ring, (hbox(*self.t_stats, spacing=6), 1), spacing=12))
        self.trainer.add(self.t_note)

        self.analyzer = Panel("Analyzer Statistics")
        self.a_ring = Ring(66, T.ACCENT)
        self.a_stats = [Stat("Mani analizzate"), Stat("Decisioni riviste"), Stat("Errori")]
        self.a_note = lbl("", "tiny", wrap=True)
        self.analyzer.add(hbox(self.a_ring, (hbox(*self.a_stats, spacing=6), 1), spacing=12))
        self.analyzer.add(self.a_note)

        self.progress_panel = Panel("Progress Overview")
        self.p_chart = BarChart(15)
        self.p_note = lbl("", "tiny", wrap=True)
        self.progress_panel.add(self.p_chart)
        self.progress_panel.add(self.p_note)
        self.progress_panel.body.addStretch(1)
        self.root.addLayout(hbox((self.trainer, 4), (self.analyzer, 4), (self.progress_panel, 3), spacing=10))

        # ---- activity + quick actions
        self.activity = Panel("Recent Activity")
        self.activity_box = vbox(spacing=3)
        self.activity.add(self.activity_box)
        self.activity.body.addStretch(1)
        self.quick = Panel("Quick Actions")
        self.resume = btn("Riprendi gli errori dei drill", lambda: self.ctx.go("drills", {"retry": True}), "ghost",
                          icon_name="drills")
        actions = [
            btn("Nuova mano di allenamento", lambda: self.ctx.go("trainer", {"start": True}), "primary", icon_name="play"),
            btn("Nuovo scenario di studio", lambda: self.ctx.go("study", {"new": True}), "ghost", icon_name="study"),
            btn("Importa mani", lambda: self.ctx.go("uploads"), "ghost", icon_name="uploads"),
            self.resume,
            btn("Report dell'archivio", lambda: self.ctx.go("reports", {"all": True}), "ghost", icon_name="reports"),
            btn("Piano di studio", lambda: self.ctx.go("coaching"), "ghost", icon_name="coaching"),
        ]
        g = QGridLayout()
        g.setSpacing(6)
        for i, b in enumerate(actions):
            g.addWidget(b, i // 2, i % 2)
        self.quick.add(g)
        self.time_lbl = lbl("", "tiny", wrap=True)
        self.quick.add(self.time_lbl)
        self.quick.body.addStretch(1)
        self.root.addLayout(hbox((self.activity, 5), (self.quick, 6), spacing=10), 1)
        ctx.data_changed.connect(lambda: self.isVisible() and self.refresh())

    def refresh(self) -> None:
        log = self.ctx.log
        c = log.counters()
        tr = log.summary("trainer").overall
        self.t_ring.set(tr.accuracy)
        self.t_stats[0].set(str(tr.total), hint=f"{tr.graded} valutate")
        self.t_stats[1].set("—" if tr.score is None else f"{tr.score:.0f}/100")
        self.t_stats[2].set("—" if not tr.ev_n else f"{tr.ev_loss_bb:.1f} BB", hint=f"su {tr.ev_n} decisioni con EV")
        self.t_note.setText("Anello: decisioni corrette o accettabili sul totale delle valutate, rispetto al "
                            "riferimento EFFE (range indicativi, modello a una street, equilibrio approssimato). "
                            "Non è un punteggio GTO." if tr.graded else
                            "Nessuna mano giocata nel Trainer: le statistiche compaiono dopo la prima revisione.")
        rv = log.summary("review").overall
        self.a_ring.set(rv.accuracy)
        self.a_stats[0].set(str(c["hands_analysed"]), hint=f"su {c['hands']} in archivio")
        self.a_stats[1].set(str(rv.total), hint=f"{rv.ungraded} senza riferimento")
        self.a_stats[2].set(str(rv.errors), tone="warn" if rv.errors else None,
                            hint=f"{len(log.recurring_errors(2, 'review'))} schemi ricorrenti")
        self.a_note.setText("Mani importate o inserite e analizzate in Hands. Anello: accuratezza sulle decisioni "
                            "valutate." if rv.total else
                            "Nessuna mano analizzata: importa una mano in Uploads e premi «Analizza» in Hands.")
        # progress: accuracy by street + drill completion
        allb = log.summary()
        rows = []
        for st, name in enumerate(("Preflop", "Flop", "Turn", "River")):
            b = allb.by_street.get(st)
            if b and b.graded:
                rows.append((name, b.accuracy, f"{b.accuracy:.0%} · {b.graded}", T.ACCENT))
        prog = self.ctx.drills.all_progress()
        done = sum(p.completion for p in prog.values()) / len(prog)
        rows.append(("Drill completati", done, f"{done:.0%}", T.PINK))
        self.p_chart.set_rows(rows, 1.0)
        week = (datetime.now() - timedelta(days=7)).isoformat(sep=" ", timespec="seconds")
        self.p_note.setText(f"Accuratezza per street su tutte le decisioni valutate ({allb.overall.graded}). "
                            f"Ultimi 7 giorni: {log.summary(since=week).overall.total} decisioni.")
        # cards
        metrics = {"study": f"{c['scenarios']} scenari", "solutions": f"{c['solutions']} soluzioni",
                   "hands": f"{c['hands']} mani", "ranges": f"{c['ranges']} salvati",
                   "trainer": f"{tr.total} decisioni",
                   "drills": f"{sum(p.attempts for p in prog.values())} risposte"}
        for key, card in self.cards.items():
            card.metric_lbl.setText(metrics.get(key, ""))
        open_errors = sum(p.open_errors for p in prog.values())
        self.resume.setEnabled(open_errors > 0)
        self.resume.setText(f"Ripeti gli errori dei drill ({open_errors})" if open_errors else
                            "Nessun errore da ripetere")
        # activity
        clear_layout(self.activity_box)
        items = log.recent_activity(6)
        if not items:
            self.activity_box.addWidget(lbl("Ancora nessuna attività registrata.", "muted"))
        for a in items:
            mod = MODULE_LABELS.get(a["module"], a["module"])
            dot = QLabel()
            dot.setFixedSize(8, 8)
            dot.setStyleSheet(f"background: {T.MODULE_COLORS.get(a['module'], T.TEXT2)}; border-radius: 4px;")
            self.activity_box.addLayout(hbox(dot, lbl(f"{mod} · {a['title'] or a['kind']}"), None,
                                             lbl(a["at"][5:16], "tiny"), spacing=8))
        secs = log.study_seconds()
        total = sum(secs.values())
        top = sorted(secs.items(), key=lambda kv: -kv[1])[:3]
        self.time_lbl.setText("Tempo di studio registrato: " + format_duration(total) + (
            " (" + ", ".join(f"{MODULE_LABELS.get(k, k)} {format_duration(v)}" for k, v in top) + ")" if top else "")
            + ". Conta il tempo con una pagina di modulo aperta.")
