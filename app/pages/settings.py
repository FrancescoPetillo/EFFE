"""Settings & about page."""

from __future__ import annotations

from PySide6.QtCore import QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QCheckBox, QSpinBox, QWidget

from app import __version__
from app.components.common import Card, ScrollPage, Segmented, button, label, row
from app.state import AppContext

THEMES = ("system", "light", "dark")


class SettingsPage(ScrollPage):
    theme_selected = Signal(str)
    on_top_toggled = Signal(bool)

    def __init__(self, ctx: AppContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.ctx = ctx
        self.add(label("Impostazioni", "title"))

        look = Card("Aspetto")
        self.theme = Segmented(["Sistema", "Chiaro", "Scuro"])
        self.theme.set_index(THEMES.index(ctx.get("theme", "dark")))
        self.theme.changed.connect(lambda i: self.theme_selected.emit(THEMES[i]))
        look.add(self.theme)
        self.on_top = QCheckBox("Sempre in primo piano")
        self.on_top.setChecked(ctx.get("always_on_top", True))
        self.on_top.toggled.connect(self.on_top_toggled)
        look.add(self.on_top)
        self.add(look)

        calc = Card("Calcolo")
        self.iters = QSpinBox()
        self.iters.setRange(1000, 5_000_000)
        self.iters.setSingleStep(10_000)
        self.iters.setGroupSeparatorShown(True)
        self.iters.setValue(ctx.get("mc_iterations", 100_000))
        self.iters.valueChanged.connect(lambda v: ctx.set("mc_iterations", v))
        self.exact = QSpinBox()
        self.exact.setRange(10_000, 50_000_000)
        self.exact.setSingleStep(100_000)
        self.exact.setGroupSeparatorShown(True)
        self.exact.setValue(ctx.get("exact_limit", 600_000))
        self.exact.valueChanged.connect(lambda v: ctx.set("exact_limit", v))
        calc.add(row(label("Simulazioni Monte Carlo predefinite", "muted"), None, self.iters))
        calc.add(row(label("Limite enumerazione esatta (valutazioni)", "muted"), None, self.exact))
        calc.add(label("In modalità Auto EFFE usa l'enumerazione esatta quando richiede al massimo questo "
                       "numero di valutazioni, altrimenti Monte Carlo.", "muted", wrap=True))
        self.add(calc)

        data = Card("Dati locali")
        data.add(label(str(ctx.data_dir), "muted", wrap=True))
        data.add(row(button("Apri cartella dati",
                            slot=lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(ctx.data_dir)))), None))
        data.add(label("Database, range, profili di calibrazione e template restano su questo computer. "
                       "EFFE non usa servizi cloud, API esterne né intelligenza artificiale.", "muted", wrap=True))
        self.add(data)

        about = Card("Info")
        about.add(label(f"<b>EFFE</b> {__version__} — Poker Analysis & Study Software", wrap=True))
        about.add(label("Strumento di studio e simulazione per Texas Hold'em No-Limit. Non fornisce "
                        "suggerimenti automatici durante partite online e non si integra con le poker room. "
                        "Rispetta i regolamenti delle piattaforme su cui giochi.", "muted", wrap=True))
        self.add(about)
        self.finish()
