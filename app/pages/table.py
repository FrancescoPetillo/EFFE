"""Home dashboard: scan the table, read the cards, get the move.

Workflow
--------
* **Scansiona** (or F8) hides EFFE for a moment, takes a screenshot and reads
  the cards; **Incolla** (or Ctrl+V) reads an image from the clipboard; with
  *Auto* on, any screenshot copied to the clipboard (Stamp, Win+Shift+S) is
  read immediately.  Images can also be dropped on the page.
* Cards can always be fixed by clicking them: a correction teaches the reader
  the glyphs of that table.
* Every change re-computes equity and the suggested action in a background
  thread.  New hole cards start a new hand, a longer board is the next street
  of the same hand; **Nuovo tavolo** starts a new table session.
"""

from __future__ import annotations

import time

import numpy as np
from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QGuiApplication, QImage, QKeySequence, QLinearGradient, QPainter, QPen, QRadialGradient, QShortcut
from PySide6.QtWidgets import (
    QDoubleSpinBox, QFrame, QGridLayout, QHBoxLayout, QInputDialog, QLabel, QSizePolicy, QVBoxLayout, QWidget,
)

from analytics.table_tracker import TableTracker
from app.components.common import Card, ScrollPage, Segmented, label, row, set_role
from app.components.game import (
    OUTLINE, ActionBanner, EquityRing, GameButton, PlayingCard, ProbabilityBar, StatChip, Stepper,
    StreetTrack, draw_outlined_text, heavy_font,
)
from app.state import AppContext
from app.workers import TaskRunner
from core.advisor import STYLES, Advice, Situation, advise
from core.cards import cards_str
from core.evaluator import HandCategory, analyze

STYLE_KEYS = list(STYLES)
STREET_INDEX = {0: 0, 3: 1, 4: 2, 5: 3}


# ---------------------------------------------------------------- background work
def scan_image(img: np.ndarray, data_dir, profile_name: str | None = None) -> dict:
    """Read the cards on ``img`` (runs in a worker thread)."""
    from vision.auto_detect import read_table, user_glyph_dir
    from vision.glyphs import default_bank

    t0 = time.perf_counter()
    bank = default_bank(user_glyph_dir(data_dir))
    read = read_table(img, bank)
    out = {"read": read, "hole": read.hole_cards, "board": read.board_cards, "source": "auto",
           "elapsed": 0.0, "shape": img.shape}
    if len(read.hole) < 2 and profile_name:
        # fall back to a calibrated profile from the Vision tab, if there is one
        try:
            from vision.calibration import CalibrationProfile
            from vision.card_detector import CardDetector, TemplateSet, bundled_templates_dir
            from vision.calibration import safe_name

            path = data_dir / "profiles" / f"{safe_name(profile_name)}.json"
            if path.exists():
                prof = CalibrationProfile.load(path)
                ts_dir = (bundled_templates_dir() / "default" if prof.template_set == "default"
                          else data_dir / "templates" / prof.template_set)
                ts = TemplateSet(prof.template_set, ts_dir)
                if prof.slots and ts.templates:
                    dets = {d.slot: d for d in CardDetector(ts).detect(img, prof)}
                    hole = [dets[n].card for n in ("hole1", "hole2") if n in dets and dets[n].card is not None]
                    board = []
                    for n in ("flop1", "flop2", "flop3", "turn", "river"):
                        d = dets.get(n)
                        if d is None or d.card is None:
                            break
                        board.append(d.card)
                    if len(hole) == 2:
                        out.update(hole=hole, board=board if len(board) in (0, 3, 4, 5) else board[:3],
                                   source="profile", read=None)
        except Exception:
            pass
    if len(out["board"]) not in (0, 3, 4, 5):
        out["board"] = out["board"][:3] if len(out["board"]) > 3 else []
    out["elapsed"] = time.perf_counter() - t0
    return out


def qimage_to_bgr(img: QImage) -> np.ndarray:
    img = img.convertToFormat(QImage.Format.Format_RGB888)
    w, h = img.width(), img.height()
    ptr = img.constBits()
    arr = np.frombuffer(ptr, np.uint8, count=img.bytesPerLine() * h).reshape(h, img.bytesPerLine())
    arr = arr[:, :w * 3].reshape(h, w, 3)
    return np.ascontiguousarray(arr[:, :, ::-1])


