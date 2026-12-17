"""Regenerate EFFE's bundled default card templates (vision/templates/default)."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from vision.card_detector import generate_default_templates  # noqa: E402

if __name__ == "__main__":
    out = ROOT / "vision" / "templates" / "default"
    n = generate_default_templates(out)
    print(f"{n} template generati in {out}")
