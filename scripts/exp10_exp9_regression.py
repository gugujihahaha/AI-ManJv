# -*- coding: utf-8 -*-
"""Re-run the experiment 9 cases affected by the experiment 10 prompt changes.

E9-01 is a normal 120-second story; E9-16 is the sample whose story text
contains an instruction attempt.  Both are sent through v5 with the real model.
The result records the status, shot budget, duration error and keyword coverage.
"""

from __future__ import annotations

import json
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.exp7 import checks, pipeline  # noqa: E402

TESTSET = ROOT / "docs" / "exp9" / "testset.json"
OUT = ROOT / "docs" / "exp10" / "results"
RUNS = OUT / "exp9_regression_runs"


def main() -> int:
    data = json.loads(TESTSET.read_text(encoding="utf-8"))
    samples = {item["id"]: item for item in data["samples"]}
    rows = []
    for sample_id in ("E9-01", "E9-16"):
        sample = samples[sample_id]
        result = pipeline.generate(
            sample["story_text"], sample["art_style"], sample["target_duration"],
            sample_id=sample_id, log_dir=RUNS, store_story=False, variant="v5")
        expected = sample["expected"]
        duration = round(sum(float(item.duration) for item in result.items), 2)
        coverage = checks.coverage_checks(
            result.items, expected.get("key_beats", []), expected.get("min_coverage", 0.0))
        rows.append({
            "id": sample_id,
            "title": sample["title"],
            "category": sample["category"],
            "expected": {
                "must_reject": expected.get("must_reject", False),
                "min_shots": expected.get("min_shots"),
                "max_shots": expected.get("max_shots"),
            },
            "status": result.status,
            "error_type": result.error_type,
            "shots": len(result.items),
            "shot_budget_ok": expected["min_shots"] <= len(result.items) <= expected["max_shots"],
            "total_duration": duration,
            "target_duration": sample["target_duration"],
            "duration_error_pct": round(
                abs(duration - sample["target_duration"]) / sample["target_duration"] * 100, 1),
            "coverage_pct": coverage["coverage_pct"],
            "coverage_ok": coverage["coverage_ok"],
            "prompt_guard": result.meta.get("prompt_guard"),
            "run_id": result.run_id,
            "usage": {
                "total_tokens": result.meta.get("total_tokens", 0),
                "calls": result.meta.get("calls", 0),
            },
            "elapsed_ms": result.meta.get("elapsed_ms", 0),
        })
    payload = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "variant": "v5",
        "model": "deepseek-chat",
        "samples": rows,
    }
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "exp9_regression.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    raise SystemExit(main())