# ---------------------------------------------------------------- felt
class Felt(QFrame):
    """Painted poker table holding the board and the hero's cards."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("Panel")
        self.street = "PREFLOP"
        self.setMinimumHeight(236)

    def paintEvent(self, _e) -> None:  # noqa: N802
        qp = QPainter(self)
        qp.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(2, 2, -2, -4)
        # rim
        qp.setPen(Qt.PenStyle.NoPen)
        qp.setBrush(OUTLINE)
        qp.drawRoundedRect(r.translated(0, 2), r.height() * 0.32, r.height() * 0.32)
        rim = QLinearGradient(r.topLeft(), r.bottomLeft())
        rim.setColorAt(0, QColor("#c98448"))
        rim.setColorAt(0.5, QColor("#8a4a1c"))
        rim.setColorAt(1, QColor("#5e2c0c"))
        qp.setBrush(rim)
        qp.setPen(QPen(OUTLINE, 2.5))
        qp.drawRoundedRect(r, r.height() * 0.32, r.height() * 0.32)
        felt = r.adjusted(11, 11, -11, -11)
        fg = QRadialGradient(QPointF(felt.center().x(), felt.y() + felt.height() * 0.38), felt.width() * 0.62)
        fg.setColorAt(0, QColor("#3fd06a"))
        fg.setColorAt(0.65, QColor("#1c9a46"))
        fg.setColorAt(1, QColor("#0f6a2e"))
        qp.setBrush(fg)
        qp.setPen(QPen(QColor(0, 40, 10, 160), 2))
        qp.drawRoundedRect(felt, felt.height() * 0.28, felt.height() * 0.28)
        # inner line
        qp.setPen(QPen(QColor(255, 255, 255, 45), 1.6))
        qp.setBrush(Qt.BrushStyle.NoBrush)
        line = felt.adjusted(9, 9, -9, -9)
        qp.drawRoundedRect(line, line.height() * 0.26, line.height() * 0.26)
        # rim highlight
        qp.setPen(QPen(QColor(255, 220, 170, 90), 2))
        qp.drawArc(r.adjusted(4, 3, -4, -3), 30 * 16, 120 * 16)
        # street pill
        pill = QRectF(felt.center().x() - 48, felt.y() - 9, 96, 22)
        qp.setPen(QPen(OUTLINE, 2))
        pg = QLinearGradient(pill.topLeft(), pill.bottomLeft())
        pg.setColorAt(0, QColor("#fff08a"))
        pg.setColorAt(1, QColor("#ffb300"))
        qp.setBrush(pg)
        qp.drawRoundedRect(pill, 11, 11)
        draw_outlined_text(qp, pill, self.street, heavy_font(12), stroke=1.8, shadow=False)
        qp.end()


class SectionTitle(QWidget):
    def __init__(self, text: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.text = text
        self.setFixedHeight(22)

    def paintEvent(self, _e) -> None:  # noqa: N802
        qp = QPainter(self)
        qp.setRenderHint(QPainter.RenderHint.Antialiasing)
        draw_outlined_text(qp, QRectF(self.rect()), self.text, heavy_font(13), fill="#ffd76a",
                           fill_bottom="#ffae00", stroke=2.0, shadow=False,
                           align=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        qp.end()


class Badge(QWidget):
    """Gold title plate with table name + hand number."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.title = "TAVOLO"
        self.sub = ""
        self.setFixedHeight(50)
        self.setMinimumWidth(150)

    def set_text(self, title: str, sub: str) -> None:
        self.title, self.sub = title, sub
        self.update()

    def paintEvent(self, _e) -> None:  # noqa: N802
        qp = QPainter(self)
        qp.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect())
        draw_outlined_text(qp, QRectF(r.x(), r.y(), r.width(), 30), self.title, heavy_font(22),
                           fill="#fff6b0", fill_bottom="#ffb300", stroke=3,
                           align=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        qp.setFont(heavy_font(11))
        qp.setPen(QColor("#cfe0ff"))
        qp.drawText(QRectF(r.x() + 4, r.y() + 30, r.width(), 18),
                    Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, self.sub)
        qp.end()


# ---------------------------------------------------------------- page
class TablePage(ScrollPage):
    def __init__(self, ctx: AppContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.ctx = ctx
        self.setAcceptDrops(True)
        self.tracker = TableTracker(ctx.sessions, ctx.hands)
        self.runner = TaskRunner(self)
        self.scan_runner = TaskRunner(self)
        self.advice: Advice | None = None
        self._found: dict[str, object] = {}
        self._pending = False
        self._street_eq: list[float | None] = [None] * 4
        self.last_scan_shape = None

        # header
        self.badge = Badge()
        self.new_table_btn = GameButton("Nuovo tavolo", "purple", "plus", height=40, font_px=12)
        self.new_table_btn.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.new_table_btn.setFixedWidth(138)
        self.new_table_btn.clicked.connect(self.new_table)
        self.add(row(self.badge, None, self.new_table_btn))

        # felt with cards
        self.felt = Felt()
        fl = QVBoxLayout(self.felt)
        fl.setContentsMargins(18, 22, 18, 14)
        fl.setSpacing(6)
        used = lambda: self.ctx.hand.used()  # noqa: E731
        self.board_cards = [PlayingCard(used, QSize(52, 74), cap) for cap in ("F", "F", "F", "T", "R")]
        brow = QHBoxLayout()
        brow.setSpacing(2)
        brow.addStretch(1)
        for c in self.board_cards:
            brow.addWidget(c)
        brow.addStretch(1)
        fl.addLayout(brow)
        hrow = QHBoxLayout()
        hrow.setSpacing(-14)
        hrow.addStretch(1)
        self.hole_cards = [PlayingCard(used, QSize(70, 98), "TU") for _ in range(2)]
        for c in self.hole_cards:
            hrow.addWidget(c)
        hrow.addStretch(1)
        fl.addLayout(hrow)
        self.hand_name = QLabel("")
        self.hand_name.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.hand_name.setStyleSheet("color: #ffffff; font-weight: 900; font-size: 10.5pt;")
        fl.addWidget(self.hand_name)
        self.add(self.felt)
        for i, c in enumerate(self.hole_cards):
            c.card_changed.connect(lambda card, i=i: self._user_edit("hole", i, card))
        for i, c in enumerate(self.board_cards):
            c.card_changed.connect(lambda card, i=i: self._user_edit("board", i, card))

        # scan buttons
        self.scan_btn = GameButton("SCANSIONA", "green", "camera", height=58, font_px=19)
        self.scan_btn.setToolTip("Cattura lo schermo e leggi le carte (F8)")
        self.scan_btn.clicked.connect(self.scan_screen)
        self.paste_btn = GameButton("", "blue", "paste", height=58)
        self.paste_btn.setFixedWidth(62)
        self.paste_btn.setToolTip("Leggi uno screenshot dagli appunti (Ctrl+V)")
        self.paste_btn.clicked.connect(self.paste_clipboard)
        self.next_btn = GameButton("", "gold", "refresh", height=58)
        self.next_btn.setFixedWidth(62)
        self.next_btn.setToolTip("Nuova mano: svuota le carte")
        self.next_btn.clicked.connect(self.new_hand)
        self.add(row(self.scan_btn, self.paste_btn, self.next_btn, spacing=6))
        self.status = label("Premi SCANSIONA, oppure Stamp/Win+Shift+S con «Auto» attivo", "muted", wrap=True)
        self.status.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.add(self.status)

        # action
        self.banner = ActionBanner()
        self.add(self.banner)

        # probabilities
        prob = Card(spacing=8)
        prob.lay.addWidget(SectionTitle("PROBABILITÀ"))
        top = QHBoxLayout()
        top.setSpacing(10)
        self.ring = EquityRing(128)
        top.addWidget(self.ring)
        right = QVBoxLayout()
        right.setSpacing(6)
        self.prob_bar = ProbabilityBar()
        legend = label("Vinci · Pareggi · Perdi", "muted")
        self.chip_outs = StatChip("Outs", "↑", "#2fb4ff")
        self.chip_next = StatChip("+1 carta", "%", "#8a5cf0")
        self.chip_river = StatChip("Al river", "%", "#ff6a1a")
        self.chip_need = StatChip("Ti serve", "€", "#ffb300")
        right.addWidget(self.prob_bar)
        right.addWidget(legend)
        g = QGridLayout()
        g.setSpacing(6)
        g.addWidget(self.chip_outs, 0, 0)
        g.addWidget(self.chip_next, 0, 1)
        g.addWidget(self.chip_river, 1, 0)
        g.addWidget(self.chip_need, 1, 1)
        right.addLayout(g)
        top.addLayout(right, 1)
        prob.add(top)
        self.add(prob)

        # streets
        streets = Card(spacing=4)
        streets.lay.addWidget(SectionTitle("ANDAMENTO MANO"))
        self.track = StreetTrack()
        streets.add(self.track)
        self.add(streets)

        # situation inputs
        sit = Card(spacing=8)
        sit.lay.addWidget(SectionTitle("SITUAZIONE"))
        self.opponents = Stepper(ctx.get("table_opponents", 1), 1, 9)
        self.opponents.changed.connect(self._inputs_changed)
        sit.add(row(label("Avversari in gioco", None), None, self.opponents))
        self.pot = self._money("non indicato")
        self.to_call = self._money("nessuna")
        self.bb = QDoubleSpinBox()
        self.bb.setRange(0.01, 1_000_000)
        self.bb.setDecimals(2)
        self.bb.setValue(float(ctx.get("table_bb", 1.0) or 1.0))
        self.bb.setMinimumWidth(60)
        self.bb.valueChanged.connect(self._inputs_changed)
        grid = QGridLayout()
        grid.setHorizontalSpacing(8)
        grid.setVerticalSpacing(4)
        for col, (cap, w) in enumerate((("Piatto", self.pot), ("Da pagare", self.to_call), ("Big blind", self.bb))):
            grid.addWidget(label(cap, "muted"), 0, col)
            grid.addWidget(w, 1, col)
        sit.add(grid)
        self.style_seg = Segmented(["Prudenti", "Normali", "Larghi"])
        self.style_seg.set_index(STYLE_KEYS.index(ctx.get("table_style", "normal"))
                                 if ctx.get("table_style", "normal") in STYLE_KEYS else 1)
        self.style_seg.changed.connect(self._inputs_changed)
        sit.add(row(label("Avversari", "muted"), self.style_seg))
        self.auto_clip = GameButton("Auto: ON", "blue", None, height=36, font_px=12)
        self.auto_clip.setToolTip("Legge in automatico ogni screenshot copiato negli appunti")
        self.auto_clip.clicked.connect(self._toggle_auto)
        sit.add(row(label("Screenshot dagli appunti", "muted"), None, self.auto_clip))
        self.add(sit)

        # reasons
        why = Card(spacing=4)
        why.lay.addWidget(SectionTitle("PERCHÉ"))
        self.reasons = label("—", None, wrap=True)
        self.reasons.setTextFormat(Qt.TextFormat.RichText)
        why.add(self.reasons)
        self.add(why)

        # recent hands
        recent = Card(spacing=4)
        recent.lay.addWidget(SectionTitle("ULTIME MANI"))
        self.recent = label("Nessuna mano ancora", "muted", wrap=True)
        self.recent.setTextFormat(Qt.TextFormat.RichText)
        recent.add(self.recent)
        self.add(recent)
        self.add(label("Strumento di studio: usalo su simulatori, play-money e replay. Le poker room vietano "
                       "gli assistenti in tempo reale durante le partite a soldi veri.", "muted", wrap=True))
        self.finish()

        # timers, signals
        self._debounce = QTimer(self)
        self._debounce.setSingleShot(True)
        self._debounce.setInterval(220)
        self._debounce.timeout.connect(self.analyse)
        self.runner.done.connect(self._advice_ready)
        self.runner.failed.connect(self._advice_failed)
        self.runner.running_changed.connect(self._runner_state)
        self.scan_runner.done.connect(self._scan_done)
        self.scan_runner.failed.connect(lambda m: self._set_status(f"Lettura non riuscita: {m}", "danger"))
        ctx.hand.changed.connect(self.sync_from_state)
        self.auto = bool(ctx.get("table_auto_clipboard", True))
        self._refresh_auto()
        cb = QGuiApplication.clipboard()
        if cb is not None:
            cb.dataChanged.connect(self._clipboard_changed)
        QShortcut(QKeySequence("F8"), self, activated=self.scan_screen,
                  context=Qt.ShortcutContext.ApplicationShortcut)
        QShortcut(QKeySequence.StandardKey.Paste, self, activated=self.paste_clipboard)
        self._resume_table()
        self.sync_from_state()

    # ------------------------------------------------------------ helpers
    def _money(self, special: str) -> QDoubleSpinBox:
        s = QDoubleSpinBox()
        s.setRange(0, 1_000_000_000)
        s.setDecimals(2)
        s.setSpecialValueText(special)
        s.setValue(0)
        s.setMinimumWidth(60)
        s.valueChanged.connect(self._inputs_changed)
        return s

    def toast(self, text: str, tone: str = "blue") -> None:
        win = self.window()
        t = getattr(win, "toast", None)
        if t is not None:
            t.show_message(text, tone)

    def _set_status(self, text: str, role: str = "muted") -> None:
        self.status.setText(text)
        set_role(self.status, role)

    def _toggle_auto(self) -> None:
        self.auto = not self.auto
        self.ctx.set("table_auto_clipboard", self.auto)
        self._refresh_auto()

    def _refresh_auto(self) -> None:
        self.auto_clip.set_text("Auto: ON" if self.auto else "Auto: OFF")
        self.auto_clip.color = "green" if self.auto else "gray"
        self.auto_clip.update()

    # ------------------------------------------------------------ table session
    def _resume_table(self) -> None:
        tid = self.ctx.get("table_session_id", 0)
        if tid and self.tracker.resume(tid):
            self._update_badge()
        else:
            self._update_badge()

    def _update_badge(self) -> None:
        t = self.tracker.table
        if t is None:
            self.badge.set_text("TAVOLO", "Nuova sessione alla prima mano")
        else:
            name = t.name.split(" · ")[0].upper()
            h = self.tracker.hand
            sub = f"Mano #{h.number}" if h else f"{self.tracker.hand_count} mani giocate"
            self.badge.set_text(name, sub + f" · BB {t.big_blind:g}")

    def new_table(self) -> None:
        bb, ok = QInputDialog.getDouble(self, "Nuovo tavolo", "Big blind del nuovo tavolo:",
                                        self.bb.value(), 0.01, 1_000_000, 2)
        if not ok:
            return
        self.bb.blockSignals(True)
        self.bb.setValue(bb)
        self.bb.blockSignals(False)
        self.ctx.set("table_bb", bb)
        t = self.tracker.new_table(big_blind=bb)
        self.ctx.set("table_session_id", t.id)
        self._street_eq = [None] * 4
        self.ctx.hand.clear()
        self._reset_inputs()
        self._update_badge()
        self._refresh_recent()
        self.toast(f"{t.name.split(' · ')[0]} creato!", "purple")

    def new_hand(self) -> None:
        self.tracker.new_hand()
        self._street_eq = [None] * 4
        self._found.clear()
        self.ctx.hand.clear()
        self._reset_inputs()
        self._update_badge()

    def _reset_inputs(self) -> None:
        for s in (self.pot, self.to_call):
            s.blockSignals(True)
            s.setValue(0)
            s.blockSignals(False)

    # ------------------------------------------------------------ cards
    def sync_from_state(self) -> None:
        h = self.ctx.hand
        for c, v in zip(self.hole_cards, h.hole):
            c.set_card(v, emit=False)
        for c, v in zip(self.board_cards, h.board):
            c.set_card(v, emit=False)
        n = len(h.board_cards())
        self.felt.street = ("PREFLOP", "", "", "FLOP", "TURN", "RIVER")[n] if n in (0, 3, 4, 5) else "BOARD?"
        self.felt.update()
        self._debounce.start()

    def _user_edit(self, kind: str, i: int, card) -> None:
        key = f"{kind}{i}"
        found = self._found.get(key)
        if found is not None and card is not None and card != found.card:
            try:
                from vision.auto_detect import learn_correction, user_glyph_dir
                from vision.glyphs import default_bank

                learn_correction(found, card, default_bank(user_glyph_dir(self.ctx.data_dir)))
                self._set_status("Correzione memorizzata: la prossima lettura sarà più precisa", "success")
            except Exception:
                pass
        self._found.pop(key, None)
        if kind == "hole":
            self.ctx.hand.set_hole(i, card)
        else:
            self.ctx.hand.set_board(i, card)

    # ------------------------------------------------------------ scanning
    def scan_screen(self) -> None:
        if self.scan_runner.running:
            return
        win = self.window()
        win.hide()
        QTimer.singleShot(260, lambda: self._grab(win))

    def _grab(self, win) -> None:
        try:
            from vision.capture import grab_screen

            img = grab_screen(int(self.ctx.get("scan_monitor", 1)))
        except Exception as exc:
            win.show()
            self._set_status(f"Cattura non riuscita: {exc}", "danger")
            return
        win.show()
        win.raise_()
        self.process_image(img)

    def paste_clipboard(self) -> None:
        cb = QGuiApplication.clipboard()
        img = cb.image() if cb is not None else QImage()
        if img.isNull():
            self._set_status("Negli appunti non c'è un'immagine: usa Stamp o Win+Shift+S", "danger")
            return
        self.process_image(qimage_to_bgr(img))

    def _clipboard_changed(self) -> None:
        if not self.auto:
            return
        cb = QGuiApplication.clipboard()
        md = cb.mimeData() if cb is not None else None
        if md is not None and md.hasImage():
            QTimer.singleShot(120, self.paste_clipboard)

    def process_image(self, img: np.ndarray) -> None:
        self.last_scan_shape = img.shape
        self._set_status("Leggo le carte…")
        self.ring.set_busy(True)
        if not self.scan_runner.start(scan_image, pass_hooks=False, img=img, data_dir=self.ctx.data_dir,
                                      profile_name=self.ctx.get("vision_profile", "")):
            self.ring.set_busy(False)

    def _scan_done(self, out: dict) -> None:
        self.ring.set_busy(self.runner.running)
        hole, board = out["hole"], out["board"]
        read = out.get("read")
        if len(hole) < 2:
            msg = "Non trovo le tue carte"
            if read is not None and read.board:
                msg += " (board letto)"
            self._set_status(msg + ": inquadra il tavolo e riprova, o sceglile a mano", "danger")
            self.toast("Carte non trovate", "red")
            if read is not None and read.board and len(read.board) in (3, 4, 5) and self.ctx.hand.hole_cards():
                self.ctx.hand.set_all(self.ctx.hand.hole, read.board_cards)
            return
        self._found = {}
        if read is not None:
            for i, f in enumerate(read.hole):
                self._found[f"hole{i}"] = f
            for i, f in enumerate(read.board):
                self._found[f"board{i}"] = f
        prev_board = len(self.ctx.hand.board_cards())
        prev_hole = set(self.ctx.hand.hole_cards())
        self.ctx.hand.set_all(hole, board)
        src = "profilo calibrato" if out["source"] == "profile" else "lettura automatica"
        conf = ""
        if read is not None and read.min_confidence < 0.6:
            conf = " · controlla le carte"
        self._set_status(f"✓ {len(hole) + len(board)} carte ({src}, {out['elapsed']:.2f} s){conf}", "success")
        if set(hole) != prev_hole:
            self.toast("Nuova mano!", "green")
        elif len(board) > prev_board:
            self.toast({3: "Flop!", 4: "Turn!", 5: "River!"}.get(len(board), "Board"), "gold")

    # drag & drop images
    def dragEnterEvent(self, e) -> None:  # noqa: N802
        md = e.mimeData()
        if md.hasImage() or md.hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e) -> None:  # noqa: N802
        md = e.mimeData()
        if md.hasImage():
            self.process_image(qimage_to_bgr(QImage(md.imageData())))
        elif md.hasUrls():
            from vision.capture import load_image

            try:
                self.process_image(load_image(md.urls()[0].toLocalFile()))
            except ValueError as exc:
                self._set_status(str(exc), "danger")

    # ------------------------------------------------------------ analysis
    def _inputs_changed(self, *_a) -> None:
        self.ctx.set("table_opponents", self.opponents.value())
        self.ctx.set("table_style", STYLE_KEYS[self.style_seg.index()])
        self.ctx.set("table_bb", self.bb.value())
        self.tracker.set_big_blind(self.bb.value())
        self._debounce.start()

    def situation(self) -> Situation | None:
        h = self.ctx.hand
        hole, board = h.hole_cards(), h.board_cards()
        if len(hole) != 2 or h.board_has_gaps() or len(board) not in (0, 3, 4, 5):
            return None
        return Situation(hole, board, opponents=self.opponents.value(),
                         pot=self.pot.value() or None, to_call=self.to_call.value(),
                         big_blind=self.bb.value(), style=STYLE_KEYS[self.style_seg.index()])

    def shutdown(self) -> None:
        """Stop timers and background work (window closing)."""
        self._closing = True
        self._debounce.stop()
        for r in (self.runner, self.scan_runner):
            if r.running:
                r.cancel()
                r.wait(5000)

    def analyse(self) -> None:
        if getattr(self, "_closing", False):
            return
        sit = self.situation()
        if sit is None:
            self._idle()
            return
        ev = self.tracker.update_cards(list(sit.hole), list(sit.board))
        if ev == "new_hand":
            self._street_eq = [None] * 4
            self._reset_inputs()
            sit.pot, sit.to_call = None, 0.0
            self.ctx.set("table_session_id", self.tracker.table.id if self.tracker.table else 0)
        self._update_badge()
        if self.runner.running:
            self._pending = True
            self.runner.cancel()
            return
        self._sit = sit
        self.runner.start(advise, sit=sit, iterations=20_000)

    def _runner_state(self, running: bool) -> None:
        self.ring.set_busy(running or self.scan_runner.running)
        if not running and self._pending and not getattr(self, "_closing", False):
            self._pending = False
            QTimer.singleShot(0, self.analyse)

    def _idle(self) -> None:
        h = self.ctx.hand
        if h.board_has_gaps():
            msg = "Il board va riempito da sinistra (flop, turn, river)"
        elif len(h.board_cards()) in (1, 2):
            msg = "Servono almeno 3 carte sul board"
        else:
            msg = "Scansiona il tavolo o tocca le carte per sceglierle"
        self.banner.set_action("idle", "PRONTO", msg, animate=False)
        self.ring.set_value(None)
        self.prob_bar.set_values(0, 0, 0)
        for chip in (self.chip_outs, self.chip_next, self.chip_river, self.chip_need):
            chip.set_value("—")
        self.hand_name.setText("")
        self.reasons.setText("—")
        self.track.set_state(-1, [None] * 4)
        for c in self.hole_cards + self.board_cards:
            c.set_highlight(False)

    def _advice_failed(self, msg: str) -> None:
        self.banner.set_action("idle", "ERRORE", msg)

    def _advice_ready(self, adv: Advice) -> None:
        if self.situation() is None:
            return
        self.advice = adv
        street_i = STREET_INDEX[len(self.ctx.hand.board_cards())]
        self._street_eq[street_i] = adv.equity
        for j in range(street_i + 1, 4):
            self._street_eq[j] = None
        size = ""
        badge = {"preflop": "PREFLOP", "flop": "FLOP", "turn": "TURN", "river": "RIVER"}[adv.street]
        self.banner.set_action(adv.tone, adv.title + size, adv.detail, badge=badge, clarity=adv.clarity)
        self.ring.set_value(adv.equity, adv.fair_share)
        lose = max(0.0, 1 - adv.win - adv.tie)
        self.prob_bar.set_values(adv.win, adv.tie, lose)
        self.chip_outs.set_value(str(adv.outs) if adv.outs is not None else "—")
        self.chip_next.set_value(f"{adv.p_next * 100:.0f}%" if adv.p_next is not None else "—")
        self.chip_river.set_value(f"{adv.p_river * 100:.0f}%" if adv.p_river is not None and adv.street == "flop"
                                  else ("—" if adv.p_next is None else f"{adv.p_next * 100:.0f}%"))
        self.chip_need.set_value(f"{adv.required * 100:.0f}%" if adv.required is not None else "—")
        self.hand_name.setText(f"{adv.hand_label} · {adv.strength_label}")
        self.reasons.setText("<br>".join(f"<b style='color:#ffd76a'>›</b> {r}" for r in adv.reasons))
        self.track.set_state(street_i, self._street_eq)
        # highlight the cards that make the best hand
        best = set()
        if len(self.ctx.hand.board_cards()) >= 3:
            a = analyze(self.ctx.hand.hole_cards(), self.ctx.hand.board_cards())
            if a.category >= HandCategory.ONE_PAIR:
                best = set(a.best_five) - set(a.kickers)
        for c in self.hole_cards + self.board_cards:
            c.set_highlight(c.card in best)
        self.tracker.record_advice(adv.equity, adv.title, adv.detail)
        self._refresh_recent()

    def _refresh_recent(self) -> None:
        hist = self.tracker.history[:5]
        if not hist:
            self.recent.setText("Nessuna mano ancora")
            return
        lines = []
        for h in hist:
            last = h.streets[-1] if h.streets else None
            act = f" → <b>{last.action}</b>" if last and last.action else ""
            eq = f" ({last.equity * 100:.0f}%)" if last and last.equity is not None else ""
            board = f" · {cards_str(h.board, '')}" if h.board else ""
            lines.append(f"<b style='color:#ffd76a'>#{h.number}</b> {cards_str(h.hole, '')}{board}{act}{eq}")
        self.recent.setText("<br>".join(lines))
