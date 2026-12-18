"""Trainer: play simulated hands against configured opponent profiles, then review every decision."""

from __future__ import annotations

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QComboBox, QDoubleSpinBox, QSpinBox, QStackedWidget, QWidget

from study.options import action_choices
from table.positions import position_names
from trainer import PROFILES, TrainerConfig, TrainerSession

from . import theme as T
from .widgets import (error_advice, ActionBar, Badge, BasePage, LineChart, Panel, PokerTable, ReviewCard, Stat, bb, btn,
                      clear_layout, field, fill_table, fit_table, hbox, lbl, pct, scroll, table, vbox)


class TrainerPage(BasePage):
    module = "trainer"
    title = "Trainer"
    subtitle = "Mani simulate contro profili con regole dichiarate; la revisione arriva a fine mano"

    def __init__(self, ctx) -> None:
        super().__init__(ctx)
        self.session: TrainerSession | None = None
        self.outcome = None

        # ---------------- setup
        self.players = QSpinBox()
        self.players.setRange(2, 9)
        self.players.setValue(6)
        self.players.valueChanged.connect(self._players_changed)
        self.position = QComboBox()
        self.stack = QDoubleSpinBox()
        self.stack.setRange(5, 500)
        self.stack.setValue(100)
        self.stack.setSuffix(" BB")
        self.stack.setDecimals(0)
        self.profile = QComboBox()
        self.profile.addItem("Misto (un profilo diverso per avversario)", "mixed")
        for key, p in PROFILES.items():
            self.profile.addItem(p.name, key)
        self.profile.setCurrentIndex(self.profile.findData("tag"))
        self.profile.activated.connect(self._profile_changed)
        self.profile_text = lbl("", "muted", wrap=True)
        self.params = table(["Parametro del profilo", "Valore"], stretch=1)
        setup = Panel("Sessione")
        setup.add(hbox(field("Giocatori", self.players), field("Posizione hero", self.position),
                       field("Stack", self.stack)))
        setup.add(field("Avversari", self.profile))
        setup.add(self.profile_text)
        setup.add(self.params)
        self.start_btn = btn("Inizia sessione", self.start, "primary", icon_name="play")
        setup.add(self.start_btn)
        self.score_tiles = {k: Stat(c) for k, c in [("hands", "Mani"), ("acc", "Accuratezza"), ("score", "Punteggio"),
                                                    ("ev", "EV perso"), ("net", "Risultato")]}
        score = Panel("Punteggio della sessione")
        score.add(hbox(*list(self.score_tiles.values())[:3], spacing=6))
        score.add(hbox(*list(self.score_tiles.values())[3:], spacing=6))
        self.score_chart = LineChart(96, percent=True, color=T.GREEN)
        score.add(self.score_chart)
        score.add(lbl("Accuratezza = decisioni corrette o accettabili / decisioni valutate. Punteggio = media dei "
                      "punteggi 0–100 di ogni decisione. EV perso solo dove il riferimento ha un EV. Il risultato "
                      "in BB è varianza: non entra nel punteggio.", "tiny", wrap=True))
        left = QWidget()
        left.setLayout(vbox(setup, score, None))
        ls = scroll(left)
        ls.setFixedWidth(370)

        # ---------------- table
        self.table_view = PokerTable(300)
        self.info = lbl("Configura la sessione e premi «Inizia sessione».", "h2", wrap=True)
        self.badge = Badge()
        self.bar = ActionBar()
        self.bar.chosen.connect(self._hero_act)
        self.log_lbl = lbl("", "mono", wrap=True)
        self.next_btn = btn("Prossima mano", self.deal, "primary", icon_name="next")
        self.next_btn.hide()
        play = Panel("Tavolo")
        play.add(self.table_view, 1)
        play.add(hbox(self.badge, (self.info, 1), self.next_btn))
        play.add(self.bar)
        play.add(self.log_lbl)

        # ---------------- review
        self.review_box = vbox(spacing=8)
        self.review_box.addWidget(lbl("La revisione strategica compare al termine di ogni mano: durante la mano "
                                      "non viene mostrato alcun suggerimento.", "muted", wrap=True))
        self.review_box.addStretch(1)
        holder = QWidget()
        holder.setLayout(self.review_box)
        rs = scroll(holder)
        rs.setMinimumWidth(400)
        self.root.addLayout(hbox(ls, (play, 5), (rs, 4), spacing=12), 1)
        self._players_changed()
        self._profile_changed()
        self._score()

    # ------------------------------------------------------------ setup
    def _players_changed(self) -> None:
        cur = self.position.currentText()
        self.position.clear()
        self.position.addItem("A rotazione", "rotate")
        for p in position_names(self.players.value()):
            self.position.addItem(p, p)
        i = self.position.findText(cur)
        self.position.setCurrentIndex(max(0, i))

    def _profile_changed(self) -> None:
        key = self.profile.currentData()
        if key == "mixed":
            self.profile_text.setText("Ogni avversario riceve un profilo diverso tra Tight, Loose, Passive, "
                                      "Aggressive, TAG e LAG. I parametri di ciascuno sono nella lista.")
            fill_table(self.params, [[PROFILES[k].name, PROFILES[k].description] for k in
                                     ("tight", "loose", "passive", "aggressive", "tag", "lag")])
        else:
            p = PROFILES[key]
            self.profile_text.setText(p.description)
            fill_table(self.params, [list(x) for x in p.parameters()])
        fit_table(self.params, 12)

    def start(self) -> None:
        if self.busy:
            return
        key = self.profile.currentData()
        profiles = ["tight", "loose", "passive", "aggressive", "tag", "lag"] if key == "mixed" else [key]
        cfg = TrainerConfig(n_players=self.players.value(), stack_bb=self.stack.value(),
                            hero_position=self.position.currentData(), profiles=profiles)
        try:
            cfg.validate()
        except Exception as exc:
            self.status(str(exc), "bad")
            return
        self.session = TrainerSession(cfg, self.ctx.hands, self.ctx.log)
        self.ctx.activity("trainer", "session", f"Sessione vs {self.profile.currentText()}")
        self.start_btn.setText("Nuova sessione")
        self._score()
        self.deal()

    # ------------------------------------------------------------ hand flow
    def deal(self) -> None:
        if self.session is None or self.busy:
            return
        self.outcome = None
        self.next_btn.hide()
        self.session.deal()
        clear_layout(self.review_box)
        self.review_box.addWidget(lbl("Mano in corso: la revisione arriva alla fine.", "muted", wrap=True))
        self.review_box.addStretch(1)
        self._advance()

    def _advance(self) -> None:
        """Let the opponents act (in a worker thread), then show the hero's decision or end the hand."""
        s = self.session
        self._paint()
        if s.finished:
            self._end_hand()
            return
        if s.hero_to_act:
            self._prompt()
            return
        self.bar.set_choices([], None)
        self.info.setText("Gli avversari stanno agendo…")
        self.run(lambda progress, should_stop: s.run_bots(should_stop=should_stop), lambda _n: self._advance(),
                 "Avversari…")

    def _paint(self) -> None:
        s = self.session
        eng = s.engine
        self.table_view.set_state(eng, board=s.visible_board(), reveal=s.showdown_visible(),
                                  last=eng.actions[-1] if eng.actions else None)
        self.log_lbl.setText("\n".join(s.bot_log[-5:]))

    def _prompt(self) -> None:
        eng = self.session.engine
        unit = eng.config.big_blind
        p = eng.players[self.session.hero_seat]
        call = eng.to_call()
        self.badge.set(("Preflop", "Flop", "Turn", "River")[min(int(eng.street), 3)], "info")
        self.info.setText(f"Tocca a te da {p.position} — piatto {bb(eng.pot, unit)}"
                          + (f", da chiamare {bb(call, unit)}" if call > 1e-9 else ""))
        self.bar.set_choices(action_choices(eng), eng)

    def _hero_act(self, kind: str, to_amount) -> None:
        if self.session is None or self.busy or not self.session.hero_to_act:
            return
        try:
            self.session.hero_act(kind, to_amount)
        except Exception as exc:
            self.status(str(exc), "bad")
            return
        self.bar.set_choices([], None)
        QTimer.singleShot(0, self._advance)

    def _end_hand(self) -> None:
        s = self.session
        self.bar.set_choices([], None)
        self.badge.set("Mano conclusa", "neutral")
        self.info.setText("Revisione strategica in corso…")
        self.run(lambda progress, should_stop: s.analyse(progress, should_stop), self._reviewed,
                 "Revisione della mano…", fail=lambda _m: self.next_btn.show())

    def _reviewed(self, analysis) -> None:
        out = self.session.finish(analysis=analysis)
        self.outcome = out
        res = out.result_bb
        self.info.setText("Mano conclusa — risultato " + ("non determinabile" if res is None else f"{res:+.2f} BB")
                          + f" · {out.summary['graded']} decisioni valutate su {out.summary['decisions']}")
        clear_layout(self.review_box)
        head = Panel("Revisione della mano")
        sm = out.summary
        head.add(lbl(f"Corrette {sm['correct']} · accettabili {sm['acceptable']} · errori {sm['mistakes']} · errori "
                     f"gravi {sm['blunders']}" + ("" if sm["score"] is None else f" · punteggio {sm['score']:.0f}/100")
                     + ("" if sm["ev_loss_bb"] is None else f" · EV perso {sm['ev_loss_bb']:.2f} BB"), wrap=True))
        tips = [t for t in (error_advice(r.error_tag) for r in out.reviews if r.is_error) if t]
        if tips:
            head.add(lbl("Per migliorare:\n" + "\n".join("• " + t for t in dict.fromkeys(tips)), "muted", wrap=True))
        if out.hand_id is not None:
            head.add(hbox(btn("Apri in Hands", lambda: self.ctx.go("hands", {"hand_id": out.hand_id}), "ghost"), None))
        self.review_box.addWidget(head)
        if not out.reviews:
            self.review_box.addWidget(lbl("Nessuna decisione dell'hero in questa mano.", "muted"))
        names = ("Preflop", "Flop", "Turn", "River")
        for i, rv in enumerate(out.reviews, 1):
            self.review_box.addWidget(ReviewCard(rv, f"Decisione {i} · {names[min(rv.street, 3)]}"))
        self.review_box.addStretch(1)
        self.next_btn.show()
        self._score()
        self.status("Mano rivista e salvata in archivio", "good")
        self.ctx.activity("trainer", "hand", f"Mano {len(self.session.outcomes)} · "
                          + ("—" if res is None else f"{res:+.1f} BB"))

    def _score(self) -> None:
        sc = self.session.score() if self.session else {"hands": 0, "accuracy": None, "score": None,
                                                        "ev_loss_bb": None, "net_bb": None, "graded": 0,
                                                        "decisions": 0}
        t = self.score_tiles
        t["hands"].set(str(sc["hands"]), hint=f"{sc['graded']} decisioni valutate su {sc['decisions']}")
        t["acc"].set(pct(sc["accuracy"]))
        t["score"].set("—" if sc["score"] is None else f"{sc['score']:.0f}/100")
        t["ev"].set("—" if sc["ev_loss_bb"] is None else f"{sc['ev_loss_bb']:.2f} BB")
        net = sc["net_bb"]
        t["net"].set("—" if net is None else f"{net:+.1f} BB", tone=None if net is None else "good" if net >= 0 else "bad")
        vals, good, graded = [], 0, 0
        for o in (self.session.outcomes if self.session else []):
            good += o.summary["correct"] + o.summary["acceptable"]
            graded += o.summary["graded"]
            if graded:
                vals.append(good / graded)
        self.score_chart.set_values(vals, "accuratezza cumulata, mano dopo mano")

    def set_busy(self, busy: bool) -> None:
        self.start_btn.setEnabled(not busy)
        self.next_btn.setEnabled(not busy)

    def open_payload(self, payload) -> None:
        if isinstance(payload, dict) and payload.get("start") and self.session is None:
            self.start()
