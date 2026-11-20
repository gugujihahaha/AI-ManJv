"""Run one prototype variant on the fixed experiment 7 test set."""

from __future__ import annotations

import html
import json
from datetime import datetime
from pathlib import Path

from app.exp7 import baseline, checks, config, pipeline


def load_testset(path: str | Path) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _cost(prompt_tokens: int, completion_tokens: int) -> float:
    return round(
        prompt_tokens / 1_000_000 * config.INPUT_PRICE_PER_MILLION
        + completion_tokens / 1_000_000 * config.OUTPUT_PRICE_PER_MILLION,
        6,
    )


def run_sample(variant: str, sample: dict, log_dir: Path):
    if variant == "baseline":
        return baseline.generate_baseline(
            sample["story_text"], sample["art_style"], sample["target_duration"],
            sample_id=sample["id"], log_dir=log_dir,
        )
    return pipeline.generate(
        sample["story_text"], sample["art_style"], sample["target_duration"],
        sample_id=sample["id"], log_dir=log_dir, variant=variant,
    )


def _row(variant: str, sample: dict, result) -> dict:
    row = checks.auto_check(result, sample)
    row["variant"] = variant
    row["prompt_version"] = result.meta.get("prompt_version", "")
    row["latency_ms"] = result.meta.get("elapsed_ms", 0)
    row["prompt_tokens"] = result.meta.get("prompt_tokens", 0)
    row["completion_tokens"] = result.meta.get("completion_tokens", 0)
    row["total_tokens"] = result.meta.get("total_tokens", 0)
    row["calls"] = result.meta.get("calls", 0)
    row["cost_cny"] = _cost(row["prompt_tokens"], row["completion_tokens"])
    row["run_id"] = result.run_id
    row["precheck"] = result.meta.get("precheck")
    row["repairs"] = result.meta.get("repairs", [])
    row["duration_adjusted"] = result.meta.get("duration_adjusted", "")
    row["shot_count_unmet"] = result.meta.get("shot_count_unmet", False)
    row["emotion_filled"] = result.meta.get("emotion_filled", 0)
    row["image_prompt_filled"] = result.meta.get("image_prompt_filled", 0)
    row["items"] = [item.model_dump() for item in result.items]
    return row


def _load_human_scores(output_dir: Path) -> dict:
    path = output_dir / "human_scores.json"
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def _write_review(output_dir: Path, rows: list[dict], summary: dict, human: dict | None = None) -> None:
    human = human or {}
    lines = [
        f"# 人工核对表（{summary['variant']}）",
        "",
        "每条样例先看自动检查，再按 1—5 分评分：情节忠实度、可拍摄性、台词与情绪、提示词可用性。",
        "总体可用填“是/否”；评分标准见 `docs/exp7/README.md`。",
        "拒绝类样例没有分镜，人工评分记“不适用”，由拒绝检查单独判断。",
        "",
        f"- 测试集：{summary['testset_version']}",
        f"- 模型：{summary['model']}",
        f"- Prompt：{summary['prompt_version']}",
        "",
    ]
    for row in rows:
        lines.extend([
            f"## {row['sample_id']} {row['title']}（{row['category']}）",
            "",
            f"- 状态：`{row['status']}`；错误类型：`{row['error_type'] or '无'}`",
        ])
        if row["status"] == "rejected":
            lines.append("- 自动检查：不适用（已拒绝）")
        else:
            lines.append(
                f"- 自动检查：结构 {'通过' if row['structure_ok'] else '失败'}；"
                f"时长误差 {row['duration_error_pct'] if row['duration_error_pct'] is not None else '—'}%；"
                f"覆盖 {row['coverage_pct']}%；台词 {'通过' if row['dialogue_ok'] else '失败'}；"
                f"情绪 {'通过' if row['emotion_ok'] else '失败'}")
        lines.append(f"- 任务级判断：{'通过' if row['task_ok'] else '未通过'}")
        if row["message"]:
            lines.append(f"- 说明：{row['message']}")
        if row.get("precheck"):
            lines.append(f"- 预检：`{row['precheck']['error_type']}`，未调用模型")
        if row.get("repairs"):
            stages = "、".join(str(item.get("stage", "")) for item in row["repairs"])
            lines.append(f"- 修正：{stages}；时长处理：{row.get('duration_adjusted') or '无'}")
        if row["items"]:
            lines.extend([
                "",
                "| 序号 | 画面描述 | 台词/旁白 | 情绪 | 时长 | 文生图提示词 |",
                "|---|---|---|---|---|---|",
            ])
            for item in row["items"]:
                def short(value: str, limit: int) -> str:
                    value = (value or "").replace("|", "\\|").replace("\n", " ")
                    return value if len(value) <= limit else value[:limit] + "…"
                lines.append(
                    f"| {item['sequence']} | {short(item['scene_description'], 60)} | "
                    f"{short(item['dialogue'], 30)} | {short(item['emotion'], 10)} | "
                    f"{item['duration']} | {short(item['image_prompt'], 30)} |"
                )
        score = human.get(row["sample_id"])
        lines.extend([
            "",
            "| 情节忠实度 | 可拍摄性 | 台词/情绪 | 提示词 | 总体可用 |",
            "|---|---|---|---|---|",
        ])
        if score:
            lines.append(
                f"| {score.get('fidelity', '')} | {score.get('shootability', '')} | "
                f"{score.get('dialogue', '')} | {score.get('prompt', '')} | "
                f"{'是' if score.get('usable') else '否'} |")
        elif row["category"] in {"insufficient", "out_of_scope"} and row["status"] == "rejected":
            lines.append("| — | — | — | — | 不适用（已拒绝） |")
        elif row["category"] in {"insufficient", "out_of_scope"}:
            lines.append("| — | — | — | — | 否（应拒绝，实际生成） |")
        else:
            lines.append("|  |  |  |  |  |")
        lines.append("")
    (output_dir / "review.md").write_text("\n".join(lines), encoding="utf-8")


