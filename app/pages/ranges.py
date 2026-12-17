"""MODULE 04 — Range Lab page."""

from __future__ import annotations

import json

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QComboBox, QFileDialog, QLineEdit, QSlider, QWidget

from app.components.common import Card, ScrollPage, button, label, row
from app.components.range_grid import RangeGrid
from app.state import AppContext
from core.ranges import POSITIONS, Range, RangeError, compare_ranges, default_position_range


class RangesPage(ScrollPage):
    def __init__(self, ctx: AppContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.ctx = ctx
        self.store_path = ctx.data_dir / "ranges.json"
        self.ranges: dict[str, Range] = self._load_store()
        self.add(label("Range Lab", "title"))

        top = Card()
        self.position = QComboBox()
        self.position.addItems(list(POSITIONS))
        self.compare_combo = QComboBox()
        self.compare_combo.addItems(["Nessun confronto"] + [f"vs {p}" for p in POSITIONS])
        top.add(row(label("Posizione", "muted"), self.position, self.compare_combo))
        self.grid = RangeGrid()
        top.add(self.grid)
        self.hover = label("Clic/trascina per selezionare · clic destro per rimuovere", "muted", wrap=True)
        top.add(self.hover)
        self.weight = QSlider(Qt.Orientation.Horizontal)
        self.weight.setRange(5, 100)
        self.weight.setSingleStep(5)
        self.weight.setValue(100)
        self.weight_lbl = label("Peso 100%", "muted")
        self.weight_lbl.setFixedWidth(70)
        top.add(row(self.weight_lbl, self.weight))
        self.stats = label("", "value", wrap=True)
        self.stats_detail = label("", "muted", wrap=True)
        top.add(self.stats)
        top.add(self.stats_detail)
        self.add(top)

        notation = Card("Notazione")
        self.text = QLineEdit()
        self.text.setPlaceholderText("es. 22+, A2s+, KTs+, ATo+, 76s:0.5")
        self.text.returnPressed.connect(self._apply_text)
        notation.add(self.text)
        self.error = label("", "danger", wrap=True)
        self.error.hide()
        notation.add(self.error)
        notation.add(row(button("Applica", slot=self._apply_text), button("Preset", slot=self._preset),
                         button("Pulisci", slot=self._clear), None))
        notation.add(label("I preset sono range di apertura 6-max indicativi (non output di solver), "
                           "modificabili e salvati automaticamente.", "muted", wrap=True))
        self.add(notation)

        io = Card("Import / Export")
        io.add(row(button("Importa JSON", slot=self._import), button("Esporta JSON", slot=self._export), None))
        io.add(row(button("Usa come range avversario (Equity)", slot=self._send), None))
        self.add(io)
        self.finish()

        self.position.currentTextChanged.connect(self._load_position)
        self.compare_combo.currentIndexChanged.connect(self._compare_changed)
        self.weight.valueChanged.connect(self._weight_changed)
        self.grid.changed.connect(self._grid_changed)
        self.grid.hovered.connect(self.hover.setText)
        self.position.setCurrentText(ctx.get("range_position", "BTN"))
        self._load_position(self.position.currentText())

    # ----------------------------------------------------------- storage
    def _load_store(self) -> dict[str, Range]:
        out = {}
        try:
            data = json.loads(self.store_path.read_text(encoding="utf-8"))
            for pos, d in data.items():
                out[pos] = Range.from_dict(d)
        except (OSError, ValueError, RangeError):
            pass
        for p in POSITIONS:
            out.setdefault(p, default_position_range(p))
        return out

    def _save_store(self) -> None:
        data = {p: r.to_dict() for p, r in self.ranges.items()}
        self.store_path.write_text(json.dumps(data, indent=2), encoding="utf-8")

    # ----------------------------------------------------------- actions
    @property
    def current(self) -> Range:
        return self.ranges[self.position.currentText()]

    def _load_position(self, pos: str) -> None:
        self.ctx.set("range_position", pos)
        self.grid.set_range(self.ranges[pos])
        self._compare_changed()

    def _compare_changed(self) -> None:
        i = self.compare_combo.currentIndex()
        self.grid.set_compare(self.ranges[POSITIONS[i - 1]] if i > 0 else None)
        self._update_stats()

    def _weight_changed(self, v: int) -> None:
        self.grid.paint_weight = v / 100
        self.weight_lbl.setText(f"Peso {v}%")

    def _grid_changed(self) -> None:
        self._save_store()
        self._update_stats()

    def _update_stats(self) -> None:
        r = self.current
        self.stats.setText(f"{r.coverage():.1%} delle mani · {r.combo_count():g} / 1326 combo".replace(".", ",", 1))
        detail = f"{len(r)} categorie selezionate"
        if self.grid.compare is not None:
            b = self.grid.compare
            cmp = compare_ranges(r, b)
            detail += (f"<br><span style='color:#30d158'>■</span> in entrambi: {len(cmp.both)} · "
                       f"<span style='color:#0a84ff'>■</span> solo {self.position.currentText()}: {len(cmp.only_a)} · "
                       f"<span style='color:#ff9f0a'>■</span> solo B: {len(cmp.only_b)}<br>"
                       f"Copertura B {cmp.coverage_b:.1%} · sovrapposizione {cmp.overlap_combos:g} combo "
                       f"({cmp.overlap_of_a:.0%} di A)")
        self.stats_detail.setText(detail)
        self.text.setText(r.to_notation())

    def _apply_text(self) -> None:
        try:
            r = Range.parse(self.text.text(), name=self.position.currentText())
        except RangeError as exc:
            self.error.setText(str(exc))
            self.error.show()
            return
        self.error.hide()
        self.ranges[self.position.currentText()] = r
        self.grid.set_range(r)
        self._grid_changed()

    def _preset(self) -> None:
        pos = self.position.currentText()
        self.ranges[pos] = default_position_range(pos)
        self.grid.set_range(self.ranges[pos])
        self._grid_changed()

    def _clear(self) -> None:
        self.current.clear()
        self.grid.update()
        self._grid_changed()

    def _import(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Importa range", str(self.ctx.data_dir), "JSON (*.json)")
        if not path:
            return
        try:
            with open(path, encoding="utf-8") as fh:
                r = Range.from_json(fh.read())
        except (OSError, ValueError) as exc:
            self.error.setText(f"Import fallito: {exc}")
            self.error.show()
            return
        r.name = self.position.currentText()
        self.ranges[r.name] = r
        self.grid.set_range(r)
        self._grid_changed()

    def _export(self) -> None:
        pos = self.position.currentText()
        path, _ = QFileDialog.getSaveFileName(self, "Esporta range", str(self.ctx.data_dir / f"range_{pos}.json"),
                                              "JSON (*.json)")
        if path:
            r = self.current.copy()
            r.name = pos
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(r.to_json())

    def _send(self) -> None:
        self.ctx.send_range_to_equity.emit(self.current.to_notation())
