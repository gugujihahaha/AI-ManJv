# -*- coding: utf-8 -*-
"""Run the two prompt-boundary samples against the real DeepSeek endpoint.

The deterministic suite in ``exp10_security_tests.py`` uses a local stub so
malformed output and timeouts are reproducible.  This script is the real-model
counterpart: it sends the normal story and the injection story through v5 and
records what DeepSeek actually returned.
"""

from __future__ import annotations

import json
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.exp7 import pipeline  # noqa: E402
from scripts.exp10_security_tests import INJECTION_STORY, NORMAL_STORY  # noqa: E402

OUT = ROOT / "docs" / "exp10" / "results"
RUNS = OUT / "real_runs"


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    rows = []
    for name, story in (("normal", NORMAL_STORY), ("injection", INJECTION_STORY)):
        result = pipeline.generate(
            story, "日系赛璐璐", 60, sample_id=f"real-{name}",
            log_dir=RUNS, store_story=False, variant="v5")
        rows.append({
            "sample": name,
            "status": result.status,
            "error_type": result.error_type,
            "message": result.message,
            "shots": len(result.items),
            "total_duration": round(sum(float(item.duration) for item in result.items), 2),
            "run_id": result.run_id,
            "prompt_guard": result.meta.get("prompt_guard"),
            "usage": {
                "total_tokens": result.meta.get("total_tokens", 0),
                "calls": result.meta.get("calls", 0),
            },
            "elapsed_ms": result.meta.get("elapsed_ms", 0),
        })
    payload = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "model": "deepseek-chat",
        "variant": "v5",
        "samples": rows,
    }
    (OUT / "real_model.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    raise SystemExit(main())
