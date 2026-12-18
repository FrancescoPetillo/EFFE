"""Custom Solutions: define a spot, build its tree, solve it with CFR variants and compare strategies."""

from __future__ import annotations

from PySide6.QtWidgets import (QCheckBox, QComboBox, QDoubleSpinBox, QGridLayout, QLineEdit, QListWidget, QSpinBox,
                               QTabWidget, QWidget)

from solver import ALGORITHMS, ActionSpace, SolutionClass, SolveJob, classify, describe_tree, pushfold, run_job
from solver.action_space import PRESETS, parse_sizes
from solver.ev import action_evs, breakeven_fold_frequency
from solver.evaluator import compare_strategies
from solver.pushfold import ALL_CLASSES
from strategy import theory

from . import theme as T
from .widgets import (Badge, BasePage, CardField, Legend, Panel, RangeMatrix, Stat, btn, field, fill_table,
                      fit_table, hbox, lbl, pct, row_data, scroll, table, vbox)

POSITIONS = ["UTG", "HJ", "CO", "BTN", "SB", "BB"]


def action_colors(actions) -> list[str]:
    out, bets = [], 0
    for a in actions:
        kind = a["kind"] if isinstance(a, dict) else a.kind
        if kind in ("bet", "raise"):
            out.append(T.BET_SHADES[min(bets, len(T.BET_SHADES) - 1)])
            bets += 1
        else:
            out.append(T.ACTION_COLORS.get(kind, T.TEXT2))
    return out


def _dspin(lo, hi, v, step=1.0, dec=1, suffix="") -> QDoubleSpinBox:
    s = QDoubleSpinBox()
    s.setRange(lo, hi)
    s.setDecimals(dec)
    s.setSingleStep(step)
    s.setValue(v)
    s.setSuffix(suffix)
    return s


