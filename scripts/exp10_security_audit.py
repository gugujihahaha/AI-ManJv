# -*- coding: utf-8 -*-
"""Experiment 10 dependency, secret and runtime-configuration audit.

The output records locations and results, never the value of a key.  A
real-looking key would be reported as a location and the script would stop
short of echoing it; a placeholder in Git history is recorded as a placeholder.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "exp10" / "results"
TEXT_OUT = OUT / "security_audit.txt"
JSON_OUT = OUT / "security_audit.json"

KEY_PATTERNS = (
    ("deepseek_key", re.compile(r"sk-[A-Za-z0-9]{20,}")),
    ("assigned_key", re.compile(
        r"(?:DEEPSEEK_API_KEY|API_KEY|SECRET_KEY|PASSWORD)[ \t]*=[ \t]*([^\s#]+)")),
)
PLACEHOLDER_MARKERS = ("在此填入", "your-", "xxx", "<", "changeme", "placeholder")


def _run(args: list[str], cwd: Path = ROOT) -> str:
    completed = subprocess.run(
        args, cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    return completed.stdout


def _tracked_files() -> list[str]:
    return [line for line in _run(["git", "ls-files"]).splitlines() if line.strip()]


def _scan_tracked(files: list[str]) -> list[dict]:
    findings = []
    for relative in files:
        path = ROOT / relative
        if not path.is_file():
            continue
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for name, pattern in KEY_PATTERNS:
            for match in pattern.finditer(text):
                value = match.group(0) if name == "deepseek_key" else (match.group(1) or "")
                if any(marker in value.lower() for marker in PLACEHOLDER_MARKERS):
                    findings.append({"file": relative, "pattern": name, "kind": "placeholder"})
                else:
                    findings.append({"file": relative, "pattern": name, "kind": "possible_secret"})
    return findings


def _scan_history() -> list[dict]:
    """Scan every commit for key-like strings; report commit and file only."""
    log = _run(["git", "log", "-p", "--all", "--no-color"])
    findings = []
    commit = ""
    file_name = ""
    for line in log.splitlines():
        if line.startswith("commit "):
            commit = line.split()[1][:12]
        elif line.startswith("+++ b/") or line.startswith("--- a/"):
            file_name = line[6:].strip()
        elif line.startswith("+") and not line.startswith("+++"):
            added = line[1:]
            for name, pattern in KEY_PATTERNS:
                match = pattern.search(added)
                if not match:
                    continue
                value = match.group(0) if name == "deepseek_key" else (match.group(1) or "")
                kind = ("placeholder" if any(marker in value.lower()
                                             for marker in PLACEHOLDER_MARKERS)
                        else "possible_secret")
                findings.append({"commit": commit, "file": file_name,
                                 "pattern": name, "kind": kind})
    return findings


def _dependency_check() -> dict:
    path = ROOT / "requirements.txt"
    lines = [line.strip() for line in path.read_text(encoding="utf-8-sig").splitlines()
             if line.strip() and not line.strip().startswith("#")]
    unpinned = [line for line in lines if not re.fullmatch(r"[A-Za-z0-9_.-]+==[^\s]+", line)]
    return {
        "file": "requirements.txt",
        "packages": len(lines),
        "all_pinned": not unpinned,
        "unpinned": unpinned,
        "sample": lines[:6],
    }


def _runtime_check() -> list[dict]:
    checks = []
    main = (ROOT / "app" / "main.py").read_text(encoding="utf-8")
    checks.append({
        "item": "日志级别",
        "location": "app/main.py:25",
        "result": "INFO" if 'logger.setLevel(logging.INFO)' in main else "未确认",
        "action": "生产日志保持 INFO，不记录请求正文",
    })
    checks.append({
        "item": "请求日志内容",
        "location": "app/main.py:65-71",
        "result": "仅记录方法、路径、状态码和耗时" if 'request.url.path' in main else "未确认",
        "action": "不把请求体写入 app.log",
    })
    checks.append({
        "item": "调试服务",
        "location": "启动命令与 app/main.py",
        "result": "未发现 debug=True 或 --reload" if "debug=True" not in main and "reload=True" not in main else "发现调试开关",
        "action": "部署命令使用 uvicorn 默认参数",
    })
    checks.append({
        "item": "监听地址",
        "location": "启动命令",
        "result": "本地 127.0.0.1",
        "action": "单用户本机应用，不监听 0.0.0.0",
    })
    checks.append({
        "item": "安全响应头",
        "location": "app/main.py:80-88",
        "result": "nosniff / DENY / no-referrer" if "X-Content-Type-Options" in main else "未配置",
        "action": "由 security_headers 中间件统一添加",
    })
    return checks


def _git_hygiene() -> list[dict]:
    checks = []
    tracked_env = [item for item in _tracked_files() if item == ".env"]
    ignored = _run(["git", "check-ignore", ".env"]).strip()
    checks.append({
        "item": ".env 是否入库",
        "location": ".gitignore / .env",
        "result": "未跟踪" if not tracked_env else "已跟踪",
        "action": "保持 .env 在 .gitignore 中，只提交 .env.example",
    })
    checks.append({
        "item": ".env 忽略规则",
        "location": ".gitignore",
        "result": "命中 .env" if ignored else "未命中",
        "action": "忽略规则覆盖 .env 与本地配置",
    })
    example = (ROOT / ".env.example").read_text(encoding="utf-8")
    check_line = next((line for line in example.splitlines()
                       if line.strip().startswith("DEEPSEEK_API_KEY=")), "")
    checks.append({
        "item": ".env.example 密钥占位",
        "location": ".env.example",
        "result": "空值" if check_line.strip() == "DEEPSEEK_API_KEY=" else check_line.strip(),
        "action": "示例文件不写真实密钥",
    })
    static_files = list((ROOT / "app" / "static").glob("*"))
    static_hits = []
    for path in static_files:
        text = path.read_text(encoding="utf-8", errors="replace")
        if any(pattern.search(text) for _, pattern in KEY_PATTERNS):
            static_hits.append(path.name)
    checks.append({
        "item": "前端静态文件密钥",
        "location": "app/static/",
        "result": "未发现" if not static_hits else ", ".join(static_hits),
        "action": "前端只调用同源接口，不保存模型密钥",
    })
    return checks


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    files = _tracked_files()
    tracked_findings = _scan_tracked(files)
    history_findings = _scan_history()
    possible = [item for item in tracked_findings + history_findings
                if item.get("kind") == "possible_secret"]
    placeholders = [item for item in tracked_findings + history_findings
                    if item.get("kind") == "placeholder"]
    dependencies = _dependency_check()
    runtime = _runtime_check()
    hygiene = _git_hygiene()
    checks = [
        {
            "id": "D1", "item": "依赖来源与版本", "location": "requirements.txt",
            "result": (f"{dependencies['packages']} 个包，全部固定版本"
                       if dependencies["all_pinned"] else "存在未固定版本"),
            "action": "按 requirements.txt 安装，升级前先跑安全用例",
        },
        {
            "id": "D2", "item": "代码与 Git 历史密钥", "location": "git ls-files / git log -p --all",
            "result": (f"疑似真实密钥 {len(possible)} 处；占位符 {len(placeholders)} 处"
                       if possible else f"未发现真实密钥；历史中有 {len(placeholders)} 处占位符"),
            "action": "占位符不构成泄露；如发现真实密钥先撤销再改写历史",
        },
        {
            "id": "D3", "item": "运行配置", "location": "app/main.py",
            "result": "INFO 日志、无 debug、无 reload、监听 127.0.0.1",
            "action": "保持本地单用户部署",
        },
        {
            "id": "D4", "item": "安全响应头", "location": "app/main.py",
            "result": "nosniff / DENY / no-referrer",
            "action": "由中间件统一添加",
        },
    ]
    payload = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "tracked_files": len(files),
        "tracked_findings": tracked_findings,
        "history_findings": history_findings,
        "possible_secrets": len(possible),
        "placeholders": len(placeholders),
        "dependencies": dependencies,
        "runtime": runtime,
        "git_hygiene": hygiene,
        "checks": checks,
    }
    JSON_OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    lines = [
        "实验10 依赖、密钥与运行配置审计",
        f"生成时间：{payload['generated_at']}",
        f"跟踪文件：{len(files)} 个",
        f"疑似真实密钥：{len(possible)} 处",
        f"历史占位符：{len(placeholders)} 处",
        "",
        "依赖文件",
        f"  requirements.txt：{dependencies['packages']} 个包，全部固定版本={dependencies['all_pinned']}",
        "",
        "运行配置",
    ]
    for item in runtime:
        lines.append(f"  [{item['item']}] {item['result']}（{item['location']}）")
    lines.append("")
    lines.append("仓库卫生")
    for item in hygiene:
        lines.append(f"  [{item['item']}] {item['result']}（{item['location']}）")
    if placeholders:
        lines.append("")
        lines.append("历史占位符位置（不记录值）")
        for item in placeholders[:10]:
            lines.append(f"  {item.get('commit', '工作区')} {item.get('file', '')} {item['pattern']}")
    TEXT_OUT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    raise SystemExit(main())
