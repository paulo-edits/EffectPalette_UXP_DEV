"""Shared isolated environment setup for companion unit tests.

Keeps off-host tests away from the developer's real log directory and live
companion/data catalogs (which otherwise hold thousands of effects/presets and
make every QtEffectPalette boot rebuild huge trigram indices).
"""

from __future__ import annotations

import atexit
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

COMPANION_DIR = Path(__file__).resolve().parent.parent
if str(COMPANION_DIR) not in sys.path:
    sys.path.insert(0, str(COMPANION_DIR))

_SEED_EFFECTS = {
    "effects": [
        {"name": "Gaussian Blur", "category": "Blur & Sharpen", "type": "video"},
        {"name": "Directional Blur", "category": "Blur & Sharpen", "type": "video"},
        {"name": "Parametric EQ", "category": "Audio", "type": "audio"},
    ]
}


def ensure_isolated_test_env() -> None:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

    if not os.environ.get("FX_PALETTE_LOG_DIR"):
        log_tmp = tempfile.mkdtemp(prefix="fxpalette-tests-log-")
        os.environ["FX_PALETTE_LOG_DIR"] = log_tmp
        atexit.register(shutil.rmtree, log_tmp, True)

    if not os.environ.get("FX_PALETTE_DATA_DIR"):
        data_tmp = tempfile.mkdtemp(prefix="fxpalette-tests-data-")
        (Path(data_tmp) / "uxp_effects.json").write_text(
            json.dumps(_SEED_EFFECTS), encoding="utf-8"
        )
        os.environ["FX_PALETTE_DATA_DIR"] = data_tmp
        atexit.register(shutil.rmtree, data_tmp, True)