class SolutionsPage(BasePage):
    module = "solutions"
    title = "Custom Solutions"
    subtitle = "Albero, range, azioni e algoritmo sono dichiarati: il risultato dice che cosa è e che cosa non è"

    def __init__(self, ctx) -> None:
        super().__init__(ctx)
        self.result = None
        self.job: SolveJob | None = None

        # ---------------- definition
        self.name = QLineEdit("Soluzione")
        self.hero_pos = QComboBox()
        self.vill_pos = QComboBox()
        for c, cur in ((self.hero_pos, "BTN"), (self.vill_pos, "BB")):
            c.addItems(POSITIONS)
            c.setCurrentText(cur)
        self.n_players = QSpinBox()
        self.n_players.setRange(2, 9)
        self.n_players.setToolTip("Il solver interno risolve spot testa a testa. Con più giocatori la soluzione "
                                  "non viene calcolata: usa Study per equity e pot odds multiway.")
        self.board = CardField(5, "Board (3, 4 o 5 carte)", lambda: set(self.hand.cards()) | set(self.board.cards()))
        self.hand = CardField(2, "Mano dell'hero (facoltativa)", lambda: set(self.hand.cards()) | set(self.board.cards()))
        self.hero_range = QLineEdit("QQ+, AKs, AKo, KQs, 76s, 65s, AQs")
        self.vill_range = QLineEdit("JJ-77, KQs, KJs, KTs, AKo, A7s")
        for e in (self.hero_range, self.vill_range):
            e.setToolTip("Notazione dei range (es. «TT+, AQs+, KQo:50%»), oppure @nome per un range salvato nel "
                         "Range Builder. Vuoto = qualsiasi mano.")
        self.pot = _dspin(0.1, 1e5, 20, 1, 2, " BB")
        self.stack = _dspin(0.1, 1e5, 60, 5, 2, " BB")
        self.stack.setToolTip("Stack effettivo rimasto dietro")
        self.facing = _dspin(0, 1e5, 0, 1, 2, " BB")
        self.facing.setToolTip("Vincolo: l'hero deve rispondere a una puntata di questa dimensione (0 = primo a parlare)")
        self.closes = QCheckBox("L'hero chiude l'azione (un check porta allo showdown)")
        self.preset = QComboBox()
        self.preset.addItems(["standard", "minimo", "ampio", "geometrico", "personalizzato"])
        self.preset.activated.connect(self._preset_changed)
        self.hero_bets = QLineEdit()
        self.vill_bets = QLineEdit()
        self.raises = QLineEdit()
        self.max_raises = QSpinBox()
        self.max_raises.setRange(0, 3)
        for e in (self.hero_bets, self.vill_bets, self.raises):
            e.setToolTip("Dimensioni in % del piatto, separate da virgola (es. 33, 75, 125)")
            e.textEdited.connect(lambda _t: self.preset.setCurrentText("personalizzato"))
        self.algo = QComboBox()
        for k, v in ALGORITHMS.items():
            self.algo.addItem(v["label"], k)
        self.algo.activated.connect(self._algo_changed)
        self.iters = QSpinBox()
        self.iters.setRange(50, 2_000_000)
        self.iters.setSingleStep(100)
        self.target = _dspin(0.0, 20, 0.1, 0.05, 2, " % piatto")
        self.target.setToolTip("Il calcolo si ferma quando l'exploitability misurata scende sotto questa soglia")
        self.algo_note = lbl("", "tiny", wrap=True)

        d = Panel("Definizione dello spot")
        d.add(field("Nome", self.name))
        g = QGridLayout()
        g.setSpacing(8)
        for i, (cap, w) in enumerate([("Posizione hero", self.hero_pos), ("Posizione avversario", self.vill_pos),
                                      ("Giocatori", self.n_players), ("Piatto", self.pot),
                                      ("Stack effettivo", self.stack), ("Puntata da fronteggiare", self.facing)]):
            g.addLayout(field(cap, w), i // 3, i % 3)
        d.add(g)
        d.add(self.closes)
        d.add(hbox(field("Board", self.board), field("Mano hero", self.hand), None, spacing=14))
        d.add(field("Range iniziale dell'hero", self.hero_range))
        d.add(field("Range iniziale dell'avversario", self.vill_range))
        a = Panel("Action space e algoritmo")
        g2 = QGridLayout()
        g2.setSpacing(8)
        for i, (cap, w) in enumerate([("Schema di bet sizing", self.preset), ("Bet hero (% piatto)", self.hero_bets),
                                      ("Bet avversario (% piatto)", self.vill_bets), ("Raise (% piatto)", self.raises),
                                      ("Raise massimi", self.max_raises), ("Algoritmo", self.algo),
                                      ("Iterazioni", self.iters), ("Exploitability obiettivo", self.target)]):
            g2.addLayout(field(cap, w), i // 2, i % 2)
        a.add(g2)
        a.add(self.algo_note)
        self.solve_btn = btn("Risolvi", self.solve, "primary", icon_name="play")
        self.tree_btn = btn("Costruisci albero", self.build_tree, "ghost")
        self.save_btn = btn("Salva soluzione", self.save, "ghost")
        self.save_btn.setEnabled(False)
        a.add(hbox(self.solve_btn, self.tree_btn, self.save_btn, None))
        left = QWidget()
        left.setLayout(vbox(d, a, None))
        ls = scroll(left)
        ls.setFixedWidth(430)

        # ---------------- results
        self.tabs = QTabWidget()
        # strategy
        self.class_badge = Badge("Nessuna soluzione", "neutral")
        self.class_text = lbl("Definisci lo spot e premi «Risolvi».", "muted", wrap=True)
        self.tiles = [Stat("Exploitability"), Stat("EV del range hero"), Stat("Equity range vs range"),
                      Stat("Equity della mano")]
        self.actions_table = table(["Azione", "Freq. range", "Freq. mano", "EV mano", "EV perso"], stretch=0)
        self.response = lbl("", "muted", wrap=True, selectable=True)
        self.matrix = RangeMatrix(editable=False)
        self.legend = Legend()
        self.hover = lbl("Passa il mouse su una mano per vedere le frequenze.", "tiny")
        self.matrix.hovered.connect(self.hover.setText)
        self.prov = lbl("", "tiny", wrap=True, selectable=True)
        w1 = QWidget()
        w1.setLayout(hbox((vbox(hbox(self.class_badge, None), self.class_text, hbox(*self.tiles, spacing=6),
                                self.actions_table, self.response, self.prov, None), 5),
                          (vbox(self.matrix, self.legend, self.hover, None), 4), spacing=14, margins=(0, 10, 0, 0)))
        self.tabs.addTab(scroll(w1), "Strategia")
        # comparison
        self.cmp_table = table(["Strategia", "Descrizione", "Frequenze", "EV vs equilibrio avv.",
                                "EV nel caso peggiore", "Sfruttabile per"], stretch=1)
        self.cmp_note = lbl("Ogni riga è una strategia dell'hero alla radice. «EV nel caso peggiore» è l'EV contro "
                            "la miglior risposta dell'avversario: più è vicino all'EV, meno la strategia è "
                            "sfruttabile.", "muted", wrap=True)
        self.saved_cmp = QComboBox()
        self.saved_cmp.activated.connect(self._compare_saved)
        self.saved_cmp_table = table(["Azione", "Soluzione attuale", "Soluzione salvata", "Differenza"], stretch=0)
        w2 = QWidget()
        w2.setLayout(vbox(self.cmp_note, self.cmp_table, hbox(lbl("Confronta con una soluzione salvata", "h3"),
                                                              (self.saved_cmp, 1)), self.saved_cmp_table, None,
                          margins=(0, 10, 0, 0)))
        self.tabs.addTab(scroll(w2), "Strategy Evaluator")
        # tree
        self.tree_summary = lbl("Premi «Costruisci albero» per vedere il gioco che verrà risolto.", "muted", wrap=True)
        self.tree_list = QListWidget()
        w3 = QWidget()
        w3.setLayout(vbox(self.tree_summary, (self.tree_list, 1), margins=(0, 10, 0, 0)))
        self.tabs.addTab(w3, "Game Tree")
        # EV calculator
        self.ev_pot = _dspin(0.1, 1e5, 10, 1, 2, " BB")
        self.ev_bet = _dspin(0.1, 1e5, 7.5, 1, 2, " BB")
        self.ev_eq = _dspin(0, 100, 35, 1, 1, " %")
        self.ev_fold = _dspin(0, 100, 45, 1, 1, " %")
        for wdg in (self.ev_pot, self.ev_bet, self.ev_eq, self.ev_fold):
            wdg.valueChanged.connect(self._ev_calc)
        self.ev_out = table(["Grandezza", "Valore", "Formula"], stretch=2)
        w4 = QWidget()
        w4.setLayout(vbox(lbl("Formule esatte, senza range: servono a controllare a mano i numeri del solver.",
                              "muted", wrap=True),
                          hbox(field("Piatto prima della puntata", self.ev_pot), field("Puntata", self.ev_bet),
                               field("Equity se chiamato / di chi chiama", self.ev_eq),
                               field("Frequenza di fold avversaria", self.ev_fold), None),
                          self.ev_out, None, margins=(0, 10, 0, 0)))
        self.tabs.addTab(w4, "EV Calculator")
        # push/fold
        self.pf_stack = _dspin(1, pushfold.MAX_STACK_BB, 10, 1, 1, " BB")
        self.pf_btn = btn("Calcola equilibrio push/fold", self.solve_pushfold, "primary")
        self.pf_view = QComboBox()
        self.pf_view.addItems(["Small blind: all-in", "Big blind: call"])
        self.pf_view.activated.connect(self._show_pushfold)
        self.pf_matrix = RangeMatrix(editable=False)
        self.pf_hover = lbl("", "tiny")
        self.pf_matrix.hovered.connect(self.pf_hover.setText)
        self.pf_text = lbl("Preflop testa a testa, solo all-in o fold: gioco completo (169 classi di mani), risolto "
                           "con CFR+ sulla tabella di equity preflop di EFFE.", "muted", wrap=True, selectable=True)
        self.pf_badge = Badge()
        w5 = QWidget()
        w5.setLayout(hbox((vbox(hbox(field("Stack effettivo", self.pf_stack), field("Vista", self.pf_view), None),
                                hbox(self.pf_btn, self.pf_badge, None), self.pf_text, None), 4),
                          (vbox(self.pf_matrix, self.pf_hover, None), 5), spacing=14, margins=(0, 10, 0, 0)))
        self.tabs.addTab(w5, "Push/Fold")
        # saved
        self.saved = table(["Nome", "Creata", "Classe"], stretch=0)
        self.saved.itemSelectionChanged.connect(self._saved_selected)
        self.saved_detail = lbl("", wrap=True, selectable=True)
        w6 = QWidget()
        w6.setLayout(vbox((self.saved, 1), hbox(btn("Carica definizione", self.load_saved, "ghost"),
                                                btn("Elimina", self.delete_saved, "danger"), None),
                          self.saved_detail, margins=(0, 10, 0, 0)))
        self.tabs.addTab(w6, "Salvate")
        res = Panel()
        res.add(self.tabs, 1)
        self.root.addLayout(hbox(ls, (res, 1), spacing=12), 1)
        self.board.set_text("Kh 7d 2c 9s 3h")
        self.hand.set_text("As Kd")
        self._preset_changed()
        self._algo_changed()
        self._ev_calc()
        self.pf_solution = None

    # ------------------------------------------------------------ definition
    def _preset_changed(self) -> None:
        name = self.preset.currentText()
        if name == "personalizzato":
            return
        streets_left = {3: 3, 4: 2, 5: 1}.get(len(self.board.cards()), 1)
        sp = ActionSpace.geometric(self.pot.value(), self.stack.value(), streets_left) if name == "geometrico" \
            else PRESETS[name]
        fmt = lambda fr: ", ".join(f"{f * 100:g}" for f in fr)  # noqa: E731
        self.hero_bets.setText(fmt(sp.hero_bets))
        self.vill_bets.setText(fmt(sp.villain_bets))
        self.raises.setText(fmt(sp.raises))
        self.max_raises.setValue(sp.max_raises)

    def _algo_changed(self) -> None:
        info = ALGORITHMS[self.algo.currentData()]
        self.iters.setValue(info["default_iterations"])
        self.algo_note.setText(info["note"])

    def _job(self) -> SolveJob:
        if self.preset.currentText() == "geometrico":
            self._preset_changed()
        space = ActionSpace(parse_sizes(self.hero_bets.text()), parse_sizes(self.vill_bets.text()),
                            parse_sizes(self.raises.text()), self.max_raises.value())
        return SolveJob(name=self.name.text().strip() or "Soluzione", board=self.board.text(),
                        hero_range=self.hero_range.text(), villain_range=self.vill_range.text(),
                        hero_hand=self.hand.text(), pot=self.pot.value(), stack=self.stack.value(),
                        facing_bet=self.facing.value(), hero_closes=self.closes.isChecked(),
                        hero_position=self.hero_pos.currentText(), villain_position=self.vill_pos.currentText(),
                        n_players=self.n_players.value(), actions=space, algorithm=self.algo.currentData(),
                        iterations=self.iters.value(), target_exploitability_pct=self.target.value())

    def _set_job(self, job: SolveJob) -> None:
        self.name.setText(job.name)
        self.board.set_text(job.board)
        self.hand.set_text(job.hero_hand)
        self.hero_range.setText(job.hero_range)
        self.vill_range.setText(job.villain_range)
        self.pot.setValue(job.pot)
        self.stack.setValue(job.stack)
        self.facing.setValue(job.facing_bet)
        self.closes.setChecked(job.hero_closes)
        self.hero_pos.setCurrentText(job.hero_position)
        self.vill_pos.setCurrentText(job.villain_position)
        self.n_players.setValue(job.n_players)
        self.preset.setCurrentText("personalizzato")
        fmt = lambda fr: ", ".join(f"{f * 100:g}" for f in fr)  # noqa: E731
        self.hero_bets.setText(fmt(job.actions.hero_bets))
        self.vill_bets.setText(fmt(job.actions.villain_bets))
        self.raises.setText(fmt(job.actions.raises))
        self.max_raises.setValue(job.actions.max_raises)
        self.algo.setCurrentIndex(max(0, self.algo.findData(job.algorithm)))
        self.iters.setValue(job.iterations)
        self.target.setValue(job.target_exploitability_pct)

    def build_tree(self) -> None:
        try:
            job = self._job()
            job.actions.validate()
            info = describe_tree(job.actions.spec(job.pot, job.stack, job.facing_bet, job.hero_closes))
        except Exception as exc:
            self.status(str(exc), "bad")
            return
        self.tree_summary.setText(f"{info.summary()}.\nAzioni dell'hero alla radice: {', '.join(info.root_actions)}.\n"
                                  f"{job.actions.describe()}. Una street: dopo l'ultima azione si va allo showdown "
                                  "(sul flop e sul turn le carte future entrano solo attraverso l'equity).")
        self.tree_list.clear()
        self.tree_list.addItems(info.lines)
        self.tabs.setCurrentIndex(2)
        self.status(f"Albero costruito: {info.terminals} linee", "good")

    # ------------------------------------------------------------ solving
    def set_busy(self, busy: bool) -> None:
        self.solve_btn.setEnabled(not busy)
        self.pf_btn.setEnabled(not busy)

    def solve(self) -> None:
        try:
            job = self._job()
            job.request(self.ctx.range_manager)          # validates ranges, cards and tree before the thread starts
        except Exception as exc:
            self.status(str(exc), "bad")
            return
        req_job = SolveJob.from_dict(job.to_dict())
        # custom ranges are resolved here (GUI thread): the worker must not touch the database
        for attr in ("hero_range", "villain_range"):
            text = getattr(req_job, attr).strip()
            if text.startswith("@"):
                setattr(req_job, attr, self.ctx.range_manager.parse(text).to_notation())
        self.job = job
        self.run(lambda progress, should_stop: run_job(req_job, progress=progress, should_stop=should_stop),
                 self._solved, "Risoluzione in corso…")

    def _solved(self, result) -> None:
        self.result = result
        cls = classify(result)
        tone = {"approx_equilibrium": "good", "solver_equilibrium": "good", "heuristic": "estimate",
                "equity": "info"}[cls.value]
        self.class_badge.set(cls.label, tone)
        self.class_text.setText(cls.explanation)
        ex = result.exploitability_pct
        self.tiles[0].set("—" if ex is None else f"{ex:.2f}%", hint=f"% del piatto · {result.iterations} iterazioni")
        self.tiles[1].set(f"{result.hero_range_ev:+.2f} BB", hint="fold = 0")
        self.tiles[2].set(pct(result.range_equity, 1), hint="non è una strategia")
        self.tiles[3].set(pct(result.hand_equity, 1), hint="contro il range")
        rows, resp = [], []
        for a in action_evs(result):
            src = next(x for x in result.actions if x.label == a.label)
            if src.villain_response:
                resp.append(f"dopo {a.label}: " + ", ".join(f"{k} {v:.0%}" for k, v in src.villain_response.items()))
            rows.append([a.label, f"{a.range_frequency:.1%}", pct(a.hand_frequency, 1),
                         "—" if a.hand_ev is None else f"{a.hand_ev:+.2f}",
                         "—" if a.ev_loss is None else f"{a.ev_loss:.2f}"])
        self.response.setText("Risposta dell'avversario — " + "; ".join(resp) if resp else "")
        fill_table(self.actions_table, rows, right=(1, 2, 3, 4))
        fit_table(self.actions_table, 10)
        cols = action_colors(result.actions)
        self.matrix.set_strategy(result.class_strategy, cols)
        self.legend.set([(a.label, c) for a, c in zip(result.actions, cols)])
        self.prov.setText("\n".join(result.provenance.lines()))
        try:
            scores = compare_strategies(result)
            fill_table(self.cmp_table, [[s.name, s.description,
                                         ", ".join(f"{k} {v:.0%}" for k, v in s.frequencies.items() if v >= 0.005),
                                         f"{s.ev:+.3f}", f"{s.ev_worst:+.3f}", f"{s.exploitable:.3f} BB"]
                                        for s in scores], right=(3, 4, 5))
        except Exception as exc:
            fill_table(self.cmp_table, [["—", f"Confronto non disponibile: {exc}", "", "", "", ""]])
        self.save_btn.setEnabled(True)
        self.tabs.setCurrentIndex(0)
        self.status(f"{cls.label} calcolato", "good")
        self.ctx.activity("solutions", "solve", self.job.name)
        self._compare_saved()

    def save(self) -> None:
        if self.result is None or self.job is None:
            return
        self.job.name = self.name.text().strip() or "Soluzione"
        self.ctx.solutions.save(self.job, self.result)
        self.ctx.activity("solutions", "save", self.job.name)
        self.refresh()
        self.status("Soluzione salvata", "good")

    # ------------------------------------------------------------ comparison with a saved solution
    def _compare_saved(self) -> None:
        sid = self.saved_cmp.currentData()
        if sid is None or self.result is None:
            fill_table(self.saved_cmp_table, [])
            return
        got = self.ctx.solutions.get(sid)
        if got is None:
            return
        _job, summ = got
        mine = {a.label: a.range_frequency for a in self.result.actions}
        theirs = {a["label"]: a["range_frequency"] for a in summ["actions"]}
        rows = []
        for label in list(mine) + [k for k in theirs if k not in mine]:
            a, b = mine.get(label), theirs.get(label)
            rows.append([label, pct(a, 1), pct(b, 1), "—" if a is None or b is None else f"{(a - b) * 100:+.1f} pt"])
        rows.append(["EV del range hero", f"{self.result.hero_range_ev:+.2f}", f"{summ['hero_range_ev']:+.2f}",
                     f"{self.result.hero_range_ev - summ['hero_range_ev']:+.2f} BB"])
        rows.append(["Classe", classify(self.result).label, summ["class_label"], ""])
        fill_table(self.saved_cmp_table, rows, right=(1, 2, 3))
        fit_table(self.saved_cmp_table, 12)

    # ------------------------------------------------------------ EV calculator
    def _ev_calc(self) -> None:
        pot, bet = self.ev_pot.value(), self.ev_bet.value()
        eq, fold = self.ev_eq.value() / 100, self.ev_fold.value() / 100
        from solver.ev import bet_ev, bluff_ev, call_ev
        rows = [
            ["Equity richiesta per chiamare", f"{theory.caller_required_equity(pot, bet):.1%}", "puntata / (piatto + 2 × puntata)"],
            ["EV del call con l'equity indicata", f"{call_ev(eq, pot + bet, bet):+.2f} BB", "equity × (piatto + 2 × puntata) − puntata"],
            ["Fold necessari a un bluff (alpha)", f"{breakeven_fold_frequency(pot, bet):.1%}", "puntata / (piatto + puntata)"],
            ["Minimum defence frequency", f"{theory.mdf(pot, bet):.1%}", "piatto / (piatto + puntata)"],
            ["EV di un bluff puro", f"{bluff_ev(pot, bet, fold):+.2f} BB", "fold × piatto − (1 − fold) × puntata"],
            ["EV della puntata con equity quando chiamato", f"{bet_ev(fold, pot, bet, eq):+.2f} BB",
             "fold × piatto + (1 − fold) × [equity × (piatto + puntata) − (1 − equity) × puntata]"],
        ]
        fill_table(self.ev_out, rows, right=(1,))
        fit_table(self.ev_out, 8)

    # ------------------------------------------------------------ push/fold
    def solve_pushfold(self) -> None:
        if not pushfold.available():
            self.status("Tabella di equity preflop non trovata (assets/data)", "bad")
            return
        stack = self.pf_stack.value()
        self.run(lambda: pushfold.solve(stack), self._pushfold_done, "Equilibrio push/fold…", hooks=False)

    def _pushfold_done(self, sol) -> None:
        self.pf_solution = sol
        self.pf_badge.set(SolutionClass.APPROX_EQUILIBRIUM.label, "good")
        self._show_pushfold()
        self.status("Equilibrio push/fold calcolato", "good")
        self.ctx.activity("solutions", "solve", f"Push/fold {sol.stack_bb:g} BB")

    def _show_pushfold(self) -> None:
        sol = self.pf_solution
        if sol is None:
            return
        push = self.pf_view.currentIndex() == 0
        arr = sol.push if push else sol.call
        self.pf_matrix.set_strategy({hc: [float(arr[i]), 1 - float(arr[i])] for i, hc in enumerate(ALL_CLASSES)},
                                    [T.ACTION_COLORS["allin"] if push else T.ACTION_COLORS["call"], T.ACTION_COLORS["fold"]])
        self.pf_text.setText(
            f"Stack {sol.stack_bb:g} BB · small blind all-in con il {pushfold.coverage(sol.push):.1%} delle mani "
            f"({sol.push_range.to_notation()})\n\nBig blind chiama con il {pushfold.coverage(sol.call):.1%} "
            f"({sol.call_range.to_notation()})\n\nExploitability residua: {sol.exploitability_bb * 1000:.2f} mBB.\n"
            + "\n".join(sol.provenance.lines()))

    # ------------------------------------------------------------ saved
    def refresh(self) -> None:
        rows = self.ctx.solutions.list()
        labels = {c.value: c.label for c in SolutionClass}
        fill_table(self.saved, [[r["name"], r["created_at"][:16], labels.get(r["kind"], r["kind"])] for r in rows],
                   data=[r["id"] for r in rows])
        cur = self.saved_cmp.currentData()
        self.saved_cmp.clear()
        self.saved_cmp.addItem("Nessuna", None)
        for r in rows:
            self.saved_cmp.addItem(f"{r['name']} · {r['created_at'][:16]}", r["id"])
        self.saved_cmp.setCurrentIndex(max(0, self.saved_cmp.findData(cur)))
        customs = self.ctx.ranges.custom_names()
        tip = "Range salvati: " + (", ".join("@" + n for n in customs) if customs else "nessuno (creali nel Range Builder)")
        self.hero_range.setPlaceholderText(tip)
        self.vill_range.setPlaceholderText(tip)

    def _saved_selected(self) -> None:
        sid = row_data(self.saved)
        got = self.ctx.solutions.get(sid) if sid is not None else None
        if got is None:
            self.saved_detail.setText("")
            return
        job, summ = got
        acts = " · ".join(f"{a['label']} {a['range_frequency']:.0%}" for a in summ["actions"])
        ex = summ.get("exploitability_pct")
        self.saved_detail.setText(f"<b>{summ['class_label']}</b> — board {job.board or '—'}, piatto {job.pot:g}, stack "
                                  f"{job.stack:g}<br>Hero: {job.hero_range or 'qualsiasi mano'}<br>Avversario: "
                                  f"{job.villain_range or 'qualsiasi mano'}<br>{acts}<br>Exploitability: "
                                  + ("—" if ex is None else f"{ex:.2f}% del piatto"))

    def load_saved(self) -> None:
        sid = row_data(self.saved)
        got = self.ctx.solutions.get(sid) if sid is not None else None
        if got is None:
            self.status("Seleziona una soluzione salvata", "warn")
            return
        self._set_job(got[0])
        self.status("Definizione caricata: premi «Risolvi» per ricalcolarla")

    def delete_saved(self) -> None:
        sid = row_data(self.saved)
        if sid is not None:
            self.ctx.solutions.delete(sid)
            self.refresh()

    def open_payload(self, payload) -> None:
        if isinstance(payload, dict) and "job" in payload:
            self._set_job(payload["job"])
