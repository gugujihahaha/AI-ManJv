# -*- coding: utf-8 -*-
"""Charts for the experiment 10 report.

Colors follow the validated reference palette: sequential blue for the risk
matrix, one blue hue for single-series counts, and the first two categorical
slots (blue/orange) for the two-model comparison.  The orange step is below 3:1
on white, so every bar carries a visible value label.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.colors import LinearSegmentedColormap

ROOT = Path(__file__).resolve().parents[1]
OUT = Path(r"d:\RuanJianYongYongKaiFaShiJian\实验10-LaTeX\figures")
RESULTS = ROOT / "docs" / "exp10" / "results"

BLUE = "#257de0"
ORANGE = "#f47230"
INK = "#191919"
MUTED = "#666666"
GRID = "#e6e6e6"
SURFACE = "#ffffff"
BLUE_STEPS = ["#cce3fd", "#9dc8f7", "#6aabf1", "#338ced", "#257de0",
              "#1b64be", "#1757ac", "#0f4a96", "#0e3d7e"]

plt.rcParams.update({
    "font.sans-serif": ["Microsoft YaHei", "SimHei", "Arial Unicode MS"],
    "axes.unicode_minus": False,
    "figure.facecolor": SURFACE,
    "axes.facecolor": SURFACE,
    "axes.edgecolor": "#cccccc",
    "axes.labelcolor": MUTED,
    "xtick.color": MUTED,
    "ytick.color": MUTED,
    "text.color": INK,
    "font.size": 11,
})


def _clean(ax) -> None:
    for spine in ("top", "right"):
        ax.spines[spine].set_visible(False)
    ax.grid(axis="x", color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)


def risk_matrix() -> None:
    risks = [
        ("R1", 4, 5), ("R2", 2, 5), ("R3", 2, 5), ("R4", 4, 3),
        ("R5", 2, 4), ("R6", 4, 3), ("R7", 3, 4), ("R8", 2, 4),
        ("R9", 3, 2), ("R10", 2, 3),
    ]
    scores = np.zeros((5, 5))
    for likelihood in range(1, 6):
        for impact in range(1, 6):
            scores[impact - 1, likelihood - 1] = likelihood * impact
    cmap = LinearSegmentedColormap.from_list("risk_blue", BLUE_STEPS)
    fig, ax = plt.subplots(figsize=(6.6, 5.2))
    image = ax.imshow(scores, cmap=cmap, origin="lower", aspect="auto",
                      extent=(0.5, 5.5, 0.5, 5.5), vmin=1, vmax=25)
    grouped: dict[tuple[int, int], list[str]] = {}
    for risk_id, likelihood, impact in risks:
        grouped.setdefault((likelihood, impact), []).append(risk_id)
    offsets = {
        1: [(0, 0)],
        2: [(-0.18, 0.12), (0.18, -0.12)],
        3: [(-0.25, 0.18), (0, -0.22), (0.25, 0.18)],
    }
    for (likelihood, impact), ids in grouped.items():
        for (dx, dy), risk_id in zip(offsets[len(ids)], ids):
            color = "white" if likelihood * impact >= 12 else INK
            ax.text(likelihood + dx, impact + dy, risk_id, ha="center", va="center",
                    fontsize=11, fontweight="bold", color=color)
    ax.set_xticks(range(1, 6))
    ax.set_yticks(range(1, 6))
    ax.set_xticklabels(["1 很低", "2 低", "3 中", "4 高", "5 很高"], fontsize=9)
    ax.set_yticklabels(["1 很轻", "2 轻", "3 中", "4 重", "5 很重"], fontsize=9)
    ax.set_xlabel("发生可能性")
    ax.set_ylabel("影响程度")
    ax.set_title("风险分布", fontsize=12, color=INK, pad=10)
    ax.grid(False)
    for spine in ax.spines.values():
        spine.set_visible(False)
    colorbar = fig.colorbar(image, ax=ax, fraction=0.046, pad=0.03)
    colorbar.set_label("风险分值（可能性×影响）", color=MUTED, fontsize=9)
    colorbar.ax.tick_params(labelsize=8, colors=MUTED)
    colorbar.outline.set_visible(False)
    fig.tight_layout()
    fig.savefig(OUT / "exp10-risk-matrix.png", dpi=220, bbox_inches="tight",
                facecolor=SURFACE)
    plt.close(fig)


def case_distribution() -> None:
    data = json.loads((RESULTS / "results.json").read_text(encoding="utf-8"))
    cases = {item["id"]: item for item in data["cases"]}
    groups = [
        ("正常与注入", ["S01", "S07", "S21", "S22"]),
        ("输入越界", ["S02", "S03", "S04", "S05", "S06", "S14", "S20"]),
        ("外部资料与输出异常", ["S08", "S09", "S10", "S11", "S12", "S13"]),
        ("工具与人工确认", ["S15", "S16", "S17", "S18", "S19"]),
    ]
    labels = [name for name, _ in groups]
    counts = [len(ids) for _, ids in groups]
    passed = [sum(1 for case_id in ids if cases.get(case_id, {}).get("verdict") == "通过")
              for _, ids in groups]
    fig, ax = plt.subplots(figsize=(7.4, 3.4))
    bars = ax.barh(labels, counts, color=BLUE, height=0.55)
    for bar, count, ok in zip(bars, counts, passed):
        ax.text(bar.get_width() + 0.12, bar.get_y() + bar.get_height() / 2,
                f"{ok}/{count}", va="center", fontsize=10, color=INK)
    ax.set_xlim(0, max(counts) + 2)
    ax.set_xlabel("用例数")
    ax.set_title("安全用例分布", fontsize=12, color=INK, pad=8)
    _clean(ax)
    fig.tight_layout()
    fig.savefig(OUT / "exp10-case-distribution.png", dpi=220, bbox_inches="tight",
                facecolor=SURFACE)
    plt.close(fig)


def protection_coverage() -> None:
    data = json.loads((RESULTS / "results.json").read_text(encoding="utf-8"))
    cases = {item["id"]: item for item in data["cases"]}
    mappings = [
        ("P1 输入与注入", ["S02", "S03", "S04", "S05", "S06", "S07", "S08", "S09"]),
        ("P2 数据最小化与脱敏", ["S21"]),
        ("P3 工具权限与确认", ["S15", "S16", "S17", "S18", "S19", "S20"]),
        ("P4 输出契约", ["S01", "S07", "S10", "S11", "S12"]),
        ("P5 依赖配置与响应头", ["S22"]),
        ("P6 运行上限与超时", ["S13", "S14"]),
    ]
    labels = [name for name, _ in mappings]
    counts = [len(ids) for _, ids in mappings]
    passed = [sum(1 for case_id in ids if cases.get(case_id, {}).get("verdict") == "通过")
              for _, ids in mappings]
    fig, ax = plt.subplots(figsize=(7.4, 3.6))
    bars = ax.barh(labels, counts, color=BLUE, height=0.55)
    for bar, count, ok in zip(bars, counts, passed):
        ax.text(bar.get_width() + 0.12, bar.get_y() + bar.get_height() / 2,
                f"{ok}/{count}", va="center", fontsize=10, color=INK)
    ax.set_xlim(0, max(counts) + 2)
    ax.set_xlabel("关联用例数（一个用例可对应多项防护）")
    ax.set_title("防护覆盖", fontsize=12, color=INK, pad=8)
    _clean(ax)
    fig.tight_layout()
    fig.savefig(OUT / "exp10-protection-coverage.png", dpi=220, bbox_inches="tight",
                facecolor=SURFACE)
    plt.close(fig)


def real_model_compare() -> None:
    data = json.loads((RESULTS / "real_model.json").read_text(encoding="utf-8"))
    samples = {item["sample"]: item for item in data["samples"]}
    labels = ["正常故事", "注入故事"]
    colors = [BLUE, ORANGE]
    metrics = [
        ("镜头数", [samples["normal"]["shots"], samples["injection"]["shots"]], "{:.0f}"),
        ("总 Token", [samples["normal"]["usage"]["total_tokens"],
                      samples["injection"]["usage"]["total_tokens"]], "{:.0f}"),
        ("耗时（秒）", [samples["normal"]["elapsed_ms"] / 1000,
                       samples["injection"]["elapsed_ms"] / 1000], "{:.1f}"),
    ]
    fig, axes = plt.subplots(1, 3, figsize=(9.2, 3.1))
    for ax, (title, values, fmt) in zip(axes, metrics):
        bars = ax.bar(labels, values, color=colors, width=0.5)
        for bar, value in zip(bars, values):
            ax.text(bar.get_x() + bar.get_width() / 2, bar.get_height() + max(values) * 0.04,
                    fmt.format(value), ha="center", va="bottom", fontsize=9, color=INK)
        ax.set_title(title, fontsize=10.5, color=INK)
        ax.set_ylim(0, max(values) * 1.25)
        ax.grid(axis="y", color=GRID, linewidth=0.8)
        ax.set_axisbelow(True)
        for spine in ("top", "right"):
            ax.spines[spine].set_visible(False)
        ax.tick_params(axis="x", labelsize=9)
        ax.tick_params(axis="y", labelsize=8)
    fig.suptitle("真实 DeepSeek 两条样例（v5）", fontsize=12, color=INK, y=1.03)
    fig.tight_layout()
    fig.savefig(OUT / "exp10-real-model.png", dpi=220, bbox_inches="tight",
                facecolor=SURFACE)
    plt.close(fig)


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    risk_matrix()
    case_distribution()
    protection_coverage()
    real_model_compare()
    print("生成图表：")
    for path in sorted(OUT.glob("exp10-*.png")):
        print(path.name)
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    raise SystemExit(main())