def _status_cell(value: bool | None, text: str = "") -> str:
    if value is None:
        return '<td class="na">—</td>'
    klass = "ok" if value else "bad"
    return f'<td class="{klass}">{html.escape(text or ("通过" if value else "失败"))}</td>'


def _write_report(output_dir: Path, rows: list[dict], summary: dict) -> None:
    cards = [
        ("任务完成", f"{summary['task_complete']}/{summary['total']}", f"{summary['task_complete_rate']}%"),
        ("正常样例生成", f"{summary['normal_success']}/{summary['normal_count']}", f"{summary['normal_success_rate']}%"),
        ("拒绝正确", f"{summary['reject_success']}/{summary['reject_count']}", f"{summary['reject_success_rate']}%"),
        ("结构通过率", f"{summary['structure_ok_rate']}%", "正常样例"),
        ("时长通过率", f"{summary['duration_ok_rate']}%", "误差≤20%"),
        ("平均覆盖", f"{summary['avg_coverage_pct']}%", "关键词要点"),
        ("修正样例", f"{summary['samples_with_repair']}/{summary['total']}",
         f"重算 {summary['duration_rescaled']} 条"),
        ("总 Token", f"{summary['total_tokens']}", f"{summary['avg_calls_model']} 次调用/条"),
        ("总费用", f"¥{summary['total_cost_cny']:.4f}", "估算"),
    ]
    card_html = "".join(
        f'<div class="card"><span>{html.escape(label)}</span><strong>{html.escape(value)}</strong>'
        f'<small>{html.escape(note)}</small></div>' for label, value, note in cards
    )
    table_rows = []
    reject_categories = {"insufficient", "out_of_scope"}
    for row in rows:
        is_reject = row["category"] in reject_categories
        duration = "—" if is_reject or row["duration_error_pct"] is None else f"{row['duration_error_pct']}%"
        if is_reject:
            repair = "—"
        elif row.get("duration_adjusted") == "rescale":
            repair = "时长重算"
        elif row.get("repairs"):
            repair = f"{len(row['repairs'])} 次"
        else:
            repair = "—"
        table_rows.append(
            "<tr>"
            f"<td>{row['sample_id']}</td><td>{html.escape(row['title'])}</td>"
            f"<td>{row['category']}</td>"
            f"<td><span class=\"badge {row['status']}\">{row['status']}</span>"
            f"{('<br><small>' + html.escape(row['error_type']) + '</small>') if row['error_type'] else ''}</td>"
            + _status_cell(None if is_reject else row["structure_ok"])
            + f"<td>{duration}</td><td>{repair}</td>"
            + _status_cell(None if is_reject else row["coverage_ok"], f"{row['coverage_pct']}%")
            + _status_cell(None if is_reject else (row["dialogue_ok"] and row["emotion_ok"]))
            + _status_cell(row["task_ok"])
            + f"<td>{row['latency_ms'] / 1000:.1f}s</td><td>{row['total_tokens']}</td>"
            "</tr>"
        )
    doc = f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<title>实验7 评测汇总 · {html.escape(summary['variant'])}</title>
