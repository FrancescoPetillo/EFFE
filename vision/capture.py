"""Local image acquisition: screenshots (MSS) and image files.

Nothing is ever sent over the network.  Captures are triggered manually by
the user; EFFE does not run a background capture loop.
"""

from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np


def _mss():
    import mss

    factory = getattr(mss, "MSS", None) or mss.mss  # mss >= 10 renamed the factory
    return factory()


def list_monitors() -> list[dict]:
    """Monitors as reported by MSS (index 0 = all monitors combined)."""
    import mss

    with _mss() as sct:
        return [dict(m) for m in sct.monitors]


def grab_screen(monitor: int = 1, region: dict | None = None) -> np.ndarray:
    """Screenshot as a BGR ``numpy`` array.

    ``region`` = ``{"left", "top", "width", "height"}`` in absolute pixels;
    when omitted the whole ``monitor`` is captured.
    """
    import mss

    with _mss() as sct:
        target = region or sct.monitors[monitor]
        shot = sct.grab(target)
        img = np.asarray(shot)[:, :, :3]  # BGRA -> BGR
        return np.ascontiguousarray(img)


def load_image(path: str | Path) -> np.ndarray:
    """Read an image (supports non-ASCII Windows paths)."""
    try:
        data = np.fromfile(str(path), dtype=np.uint8)
    except OSError as exc:
        raise ValueError(f"Impossibile leggere l'immagine: {path}") from exc
    img = cv2.imdecode(data, cv2.IMREAD_COLOR) if data.size else None
    if img is None:
        raise ValueError(f"Impossibile leggere l'immagine: {path}")
    return img


def save_image(img: np.ndarray, path: str | Path) -> None:
    ext = Path(path).suffix or ".png"
    ok, buf = cv2.imencode(ext, img)
    if not ok:
        raise ValueError(f"Impossibile salvare l'immagine: {path}")
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    buf.tofile(str(path))
