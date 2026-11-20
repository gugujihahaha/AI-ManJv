"""Command line entry for the experiment 7 storyboard prototype."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from app.exp7 import baseline, config, evaluate, pipeline

BASE_DIR = Path(__file__).resolve().parent.parent.parent
DEFAULT_TESTSET = BASE_DIR / "docs" / "exp7" / "testset.json"


def _load_sample(sample_id: str) -> dict:
    testset = evaluate.load_testset(DEFAULT_TESTSET)
    for sample in testset["samples"]:
        if sample["id"] == sample_id:
            return sample
    raise SystemExit(f"测试集中没有样例 {sample_id}")


def _print_result(result, variant: str) -> None:
    meta = result.meta
    print(f"状态：{result.status}")
    if result.error_type:
        print(f"错误类型：{result.error_type}")
        print(f"说明：{result.message}")
    if result.items:
        total = sum(float(item.duration) for item in result.items)
        target = meta.get("target_duration", 0)
        error = abs(total - target) / target * 100 if target else 0
        print(f"镜头数：{len(result.items)}；总时长：{total:.1f} 秒；目标：{target} 秒；误差：{error:.1f}%")
    print(f"运行编号：{result.run_id}")
    print(f"模型：{meta.get('model')}；Prompt：{meta.get('prompt_version')}；调用：{meta.get('calls', 0)} 次")
    print(f"Token：{meta.get('total_tokens', 0)}（输入 {meta.get('prompt_tokens', 0)} / "
          f"输出 {meta.get('completion_tokens', 0)}）；耗时：{meta.get('elapsed_ms', 0)} ms")
    if result.items:
        print("\n分镜：")
        for item in result.items:
            print(f"  {item.sequence:02d} | {item.duration:>4}s | {item.emotion} | "
                  f"{item.scene_description[:50]}")
            if item.dialogue:
                print(f"     台词：{item.dialogue[:50]}")
    elif result.raw_content:
        print("\n模型返回（截断）：")
        print(result.raw_content[:800])


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="实验7 分镜生成原型")
    sub = parser.add_subparsers(dest="command", required=True)

    gen = sub.add_parser("generate", help="生成一条样例的分镜")
    gen.add_argument("--sample", help="测试集编号，如 E7-08")
    gen.add_argument("--story-file", help="自定义剧情文本文件（UTF-8）")
    gen.add_argument("--style", default="日系赛璐璐")
    gen.add_argument("--duration", type=int, default=120)
    gen.add_argument("--variant", choices=["v1", "v2", "baseline"], default=config.PROMPT_VERSION)
    gen.add_argument("--log-dir", default=str(BASE_DIR / "docs" / "exp7" / "runs" / "cli"))

    run = sub.add_parser("eval", help="在固定测试集上运行一个变体")
    run.add_argument("--variant", choices=["baseline", "v1", "v2"], required=True)
    run.add_argument("--testset", default=str(DEFAULT_TESTSET))
    run.add_argument("--output", required=True)
    run.add_argument("--resume", action="store_true", help="复用已有成功/拒绝结果，只重跑失败样例")

    score = sub.add_parser("score", help="合并人工评分，不重新调用模型")
    score.add_argument("--variant", choices=["baseline", "v1", "v2"], required=True)
    score.add_argument("--output", required=True)

    args = parser.parse_args(argv)
    if args.command == "eval":
        evaluate.evaluate(args.variant, args.testset, args.output, resume=args.resume)
        return 0
    if args.command == "score":
        evaluate.rescore(args.variant, args.output)
        return 0

    if args.sample and args.story_file:
        raise SystemExit("--sample 与 --story-file 只能选一个")
    if args.sample:
        sample = _load_sample(args.sample)
        story, style, duration = sample["story_text"], sample["art_style"], sample["target_duration"]
        sample_id = sample["id"]
    elif args.story_file:
        story = Path(args.story_file).read_text(encoding="utf-8")
        style, duration, sample_id = args.style, args.duration, ""
    else:
        raise SystemExit("需要 --sample 或 --story-file")

    print(f"运行样例：{sample_id or '(自定义)'}；变体：{args.variant}；输入 {len(story.strip())} 字")
    if args.variant == "baseline":
        result = baseline.generate_baseline(story, style, duration, sample_id=sample_id, log_dir=args.log_dir)
    else:
        result = pipeline.generate(
            story, style, duration, sample_id=sample_id, log_dir=args.log_dir,
            variant=args.variant)
    _print_result(result, args.variant)
    return 0 if result.status in {"success", "rejected"} else 1


if __name__ == "__main__":
    sys.exit(main())
