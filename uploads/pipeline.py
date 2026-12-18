"""Import pipeline.

``Input → Parsing → Normalization → Hand Reconstruction → Validation → Analysis``

* **Parsing** reads the source format (EFFE text, PokerStars-style history,
  CSV, JSON, screenshot through EFFE's Vision module).
* **Normalization** rewrites every source as EFFE text notation: that text is
  what the user reviews and may correct on the validation screen.
* **Reconstruction** replays the text through the hand engine, which rejects
  illegal or inconsistent action sequences.
* **Validation** lists what is missing or doubtful.  Nothing is filled in:
  unknown cards, results or stacks stay unknown.
* **Analysis** happens after the user confirms and saves (``study.reference``).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from hands.store import hero_result, record_to_text
from table.config import TableError
from table.record import HandRecord, parse_text

from . import pokerstars, tabular

FORMAT_LABELS = {"effe-text": "Testo EFFE", "pokerstars": "Hand history (stile PokerStars)", "csv": "CSV",
                 "json": "JSON", "effe-hand": "JSON effe-hand", "screenshot": "Screenshot (Vision)"}
STAGES = ("Input", "Parsing", "Normalization", "Hand Reconstruction", "Validation", "Analysis")
IMAGE_SUFFIXES = (".png", ".jpg", ".jpeg", ".bmp", ".webp")


@dataclass
class Issue:
    level: str          # "error" | "warning" | "info"
    message: str


@dataclass
class ImportDraft:
    source_format: str
    text: str                                   # normalised EFFE notation (editable by the user)
    record: HandRecord | None = None
    issues: list[Issue] = field(default_factory=list)
    stages: dict[str, str] = field(default_factory=dict)     # stage -> "ok" | "error" | "pending"
    origin_name: str = ""
    extra: dict = field(default_factory=dict)   # e.g. vision confidences

    @property
    def ok(self) -> bool:
        return self.record is not None and not any(i.level == "error" for i in self.issues)

    @property
    def format_label(self) -> str:
        return FORMAT_LABELS.get(self.source_format, self.source_format)

    def summary(self) -> dict:
        """What was reconstructed, straight from the engine (``None`` = not available)."""
        if self.record is None:
            return {}
        rec = self.record
        cfg = rec.config
        eng = rec.engine()
        hero = cfg.seats[cfg.hero_seat]
        return {
            "players": cfg.n_players, "positions": cfg.positions, "names": [s.name for s in cfg.seats],
            "stacks": [s.stack for s in cfg.seats], "blinds": cfg.blind_level, "hero_position": cfg.hero_position,
            "hero_cards": hero.hole, "board": list(rec.board), "actions": len(rec.inputs), "pot": eng.pot,
            "complete": eng.complete, "result": hero_result(rec),
        }


def _validate(d: ImportDraft) -> ImportDraft:
    """Reconstruct from ``d.text`` and list missing information."""
    d.record = None
    d.issues = [i for i in d.issues if i.level == "info"]
    d.stages.update({"Hand Reconstruction": "pending", "Validation": "pending", "Analysis": "pending"})
    try:
        rec = parse_text(d.text, source="real")
    except (TableError, ValueError) as exc:
        d.stages["Hand Reconstruction"] = "error"
        d.issues.append(Issue("error", str(exc)))
        return d
    if "played_at" in d.extra:
        rec.played_at = d.extra["played_at"]
    d.record = rec
    d.stages["Hand Reconstruction"] = "ok"
    cfg = rec.config
    eng = rec.engine()
    if cfg.seats[cfg.hero_seat].hole is None:
        d.issues.append(Issue("warning", "Carte dell'hero mancanti: la mano si può salvare ma non analizzare."))
    if not rec.inputs:
        d.issues.append(Issue("error", "Nessuna azione: una mano senza azioni non può essere salvata."))
    reached = max((int(a.street) for a in eng.actions), default=0)
    need = (0, 3, 4, 5)[min(reached, 3)]
    if len(rec.board) < need:
        d.issues.append(Issue("error", f"Board incompleto: {len(rec.board)} carte, ne servono {need}."))
    if not eng.complete:
        d.issues.append(Issue("warning", "La mano non è completa (qualcuno deve ancora agire): risultato sconosciuto."))
    elif hero_result(rec) is None:
        d.issues.append(Issue("warning", "Risultato non determinabile: mancano le carte degli avversari allo "
                                         "showdown o la riga 'winner:'. Resta sconosciuto."))
    d.stages["Validation"] = "error" if any(i.level == "error" for i in d.issues) else "ok"
    return d


def revalidate(draft: ImportDraft, text: str) -> ImportDraft:
    """Re-run reconstruction and validation after the user edited the normalised text."""
    draft.text = text
    return _validate(draft)


def _draft(fmt: str, text: str, name: str, infos: list[str] | None = None, extra: dict | None = None) -> ImportDraft:
    d = ImportDraft(fmt, text, origin_name=name, extra=extra or {},
                    stages={"Input": "ok", "Parsing": "ok", "Normalization": "ok"})
    # a default standing in for a field missing from the source is a warning: the user must check it
    d.issues = [Issue("warning" if m.startswith("Campo non presente") else "info", m) for m in (infos or [])]
    return _validate(d)


def _failed(fmt: str, raw: str, name: str, message: str) -> ImportDraft:
    return ImportDraft(fmt, raw, None, [Issue("error", message)],
                       {"Input": "ok", "Parsing": "error", "Normalization": "pending",
                        "Hand Reconstruction": "pending", "Validation": "pending", "Analysis": "pending"}, name)


def detect_format(text: str, suffix: str = "") -> str:
    t = text.lstrip()
    suffix = suffix.lower()
    if suffix == ".csv":
        return "csv"
    if suffix == ".json" or t.startswith(("{", "[")):
        return "json"
    if pokerstars.looks_like(text):
        return "pokerstars"
    first = t.splitlines()[0].lower() if t else ""
    if "preflop" in first and ("," in first or ";" in first or "\t" in first):
        return "csv"
    return "effe-text"


def import_text(text: str, name: str = "", suffix: str = "") -> list[ImportDraft]:
    """Parse pasted text or a text file: one draft per hand found."""
    if not text.strip():
        return [_failed("effe-text", text, name, "Nessun contenuto da importare")]
    fmt = detect_format(text, suffix)
    drafts: list[ImportDraft] = []
    if fmt == "pokerstars":
        for chunk in pokerstars.split_hands(text) or [text]:
            try:
                rec, warns = pokerstars.parse(chunk)
            except (TableError, ValueError, AttributeError) as exc:
                drafts.append(_failed(fmt, chunk, name, str(exc) or "Hand history non leggibile"))
                continue
            drafts.append(_draft(fmt, record_to_text(rec), name, warns, {"played_at": rec.played_at}))
    elif fmt in ("csv", "json"):
        try:
            rows = tabular.read_csv(text) if fmt == "csv" else tabular.read_json(text)
        except TableError as exc:
            return [_failed(fmt, text, name, str(exc))]
        for row in rows:
            if row.get("format") == "effe-hand":
                try:
                    rec = HandRecord.from_dict(row)
                except (TableError, ValueError, KeyError) as exc:
                    drafts.append(_failed("effe-hand", str(row), name, str(exc)))
                    continue
                drafts.append(_draft("effe-hand", record_to_text(rec), name, extra={"played_at": rec.played_at}))
                continue
            norm, missing = tabular.row_to_text(row)
            infos = [f"Campo non presente nel file: {m} (usato il valore predefinito indicato nel testo, "
                     f"da verificare)" for m in missing if m not in ("carte dell'hero",)]
            extra = {"played_at": str(row["played_at"])} if row.get("played_at") else {}
            drafts.append(_draft(fmt, norm, name, infos, extra))
        if not drafts:
            drafts.append(_failed(fmt, text, name, "Nessuna mano trovata nel file"))
    else:
        import re
        chunks = [c for c in re.split(r"(?m)^\s*(?:-{3,}|={3,})\s*$", text) if c.strip()]
        for chunk in chunks:
            drafts.append(_draft("effe-text", chunk.strip() + "\n", name))
    return drafts


def import_file(path: str | Path) -> list[ImportDraft]:
    path = Path(path)
    if path.suffix.lower() in IMAGE_SUFFIXES:
        from .screenshot import import_image
        return [import_image(path)]
    try:
        text = path.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError:
        text = path.read_text(encoding="latin-1")
    except OSError as exc:
        return [_failed("effe-text", "", path.name, f"File non leggibile: {exc}")]
    return import_text(text, path.name, path.suffix)