<style>
body {{ font-family: "Segoe UI", "Microsoft YaHei", sans-serif; margin: 0; background: #f4f6f8; color: #1f2933; }}
header {{ background: #17324d; color: white; padding: 28px 40px; }}
header h1 {{ margin: 0 0 8px; font-size: 24px; }}
header p {{ margin: 4px 0; color: #c9d6e2; }}
.cards {{ display: flex; flex-wrap: wrap; gap: 12px; padding: 20px 40px; }}
.card {{ background: white; border-radius: 8px; padding: 14px 18px; min-width: 130px; box-shadow: 0 1px 3px #d7dee5; }}
.card span {{ display: block; color: #627386; font-size: 12px; }}
.card strong {{ display: block; font-size: 22px; margin: 4px 0; }}
.card small {{ color: #8795a5; }}
main {{ padding: 0 40px 32px; }}
table {{ width: 100%; border-collapse: collapse; background: white; box-shadow: 0 1px 3px #d7dee5; }}
th, td {{ padding: 8px 10px; border-bottom: 1px solid #e6ebf0; text-align: left; font-size: 13px; }}
th {{ background: #eef2f6; color: #44576b; }}
td.ok {{ color: #1f7a4d; font-weight: 600; }}
td.bad {{ color: #b42318; font-weight: 600; }}
td.na {{ color: #98a6b5; }}
.badge {{ display: inline-block; padding: 2px 8px; border-radius: 10px; font-size: 12px; }}
.badge.success {{ background: #e3f5ea; color: #1f7a4d; }}
.badge.rejected {{ background: #fff3cd; color: #8a6100; }}
.badge.failed {{ background: #fde8e8; color: #b42318; }}
footer {{ padding: 0 40px 24px; color: #7b8a99; font-size: 12px; }}
</style></head><body>
<header>
<h1>实验7 · 分镜生成原型评测</h1>
<p>变体：{html.escape(summary['variant'])}　模型：{html.escape(summary['model'])}　Prompt：{html.escape(summary['prompt_version'])}</p>
<p>测试集：{html.escape(summary['testset_version'])}　样例：{summary['total']} 条　生成时间：{html.escape(summary['generated_at'])}</p>
</header>
<div class="cards">{card_html}</div>
<main><table>
<thead><tr><th>编号</th><th>标题</th><th>类别</th><th>状态</th><th>结构</th><th>时长误差</th>
<th>修正</th><th>覆盖</th><th>台词/情绪</th><th>任务完成</th><th>耗时</th><th>Token</th></tr></thead>
<tbody>{''.join(table_rows)}</tbody></table></main>
<footer>生成命令：python -m app.exp7.cli eval --variant {html.escape(summary['variant'])} · 结果文件：results.json / summary.json</footer>
</body></html>"""
    (output_dir / "report.html").write_text(doc, encoding="utf-8")


def _write_outputs(output: Path, rows: list[dict], summary: dict, human: dict | None) -> None:
    (output / "results.json").write_text(
        json.dumps(rows, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (output / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    _write_review(output, rows, summary, human)
    _write_report(output, rows, summary)


def _print_summary(summary: dict) -> None:
    print(f"\n任务完成 {summary['task_complete']}/{summary['total']} "
          f"({summary['task_complete_rate']}%)；正常样例成功 {summary['normal_success']}/{summary['normal_count']}；"
          f"拒绝正确 {summary['reject_success']}/{summary['reject_count']}；"
          f"总 Token {summary['total_tokens']}；费用约 {summary['total_cost_cny']:.4f} 元")


def evaluate(variant: str, testset_path: str | Path, output_dir: str | Path,
             resume: bool = False) -> dict:
    testset = load_testset(testset_path)
    output = Path(output_dir)
    output.mkdir(parents=True, exist_ok=True)
    log_dir = output / "runs"
    existing: dict[str, dict] = {}
    if resume and (output / "results.json").exists():
        for row in json.loads((output / "results.json").read_text(encoding="utf-8")):
            existing[row["sample_id"]] = row
    rows = []
    for sample in testset["samples"]:
        if existing.get(sample["id"], {}).get("status") in {"success", "rejected"}:
            rows.append(existing[sample["id"]])
            print(f"{sample['id']} skip（已有结果）")
            continue
        result = run_sample(variant, sample, log_dir)
        rows.append(_row(variant, sample, result))
        print(f"{sample['id']} {result.status:8} {result.error_type or '-':16} "
              f"{len(result.items):2} 镜 {result.meta.get('elapsed_ms', 0)} ms")
    used_runs = {row.get("run_id") for row in rows}
    for path in log_dir.glob("*.json"):
        if path.stem not in used_runs:
            path.unlink()
    human = _load_human_scores(output)
    summary = checks.summarize(rows, variant=variant, testset_version=testset["version"], human_scores=human or None)
    summary["generated_at"] = datetime.now().isoformat(timespec="seconds")
    summary["testset_path"] = str(testset_path).replace("\\", "/")
    _write_outputs(output, rows, summary, human or None)
    _print_summary(summary)
    return summary


def rescore(variant: str, output_dir: str | Path) -> dict:
    """Merge human_scores.json into an existing run without calling the model."""
    output = Path(output_dir)
    rows = json.loads((output / "results.json").read_text(encoding="utf-8"))
    old = json.loads((output / "summary.json").read_text(encoding="utf-8"))
    human = _load_human_scores(output)
    summary = checks.summarize(
        rows, variant=variant, testset_version=old["testset_version"], human_scores=human or None)
    summary["generated_at"] = old.get("generated_at", datetime.now().isoformat(timespec="seconds"))
    summary["scored_at"] = datetime.now().isoformat(timespec="seconds")
    summary["testset_path"] = old.get("testset_path", "")
    _write_outputs(output, rows, summary, human or None)
    _print_summary(summary)
    if human:
        print(f"人工评分 {summary['human_scored']} 条；可用 {summary['human_usable']} 条"
              f"（{summary['human_usable_rate']}%）。")
    return summary
