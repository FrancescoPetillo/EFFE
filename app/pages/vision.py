"""MODULE 06 — Computer Vision page (manual capture, calibration, recognition)."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QRectF, QSize, Qt, QTimer
from PySide6.QtWidgets import (
    QApplication, QComboBox, QDoubleSpinBox, QFileDialog, QGridLayout, QInputDialog, QWidget,
)

from app.components.cards import CardSlot
from app.components.common import Card, ScrollPage, button, label, row
from app.components.image_canvas import ImageCanvas
from app.state import AppContext
from app.theme import ThemeManager
from vision.calibration import SLOT_LABELS, SLOT_NAMES, CalibrationProfile, Slot, list_profiles, safe_name
from vision.capture import grab_screen, list_monitors, load_image, save_image
from vision.card_detector import CardDetector, TemplateSet, bundled_templates_dir


class VisionPage(ScrollPage):
    def __init__(self, ctx: AppContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.ctx = ctx
        self.image = None
        self.profiles_dir = ctx.data_dir / "profiles"
        self.templates_dir = ctx.data_dir / "templates"
        self.detections = []
        self.auto_out: dict | None = None
        self._area_mode = False
        self.add(label("Card Vision", "title"))
        self.add(label("Riconoscimento carte con template matching locale (OpenCV), senza AI. "
                       "Cattura manuale: da usare su simulatori, immagini registrate e ambienti "
                       "autorizzati. Serve solo se la lettura automatica della pagina Tavolo non riconosce il tuo tavolo.", "muted", wrap=True))

        src = Card("Immagine")
        self.monitor = QComboBox()
        try:
            mons = list_monitors()
            for i, m in enumerate(mons[1:], 1):
                self.monitor.addItem(f"Monitor {i} ({m['width']}×{m['height']})", i)
        except Exception:  # no display / MSS unavailable
            self.monitor.addItem("Monitor 1", 1)
        src.add(row(self.monitor, button("Cattura", "primary", self.capture)))
        src.add(row(button("Apri immagine…", slot=self.open_image), button("Salva immagine…", slot=self.save_shot),
                    None))
        self.canvas = ImageCanvas()
        self.canvas.rect_drawn.connect(self._rect_drawn)
        src.add(self.canvas)
        self.add(src)

        cal = Card("Calibrazione")
        self.profile_combo = QComboBox()
        cal.add(row(self.profile_combo, button("Nuovo", slot=self.new_profile), button("Salva", slot=self.save_profile)))
        self.slot_combo = QComboBox()
        for n in SLOT_NAMES:
            self.slot_combo.addItem(SLOT_LABELS[n], n)
        self.draw_btn = button("Disegna slot")
        self.draw_btn.setCheckable(True)
        self.draw_btn.toggled.connect(self._toggle_draw)
        cal.add(row(self.slot_combo, self.draw_btn, button("Rimuovi", slot=self._remove_slot)))
        self.area_btn = button("Seleziona area tavolo")
        self.area_btn.setCheckable(True)
        self.area_btn.setToolTip("Trascina un rettangolo attorno al tavolo: la lettura automatica guarderà solo lì")
        self.area_btn.toggled.connect(self._toggle_area)
        cal.add(row(self.area_btn, button("Togli area", slot=self._clear_area), None))
        self.threshold = QDoubleSpinBox()
        self.threshold.setRange(0.3, 0.99)
        self.threshold.setSingleStep(0.01)
        self.threshold.setValue(0.80)
        self.template_combo = QComboBox()
        cal.add(row(label("Soglia", "muted"), self.threshold, label("Template", "muted"), self.template_combo))
        self.cal_info = label("", "muted", wrap=True)
        cal.add(self.cal_info)
        self.add(cal)

        rec = Card("Riconoscimento")
        auto_btn = button("Lettura automatica", "primary", self.auto_read)
        auto_btn.setToolTip("Lo stesso riconoscimento di SCANSIONA, sull'immagine qui sopra a piena risoluzione")
        rec.add(row(auto_btn, button("Riconosci (template)", slot=self.recognize), None))
        rec.add(row(button("Crea slot dalle carte trovate", slot=self.slots_from_read),
                    button("Dettagli…", slot=self.show_details), None))
        self.result_grid = QGridLayout()
        self.result_grid.setHorizontalSpacing(8)
        self.result_grid.setVerticalSpacing(4)
        rec.add(self.result_grid)
        self.result_slots: dict[str, CardSlot] = {}
        self.result_info: dict[str, object] = {}
        for i, n in enumerate(SLOT_NAMES):
            used = lambda n=n: {s.card for k, s in self.result_slots.items() if k != n and s.card is not None}
            cs = CardSlot(used, QSize(30, 42))
            info = label("—", "muted")
            self.result_slots[n] = cs
            self.result_info[n] = info
            self.result_grid.addWidget(label(SLOT_LABELS[n], "muted"), i, 0)
            self.result_grid.addWidget(cs, i, 1)
            self.result_grid.addWidget(info, i, 2)
        self.result_grid.setColumnStretch(2, 1)
        rec.add(label("Clic su una carta per correggerla manualmente.", "muted", wrap=True))
        rec.add(row(button("Usa nell'Analyzer", "primary", self.send_to_hand),
                    button("Impara template", slot=self.learn), None))
        self.status = label("", wrap=True)
        rec.add(self.status)
        self.add(rec)
        self.finish()

        self.profile_combo.currentIndexChanged.connect(self._profile_selected)
        self.template_combo.currentIndexChanged.connect(self._template_changed)
        self.threshold.valueChanged.connect(self._threshold_changed)
        self._reload_profiles()

    # ------------------------------------------------------------ profiles
    @property
    def profile(self) -> CalibrationProfile | None:
        return self.profile_combo.currentData()

    def _reload_profiles(self, select: str | None = None) -> None:
        profiles = list_profiles(self.profiles_dir)
        if not profiles:
            p = CalibrationProfile("Predefinito")
            p.save(self.profiles_dir)
            profiles = [p]
        self.profile_combo.blockSignals(True)
        self.profile_combo.clear()
        for p in profiles:
            self.profile_combo.addItem(p.name, p)
        idx = self.profile_combo.findText(select or self.ctx.get("vision_profile", ""))
        self.profile_combo.setCurrentIndex(max(idx, 0))
        self.profile_combo.blockSignals(False)
        self._profile_selected()

    def _reload_template_sets(self) -> None:
        self.template_combo.blockSignals(True)
        self.template_combo.clear()
        self.template_combo.addItem("default (EFFE)", "default")
        if self.templates_dir.exists():
            for d in sorted(p for p in self.templates_dir.iterdir() if p.is_dir()):
                self.template_combo.addItem(d.name, d.name)
        p = self.profile
        if p and self.template_combo.findData(p.template_set) < 0:
            self.template_combo.addItem(p.template_set, p.template_set)
        if p:
            self.template_combo.setCurrentIndex(self.template_combo.findData(p.template_set))
        self.template_combo.blockSignals(False)

    def _profile_selected(self) -> None:
        p = self.profile
        if p is None:
            return
        self.ctx.set("vision_profile", p.name)
        self.threshold.blockSignals(True)
        self.threshold.setValue(p.threshold)
        self.threshold.blockSignals(False)
        self._reload_template_sets()
        self._refresh_overlays()

    def _template_changed(self) -> None:
        if self.profile:
            self.profile.template_set = self.template_combo.currentData()

    def _threshold_changed(self, v: float) -> None:
        if self.profile:
            self.profile.threshold = v

    def new_profile(self) -> None:
        name, ok = QInputDialog.getText(self, "Nuovo profilo", "Nome del profilo (es. nome del tavolo):")
        if ok and name.strip():
            p = CalibrationProfile(name.strip(), template_set=safe_name(name))
            p.save(self.profiles_dir)
            self._reload_profiles(p.name)

    def save_profile(self) -> None:
        if self.profile:
            path = self.profile.save(self.profiles_dir)
            self.status.setText(f"Profilo salvato: {path.name}")

    def template_set(self) -> TemplateSet:
        name = self.profile.template_set if self.profile else "default"
        if name == "default":
            return TemplateSet("default", bundled_templates_dir() / "default")
        return TemplateSet(name, self.templates_dir / name)

    # ------------------------------------------------------------ image
    def capture(self) -> None:
        win = self.window()
        win.hide()
        QTimer.singleShot(350, lambda: self._do_capture(win))

    def _do_capture(self, win) -> None:
        try:
            p = self.profile
            img = grab_screen(self.monitor.currentData() or 1, p.region if p else None)
            self._set_image(img)
            self.status.setText(f"Schermata acquisita ({img.shape[1]}×{img.shape[0]}). Nessun dato è stato inviato.")
        except Exception as exc:
            self.status.setText(f"Cattura non riuscita: {exc}")
        finally:
            win.show()
            win.raise_()

    def open_image(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Apri immagine", str(Path.home()),
                                              "Immagini (*.png *.jpg *.jpeg *.bmp)")
        if path:
            try:
                self._set_image(load_image(path))
                self.status.setText(f"Immagine caricata: {Path(path).name}")
            except ValueError as exc:
                self.status.setText(str(exc))

    def save_shot(self) -> None:
        if self.image is None:
            return
        path, _ = QFileDialog.getSaveFileName(self, "Salva immagine", str(Path.home() / "effe_capture.png"),
                                              "PNG (*.png)")
        if path:
            save_image(self.image, path)

    def _set_image(self, img) -> None:
        self.image = img
        self.canvas.set_image(img)
        self._refresh_overlays()

    # ------------------------------------------------------------ calibration
    def _toggle_draw(self, on: bool) -> None:
        if on and self.area_btn.isChecked():
            self.area_btn.setChecked(False)
        self.canvas.draw_mode = on
        self.canvas.setCursor(Qt.CursorShape.CrossCursor if on else Qt.CursorShape.ArrowCursor)
        if on:
            self.cal_info.setText("Trascina sull'immagine un rettangolo attorno alla carta per lo slot selezionato.")

    def _toggle_area(self, on: bool) -> None:
        self._area_mode = on
        if on:
            self.draw_btn.setChecked(False)
            self.cal_info.setText("Trascina sull'immagine un rettangolo attorno a tutto il tavolo.")
        self.canvas.draw_mode = on or self.draw_btn.isChecked()
        self.canvas.setCursor(Qt.CursorShape.CrossCursor if self.canvas.draw_mode else Qt.CursorShape.ArrowCursor)

    def _clear_area(self) -> None:
        if self.profile:
            self.profile.set_table_area(None)
            self._refresh_overlays()

    def _rect_drawn(self, x: int, y: int, w: int, h: int) -> None:
        if self.image is None or self.profile is None:
            return
        ih, iw = self.image.shape[:2]
        if self._area_mode:
            # rectangle arrives in original-image pixels (ImageCanvas maps from the preview)
            self.profile.set_table_area((x / iw, y / ih, w / iw, h / ih))
            self.profile.monitor = self.monitor.currentData() or self.profile.monitor
            self.area_btn.setChecked(False)
            self._refresh_overlays()
            return
        name = self.slot_combo.currentData()
        self.profile.set_slot(Slot.from_pixels(name, x, y, w, h, iw, ih))
        nxt = SLOT_NAMES.index(name) + 1
        if nxt < len(SLOT_NAMES):
            self.slot_combo.setCurrentIndex(nxt)
        else:
            self.draw_btn.setChecked(False)
        self._refresh_overlays()

    def _remove_slot(self) -> None:
        if self.profile:
            self.profile.remove_slot(self.slot_combo.currentData())
            self._refresh_overlays()

    def _refresh_overlays(self) -> None:
        p = self.profile
        if p is None:
            return
        n = len(p.slots)
        area = "area tavolo impostata" if p.table_area else "nessuna area tavolo (si legge tutto lo schermo)"
        self.cal_info.setText(f"{n}/7 slot calibrati · {area}. Le coordinate sono relative all'immagine, "
                              "quindi il profilo resta valido se la finestra del tavolo cambia scala.")
        if self.image is None:
            self.canvas.set_overlays([])
            return
        ih, iw = self.image.shape[:2]
        acc = ThemeManager.current().accent
        ov = []
        if p.table_area:
            x, y, w, h = p.table_area_pixels(iw, ih)
            ov.append(("Tavolo", QRectF(x, y, w, h), "#29b6f6"))
        ov += self._read_overlays()
        for s in p.slots:
            x, y, w, h = s.to_pixels(iw, ih)
            ov.append((SLOT_LABELS[s.name], QRectF(x, y, w, h), acc))
        self.canvas.set_overlays(ov)

    # ------------------------------------------------------------ recognition
    def recognize(self) -> None:
        if self.image is None:
            self.status.setText("Prima cattura lo schermo o apri un'immagine.")
            return
        p = self.profile
        if not p or not p.slots:
            self.status.setText("Calibra almeno uno slot (Disegna slot).")
            return
        ts = self.template_set()
        if not ts.templates:
            self.status.setText(f"Il set di template '{ts.name}' è vuoto: usa 'Impara template'.")
            return
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            dets = CardDetector(ts).detect(self.image, p)
        finally:
            QApplication.restoreOverrideCursor()
        for n in SLOT_NAMES:
            self.result_slots[n].set_card(None, emit=False)
            self.result_info[n].setText("—")
        review = 0
        for d in dets:
            self.result_slots[d.slot].set_card(d.card, emit=False)
            if d.empty:
                txt = "vuoto"
            else:
                txt = f"conf. {d.confidence:.2f} · margine {d.margin:.2f}"
                if d.needs_review:
                    txt += " · verifica"
                    review += 1
            self.result_info[d.slot].setText(txt)
        missing = "" if ts.complete else f" Il set '{ts.name}' ha {len(ts.templates)}/52 template."
        self.status.setText((f"{review} carte da verificare manualmente." if review else "Riconoscimento completato.")
                            + missing)

    # ------------------------------------------------------------ automatic reading (same as Tavolo)
    def _read_overlays(self) -> list:
        out = self.auto_out
        if not out or self.image is None or out.get("shape") != self.image.shape:
            return []
        read = out["read"]
        roles = {id(c): "M" for c in read.hole}
        roles.update({id(c): ("F", "F", "F", "T", "R")[i] for i, c in enumerate(read.board)})
        ov = []
        for c in read.hole + read.board + read.others + read.uncertain:
            x, y, w, h = c.index_box
            tag = f"{roles.get(id(c), '')} {c.text}{'' if c.certain else '?'} {c.confidence:.2f}".strip()
            ov.append((tag, QRectF(x, y, w, h), "#3ccc3c" if c.certain else "#ff9800"))
        for cand in read.report.candidates[:20]:
            ov.append((f"{cand['rank']}?", QRectF(cand["x"], cand["y"], cand["h"], cand["h"]), "#e53935"))
        return ov

    def auto_read(self) -> None:
        if self.image is None:
            self.status.setText("Prima cattura lo schermo o apri un'immagine.")
            return
        from app.pages.table import scan_image

        if self.profile:
            self.profile.save(self.profiles_dir)
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            out = scan_image(self.image, self.ctx.data_dir, self.profile.name if self.profile else None)
        finally:
            QApplication.restoreOverrideCursor()
        self.auto_out = out
        read = out["read"]
        for n in SLOT_NAMES:
            self.result_slots[n].set_card(None, emit=False)
            self.result_info[n].setText("—")
        names = [("hole1", "hole2")[i] for i in range(len(read.hole))]
        names += [("flop1", "flop2", "flop3", "turn", "river")[i] for i in range(len(read.board))]
        for n, c in zip(names, read.hole + read.board):
            self.result_slots[n].set_card(c.card, emit=False)
            self.result_info[n].setText(f"valore {c.rank_score:.2f} · seme {c.suit_score:.2f}")
        self._refresh_overlays()
        msg = read.explain()
        if read.report.problems:
            msg += "\n" + "\n".join("• " + p for p in read.report.problems)
        self.status.setText(msg)

    def slots_from_read(self) -> None:
        """Calibrate the slots from the cards found by the automatic reading."""
        if not self.auto_out or self.profile is None or self.image is None:
            self.status.setText("Esegui prima la «Lettura automatica».")
            return
        read = self.auto_out["read"]
        ih, iw = self.image.shape[:2]
        names = [("hole1", "hole2")[i] for i in range(len(read.hole))]
        names += [("flop1", "flop2", "flop3", "turn", "river")[i] for i in range(len(read.board))]
        if not names:
            self.status.setText("Nessuna carta sicura da usare come slot.")
            return
        for n, c in zip(names, read.hole + read.board):
            g = c.glyph_h
            x0, y0 = max(0, int(c.x - 0.5 * g)), max(0, int(c.y - 0.5 * g))
            x1, y1 = min(iw, int(c.x + 2.6 * g)), min(ih, int(c.y + 3.6 * g))
            self.profile.set_slot(Slot.from_pixels(n, x0, y0, x1 - x0, y1 - y0, iw, ih))
        self.profile.monitor = self.monitor.currentData() or self.profile.monitor
        path = self.profile.save(self.profiles_dir)
        self._refresh_overlays()
        self.status.setText(f"{len(names)} slot creati e salvati in {path.name}. SCANSIONA userà questo profilo.")

    def show_details(self) -> None:
        if not self.auto_out:
            self.status.setText("Esegui prima la «Lettura automatica».")
            return
        from app.components.scan_details import ScanDetailsDialog

        ScanDetailsDialog(self.auto_out, self).exec()

    def send_to_hand(self) -> None:
        get = lambda n: self.result_slots[n].card  # noqa: E731
        hole = [get("hole1"), get("hole2")]
        board = [get(n) for n in ("flop1", "flop2", "flop3", "turn", "river")]
        cards = [c for c in hole + board if c is not None]
        if len(cards) != len(set(cards)):
            self.status.setText("Ci sono carte duplicate: correggile prima di continuare.")
            return
        self.ctx.hand.set_all(hole, board)
        self.status.setText("Carte inviate all'Analyzer.")

    def learn(self) -> None:
        """Save the crops of all filled slots as templates of the profile's set."""
        if self.image is None or self.profile is None:
            return
        p = self.profile
        if p.template_set == "default":
            p.template_set = safe_name(p.name)
            self._reload_template_sets()
        ts = TemplateSet(p.template_set, self.templates_dir / p.template_set)
        n = 0
        for s in p.slots:
            card = self.result_slots[s.name].card
            if card is not None:
                ts.add(card, p.crop(self.image, s))
                n += 1
        p.save(self.profiles_dir)
        self._reload_template_sets()
        self.status.setText(f"{n} template salvati nel set '{ts.name}' ({len(ts.templates)}/52). "
                            "Ripeti con altre mani per completare il mazzo.")
