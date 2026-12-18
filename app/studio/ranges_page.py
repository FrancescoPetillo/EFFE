"""Range Builder: 13×13 matrix with weights, ranges by situation and position, comparison, JSON import/export."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QComboBox, QFileDialog, QLineEdit, QSlider, QSpinBox, QWidget

from core.ranges import Range, RangeError
from ranges import CATEGORIES
from ranges.stats import class_equity_vs_range, difference, intersection, preflop_range_equity, range_stats

from . import theme as T
from .widgets import (BarChart, BasePage, Legend, Panel, RangeMatrix, StackBar, Stat, btn, field, hbox, lbl, scroll,
                      vbox)

VIEWS = ["Modifica il range A", "Confronto A / B", "Intersezione A ∩ B", "Equity di ogni mano contro B"]
SHAPE_COLORS = {"Coppie": T.PURPLE, "Suited": T.ACCENT, "Offsuit": T.ORANGE}


class RangesPage(BasePage):
    module = "ranges"
    title = "Range Builder"
    subtitle = "Clic o trascina per assegnare il peso scelto; tasto destro per togliere"

    def __init__(self, ctx) -> None:
        super().__init__(ctx)
        self.range_b = Range()
        self._loading = False

        # ---------------- slot selection
        self.category = QComboBox()
        for key, label in CATEGORIES.items():
            self.category.addItem(label, key)
        self.players = QSpinBox()
        self.players.setRange(2, 9)
        self.players.setValue(6)
        self.position = QComboBox()
        self.versus = QComboBox()
        self.custom = QComboBox()
        self.custom.setEditable(True)
        self.custom.setToolTip("Nome del range personalizzato: scegline uno salvato o scrivi un nome nuovo")
        self.slot_state = lbl("", "tiny", wrap=True)
        self.category.activated.connect(self._category_changed)
        self.players.valueChanged.connect(self._category_changed)
        self.position.activated.connect(self._position_changed)
        self.versus.activated.connect(self.load_slot)
        self.custom.activated.connect(self.load_slot)
        sel = Panel("Range A")
        sel.add(field("Situazione", self.category))
        sel.add(hbox(field("Giocatori", self.players), field("Posizione", self.position), field("Contro", self.versus)))
        self.custom_holder = QWidget()
        self.custom_holder.setLayout(field("Range personalizzato", self.custom))
        sel.add(self.custom_holder)
        sel.add(self.slot_state)
        sel.add(hbox(btn("Salva", self.save_slot, "primary"), btn("Ripristina predefinito", self.reset_slot, "ghost"),
                     btn("Elimina", self.delete_custom, "danger")))
        io = Panel("Importa / esporta JSON")
        io.add(hbox(btn("Esporta range A", self.export_one, "ghost"), btn("Importa in A", self.import_one, "ghost")))
        io.add(hbox(btn("Esporta libreria", self.export_all, "ghost"), btn("Importa libreria", self.import_all, "ghost")))
        io.add(lbl("La libreria contiene i range modificati e quelli personalizzati. I range predefiniti sono "
                   "indicativi (non di solver) e restano sempre ripristinabili.", "tiny", wrap=True))
        cmp_panel = Panel("Range B (confronto)")
        self.b_source = QComboBox()
        self.b_source.activated.connect(self._load_b)
        self.b_text = QLineEdit()
        self.b_text.setPlaceholderText("Notazione del range B, es. 22+, A2s+, KTs+")
        self.b_text.editingFinished.connect(self._b_edited)
        cmp_panel.add(field("Carica da", self.b_source))
        cmp_panel.add(field("Notazione", self.b_text))
        left = QWidget()
        left.setLayout(vbox(sel, cmp_panel, io, None))
        ls = scroll(left)
        ls.setFixedWidth(340)

        # ---------------- matrix
        self.matrix = RangeMatrix(editable=True)
        self.matrix.changed.connect(self._changed)
        self.hover = lbl("Passa il mouse su una mano.", "muted")
        self.matrix.hovered.connect(self.hover.setText)
        self.weight = QSlider(Qt.Orientation.Horizontal)
        self.weight.setRange(5, 100)
        self.weight.setSingleStep(5)
        self.weight.setPageStep(25)
        self.weight.setValue(100)
        self.weight_lbl = lbl("Peso 100%")
        self.weight.valueChanged.connect(self._weight_changed)
        self.view = QComboBox()
        self.view.addItems(VIEWS)
        self.view.activated.connect(self._update)
        self.notation = QLineEdit()
        self.notation.setPlaceholderText("Notazione del range A: scrivi e premi Invio (es. TT+, AQs+, KQo:50%)")
        self.notation.returnPressed.connect(self._notation_entered)
        self.legend = Legend()
        mid = Panel("Matrice 13×13 · 169 starting hands")
        mid.add_header(self.view)
        mid.add(self.matrix, 1)
        mid.add(self.legend)
        mid.add(hbox(self.weight_lbl, (self.weight, 1), btn("25%", lambda: self.weight.setValue(25), "ghost"),
                     btn("50%", lambda: self.weight.setValue(50), "ghost"),
                     btn("100%", lambda: self.weight.setValue(100), "ghost"), btn("Svuota", self.clear, "ghost"),
                     btn("Tutte", self.fill, "ghost")))
        mid.add(self.notation)
        mid.add(self.hover)

        # ---------------- statistics
        self.tiles = {k: Stat(c) for k, c in [("pct", "Mani selezionate"), ("combos", "Combinazioni"),
                                              ("classes", "Classi di mani"), ("mean", "Frequenza media")]}
        st = Panel("Range A")
        st.add(hbox(self.tiles["pct"], self.tiles["combos"], spacing=6))
        st.add(hbox(self.tiles["classes"], self.tiles["mean"], spacing=6))
        st.add(lbl("DISTRIBUZIONE COPPIE / SUITED / OFFSUIT", "h3"))
        self.shape_bar = StackBar(14)
        self.shape_legend = Legend()
        st.add(self.shape_bar)
        st.add(self.shape_legend)
        st.add(lbl("COMBINAZIONI PER FREQUENZA", "h3"))
        self.freq_chart = BarChart(14)
        st.add(self.freq_chart)
        cm = Panel("A contro B")
        self.cmp_tiles = {k: Stat(c) for k, c in [("both", "Intersezione"), ("only_a", "Solo in A"),
                                                  ("only_b", "Solo in B"), ("edge", "Range advantage")]}
        cm.add(hbox(self.cmp_tiles["both"], self.cmp_tiles["edge"], spacing=6))
        cm.add(hbox(self.cmp_tiles["only_a"], self.cmp_tiles["only_b"], spacing=6))
        self.cmp_bar = StackBar(14)
        cm.add(self.cmp_bar)
        self.cmp_note = lbl("", "tiny", wrap=True)
        cm.add(self.cmp_note)
        right = QWidget()
        right.setLayout(vbox(st, cm, None))
        rs = scroll(right)
        rs.setFixedWidth(380)
        self.root.addLayout(hbox(ls, (mid, 1), rs, spacing=12), 1)
        self._category_changed()

    # ------------------------------------------------------------ slots
    @property
    def rng(self) -> Range:
        return self.matrix.range

    def _key(self) -> tuple[str, str, int, str]:
        return (self.category.currentData(), self.position.currentText(), self.players.value(),
                self.versus.currentText())

    def _category_changed(self) -> None:
        cat = self.category.currentData()
        lib = self.ctx.ranges
        custom = cat == "custom"
        self.custom_holder.setVisible(custom)
        for w in (self.position, self.versus, self.players):
            w.setEnabled(not custom)
        cur = self.position.currentText()
        self.position.clear()
        if not custom:
            self.position.addItems(lib.positions(cat, self.players.value()))
            if self.position.findText(cur) >= 0:
                self.position.setCurrentText(cur)
            elif cat == "open" and self.position.findText("BTN") >= 0:
                self.position.setCurrentText("BTN")
        self._position_changed()

    def _position_changed(self) -> None:
        cat = self.category.currentData()
        self.versus.clear()
        if cat != "custom" and self.position.currentText():
            self.versus.addItems(self.ctx.ranges.versus_options(cat, self.position.currentText(), self.players.value()))
            self.versus.setCurrentIndex(self.versus.count() - 1)
        self.versus.setEnabled(self.versus.count() > 0)
        self.load_slot()

    def load_slot(self) -> None:
        cat, pos, n, vs = self._key()
        lib = self.ctx.ranges
        if cat == "custom":
            name = self.custom.currentText().strip()
            r = lib.get_custom(name) if name else None
            self.slot_state.setText(f"Range personalizzato «{name}»" if r is not None else
                                    "Range nuovo: dagli un nome e premi «Salva».")
            self._set(r.copy() if r is not None else Range())
            return
        r, customised = lib.get(cat, pos, n, vs)
        self.slot_state.setText("Range modificato da te (salvato nella libreria)." if customised else
                                "Range predefinito EFFE: indicativo, non calcolato da un solver."
                                + ("" if len(r) else " Nessun predefinito per questa situazione: costruiscilo tu."))
        self._set(r.copy())

    def _set(self, r: Range) -> None:
        self.matrix.set_range(r)
        self._update()

    def save_slot(self) -> None:
        cat, pos, n, vs = self._key()
        try:
            if cat == "custom":
                name = self.custom.currentText().strip()
                self.ctx.ranges.save_custom(name, self.rng)
                self._refresh_customs(name)
            else:
                self.ctx.ranges.save_slot(self.rng, cat, pos, n, vs)
        except RangeError as exc:
            self.status(str(exc), "bad")
            return
        self.ctx.activity("ranges", "save", f"{self.category.currentText()} {pos} {('vs ' + vs) if vs else ''}".strip()
                          if cat != "custom" else self.custom.currentText())
        self.load_slot()
        self._refresh_b_sources()
        self.status("Range salvato", "good")

    def reset_slot(self) -> None:
        cat, pos, n, vs = self._key()
        if cat == "custom":
            self.status("Un range personalizzato non ha un predefinito: usa «Elimina»", "warn")
            return
        self.ctx.ranges.reset_slot(cat, pos, n, vs)
        self.load_slot()
        self.status("Ripristinato il range predefinito")

    def delete_custom(self) -> None:
        if self.category.currentData() != "custom":
            self.status("Si eliminano solo i range personalizzati; per gli altri usa «Ripristina predefinito»", "warn")
            return
        name = self.custom.currentText().strip()
        if name and self.ctx.ranges.get_custom(name) is not None:
            self.ctx.ranges.delete_custom(name)
            self._refresh_customs("")
            self.load_slot()
            self._refresh_b_sources()
            self.status(f"Range «{name}» eliminato")

    def _refresh_customs(self, select: str | None = None) -> None:
        text = self.custom.currentText() if select is None else select
        self.custom.blockSignals(True)
        self.custom.clear()
        self.custom.addItems(self.ctx.ranges.custom_names())
        self.custom.setCurrentText(text)
        self.custom.blockSignals(False)

    # ------------------------------------------------------------ editing
    def _weight_changed(self, v: int) -> None:
        v = max(5, round(v / 5) * 5)
        self.matrix.paint_weight = v / 100
        self.weight_lbl.setText(f"Peso {v}%")

    def _changed(self) -> None:
        self._update(redraw=False)

    def clear(self) -> None:
        self._set(Range())

    def fill(self) -> None:
        self._set(Range.full())

    def _notation_entered(self) -> None:
        try:
            r = Range.parse(self.notation.text()) if self.notation.text().strip() else Range()
        except RangeError as exc:
            self.status(str(exc), "bad")
            return
        self.status("")
        self._set(r)

    # ------------------------------------------------------------ range B
    def _refresh_b_sources(self) -> None:
        lib = self.ctx.ranges
        self.b_source.blockSignals(True)
        self.b_source.clear()
        self.b_source.addItem("—", None)
        for name in lib.custom_names():
            self.b_source.addItem(f"Personalizzato: {name}", ("custom", name, 6, ""))
        for cat, label in CATEGORIES.items():
            if cat == "custom":
                continue
            for pos in lib.positions(cat, 6):
                for vs in lib.versus_options(cat, pos, 6) or [""]:
                    self.b_source.addItem(f"{label} · {pos}" + (f" vs {vs}" if vs else ""), (cat, pos, 6, vs))
        self.b_source.blockSignals(False)

    def _load_b(self) -> None:
        key = self.b_source.currentData()
        if key is None:
            return
        cat, pos, n, vs = key
        r = self.ctx.ranges.get_custom(pos) if cat == "custom" else self.ctx.ranges.get(cat, pos, n, vs)[0]
        self.range_b = (r or Range()).copy()
        self.b_text.setText(self.range_b.to_notation())
        self.b_text.setCursorPosition(0)
        if self.view.currentIndex() == 0:
            self.view.setCurrentIndex(1)
        self._update()

    def _b_edited(self) -> None:
        try:
            self.range_b = Range.parse(self.b_text.text()) if self.b_text.text().strip() else Range()
        except RangeError as exc:
            self.status(f"Range B: {exc}", "bad")
            return
        self.status("")
        self._update()

    # ------------------------------------------------------------ statistics and views
    def _update(self, *_a, redraw: bool = True) -> None:
        a, b = self.rng, self.range_b
        view = self.view.currentIndex()
        if redraw or view != 0:
            if view == 0:
                self.matrix.set_compare(None)
                self.matrix.set_range(a)
                self.legend.set([("Peso della mano = altezza del riempimento", T.ACCENT)])
            elif view == 1:
                self.matrix.set_range(a)
                self.matrix.set_compare(b)
                self.legend.set([("In entrambi", T.GREEN), ("Solo in A", T.ACCENT), ("Solo in B", T.ORANGE)])
            elif view == 2:
                inter = intersection(a, b)
                self.matrix.set_compare(None)
                self.matrix.set_heat({hc: w for hc, w in inter.items()}, 0.0, 1.0)
                self.legend.set([("Peso comune (minimo tra A e B): rosso basso, verde alto", T.GREEN)])
            else:
                heat = class_equity_vs_range(b) if len(b) else None
                self.matrix.set_compare(None)
                if heat is None:
                    self.matrix.set_heat({}, 0, 1)
                    self.legend.set([("Serve un range B (e la tabella di equity preflop)", T.RED)])
                else:
                    self.matrix.set_heat(heat, 0.25, 0.75)
                    self.legend.set([("Equity all-in preflop contro B: rosso ≤ 25%, verde ≥ 75%", T.GREEN)])
        if not self.notation.hasFocus():
            self.notation.setText(a.to_notation())
            self.notation.setCursorPosition(0)
        s = range_stats(a)
        self.tiles["pct"].set(f"{s.coverage:.1%}", hint="delle 1326 combinazioni")
        self.tiles["combos"].set(f"{s.combos:.1f}".rstrip("0").rstrip("."), hint="pesate per frequenza")
        self.tiles["classes"].set(f"{s.classes} / 169", hint=f"{s.full_weight} al 100%, {s.mixed} miste")
        self.tiles["mean"].set("—" if not s.classes else f"{s.mean_weight:.0%}", hint="peso medio delle mani scelte")
        self.shape_bar.set_parts([(v, SHAPE_COLORS[k]) for k, v in s.shares.items()] if s.combos else [])
        self.shape_legend.set([(f"{k} {v:.0%}", SHAPE_COLORS[k]) for k, v in s.shares.items()])
        self.shape_legend.setToolTip(f"Combinazioni pesate: coppie {s.pairs:.0f}, suited {s.suited:.0f}, "
                                     f"offsuit {s.offsuit:.0f}")
        buckets = {"100%": 0.0, "75–99%": 0.0, "50–74%": 0.0, "25–49%": 0.0, "1–24%": 0.0}
        from core.ranges import class_size
        for hc, w in a.items():
            key = "100%" if w >= 0.995 else "75–99%" if w >= 0.75 else "50–74%" if w >= 0.5 else \
                "25–49%" if w >= 0.25 else "1–24%"
            buckets[key] += class_size(hc) * w
        self.freq_chart.set_rows([(k, v, f"{v:.0f}", T.ACCENT) for k, v in buckets.items() if v > 0])
        # comparison
        if not len(b):
            for t in self.cmp_tiles.values():
                t.set("—")
            self.cmp_bar.set_parts([])
            self.cmp_note.setText("Scegli o scrivi un range B per vedere intersezione e range advantage.")
            return
        both = range_stats(intersection(a, b)).combos
        only_a = range_stats(difference(a, b)).combos
        only_b = range_stats(difference(b, a)).combos
        self.cmp_tiles["both"].set(f"{both:.0f} combo", hint=f"{both / s.combos:.0%} di A" if s.combos else "")
        self.cmp_tiles["only_a"].set(f"{only_a:.0f} combo")
        self.cmp_tiles["only_b"].set(f"{only_b:.0f} combo")
        self.cmp_bar.set_parts([(only_a, T.ACCENT), (both, T.GREEN), (only_b, T.ORANGE)])
        edge = preflop_range_equity(a, b) if len(a) else None
        if edge is None:
            self.cmp_tiles["edge"].set("—", hint="serve un range A non vuoto e la tabella di equity")
            self.cmp_note.setText("")
        else:
            self.cmp_tiles["edge"].set(f"{edge.advantage:+.1%}", tone="good" if edge.advantage >= 0 else "bad",
                                       hint=f"A {edge.equity_a:.1%} · B {edge.equity_b:.1%}")
            self.cmp_note.setText("Range advantage = equity all-in preflop di A meno quella di B (simulazione di "
                                  f"equity, non strategia). {edge.precision}")

    # ------------------------------------------------------------ JSON
    def export_one(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "Esporta range", "range.json", "JSON (*.json)")
        if path:
            Path(path).write_text(self.rng.to_json(), encoding="utf-8")
            self.status(f"Range esportato in {path}", "good")

    def import_one(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Importa range", "", "JSON (*.json)")
        if not path:
            return
        try:
            self._set(Range.from_json(Path(path).read_text(encoding="utf-8")))
        except Exception as exc:
            self.status(f"File non valido: {exc}", "bad")
            return
        self.status("Range importato nella matrice: premi «Salva» per conservarlo", "good")

    def export_all(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "Esporta libreria", "effe-ranges.json", "JSON (*.json)")
        if path:
            Path(path).write_text(self.ctx.ranges.export_all(), encoding="utf-8")
            self.status(f"Libreria esportata in {path}", "good")

    def import_all(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Importa libreria", "", "JSON (*.json)")
        if not path:
            return
        try:
            n = self.ctx.ranges.import_all(Path(path).read_text(encoding="utf-8"))
        except Exception as exc:
            self.status(f"File non valido: {exc}", "bad")
            return
        self._refresh_customs()
        self._refresh_b_sources()
        self.load_slot()
        self.status(f"{n} range importati", "good")

    def refresh(self) -> None:
        self._refresh_customs()
        self._refresh_b_sources()
