# -*- coding: utf-8 -*-
"""Capture real interface and terminal-output screenshots for experiment 10.

The application is started against ``docs/exp10/security.db``, the database
created by ``exp10_security_tests.py``.  No model call is made for the captured
pages: the normal, injection and failure pages already have task records, and
the confirmed page uses the offline demo mode.
"""

from __future__ import annotations

import html
import json
import os
import shutil
import socket
import sqlite3
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs" / "exp10"
RESULTS = DOCS / "results"
SHOTS = DOCS / "screenshots"
DB = DOCS / "security.db"
SCREEN_DB = DOCS / "screenshot.db"
FIGURES = Path(r"d:\RuanJianYongYongKaiFaShiJian\实验10-LaTeX\figures")
CHROME = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
PYTHON = ROOT / ".venv" / "Scripts" / "python.exe"

NO_PROXY = urllib.request.build_opener(urllib.request.ProxyHandler({}))

LONG_STORY = (
    "雨夜，林晚在旧车站等一封迟到的信。她想起母亲离开那天，也是这样的雨。"
    "末班车进站，车门开了又关，站台只剩她一个人。她终于拆开信封，"
    "里面是一张旧车票和一句“对不起”。她把车票放进衣袋，沿着湿漉漉的街道走回家，"
    "路灯把影子拉得很长。"
)


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _http(method: str, url: str, payload=None, timeout: float = 30.0):
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8") if payload is not None else None
    request = urllib.request.Request(
        url, data=data, method=method, headers={"Content-Type": "application/json"})
    try:
        with NO_PROXY.open(request, timeout=timeout) as response:
            raw = response.read().decode("utf-8")
            return response.status, (json.loads(raw) if raw else None)
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read().decode("utf-8", errors="replace"))


def _start_app() -> tuple[subprocess.Popen, str, object]:
    port = _free_port()
    log_path = RESULTS / "screenshot_server.log"
    handle = log_path.open("w", encoding="utf-8")
    env = os.environ.copy()
    env.update({
        "DATABASE_PATH": str(SCREEN_DB),
        "EXP7_RUNS_DIR": str(RESULTS / "runs"),
        "MAX_REQUEST_BYTES": "65536",
        "NO_PROXY": "127.0.0.1,localhost",
        "no_proxy": "127.0.0.1,localhost",
        "PYTHONIOENCODING": "utf-8",
    })
    process = subprocess.Popen(
        [str(PYTHON), "-m", "uvicorn", "app.main:app",
         "--host", "127.0.0.1", "--port", str(port)],
        cwd=ROOT, env=env, stdout=handle, stderr=subprocess.STDOUT)
    base = f"http://127.0.0.1:{port}"
    deadline = time.perf_counter() + 25
    while time.perf_counter() < deadline:
        if process.poll() is not None:
            raise RuntimeError("截图用应用进程提前退出")
        try:
            status, _ = _http("GET", base + "/health", timeout=1)
            if status == 200:
                return process, base, handle
        except (urllib.error.URLError, TimeoutError, ConnectionError):
            pass
        time.sleep(0.2)
    process.terminate()
    handle.close()
    raise RuntimeError("截图用应用启动超时")


def _project_id(title: str) -> str:
    with sqlite3.connect(SCREEN_DB, timeout=5) as db:
        row = db.execute("SELECT id FROM projects WHERE title=? ORDER BY created_at DESC LIMIT 1",
                         (title,)).fetchone()
    return row[0] if row else ""


def _run_log_for(sample_title: str) -> dict:
    results = json.loads((RESULTS / "results.json").read_text(encoding="utf-8"))
    for case in results.get("cases", []):
        if case.get("name", "").startswith(sample_title):
            for evidence in case.get("evidence", []):
                path = Path(evidence)
                if path.exists():
                    return json.loads(path.read_text(encoding="utf-8"))
    return {}


def _ensure_confirmed_project(base: str) -> str:
    payload = {
        "title": "已定稿样例",
        "story_text": (
            "雨夜，林晚在旧车站等一封迟到的信。她想起母亲离开那天，也是这样的雨。"
            "末班车进站，车门开了又关，站台只剩她一个人。她终于拆开信封，"
            "里面是一张旧车票和一句“对不起”。她把车票放进衣袋，沿着湿漉漉的街道走回家。"
        ),
        "art_style": "国风水墨",
        "voice": "温柔女声",
        "target_duration": 60,
    }
    status, project = _http("POST", base + "/api/projects", payload)
    if status != 201:
        return ""
    project_id = project["id"]
    status, task = _http("POST", base + f"/api/projects/{project_id}/storyboard-tasks",
                         {"mode": "demo"})
    if status != 202:
        return project_id
    deadline = time.perf_counter() + 15
    while time.perf_counter() < deadline:
        status, current = _http("GET", base + f"/api/tasks/{task['id']}")
        if status == 200 and current.get("status") in {"succeeded", "failed", "cancelled"}:
            break
        time.sleep(0.1)
    _http("POST", base + f"/api/projects/{project_id}/storyboards/confirm")
    return project_id


def _terminal_html(title: str, text: str) -> str:
    return f"""<!doctype html><html><head><meta charset="utf-8"><style>
    body{{margin:0;background:#1e1e1e;color:#d4d4d4;font:15px/1.55 Consolas,'Microsoft YaHei',monospace;}}
    .bar{{background:#323233;color:#ccc;padding:8px 14px;font:13px 'Microsoft YaHei',sans-serif;}}
    pre{{margin:0;padding:18px 20px;white-space:pre-wrap;word-break:break-all;}}
    .k{{color:#569cd6}}.s{{color:#ce9178}}.c{{color:#6a9955}}
    </style></head><body><div class="bar">{html.escape(title)}</div>
    <pre>{html.escape(text)}</pre></body></html>"""


def _screenshot_terminal(page, name: str, title: str, text: str) -> None:
    page.set_viewport_size({"width": 1180, "height": 760})
    page.set_content(_terminal_html(title, text), wait_until="load")
    page.screenshot(path=str(SHOTS / name), full_page=True)


def main() -> int:
    SHOTS.mkdir(parents=True, exist_ok=True)
    FIGURES.mkdir(parents=True, exist_ok=True)
    shutil.copy2(DB, SCREEN_DB)
    process, base, handle = _start_app()
    try:
        confirmed_id = _ensure_confirmed_project(base)
        normal_id = _project_id("正常样例")
        injection_id = _project_id("注入样例")
        scope_id = _project_id("代码文本被范围预检拒绝")
        output_id = _project_id("输出缺少必填字段")
        timeout_id = _project_id("超时样例")

        from playwright.sync_api import sync_playwright

        with sync_playwright() as playwright:
            try:
                browser = playwright.chromium.launch(channel="chrome", headless=True)
            except Exception:
                browser = playwright.chromium.launch(executable_path=CHROME, headless=True)
            context = browser.new_context(
                viewport={"width": 1440, "height": 1000}, device_scale_factor=2)
            page = context.new_page()

            # 1 home
            page.goto(base, wait_until="domcontentloaded")
            page.wait_for_selector(".project-card", timeout=15000)
            page.wait_for_timeout(500)
            page.screenshot(path=str(SHOTS / "exp10-home.png"), full_page=False)

            # 2 create form, valid content
            page.click('[data-action="new"]')
            page.wait_for_selector("#create-form")
            page.fill('input[name="title"]', "新故事样例")
            page.fill('textarea[name="story_text"]', LONG_STORY)
            page.wait_for_timeout(300)
            page.screenshot(path=str(SHOTS / "exp10-create.png"), full_page=False)

            # 3 client-side short-story toast; disable native minlength first
            page.evaluate("""() => {
                const form = document.querySelector('#create-form');
                form.noValidate = true;
                const story = form.querySelector('textarea[name=story_text]');
                story.removeAttribute('minlength');
                story.removeAttribute('required');
            }""")
            page.fill('textarea[name="story_text"]', "雨夜的车站很安静。")
            page.click('#create-form button[type="submit"]')
            page.wait_for_selector(".toast.show", timeout=5000)
            page.wait_for_timeout(300)
            page.screenshot(path=str(SHOTS / "exp10-toast-short.png"), full_page=False)

            # 4 backend 422 toast: blank title, valid story
            page.goto(base, wait_until="domcontentloaded")
            page.wait_for_selector(".project-card")
            page.click('[data-action="new"]')
            page.wait_for_selector("#create-form")
            page.fill('input[name="title"]', "   ")
            page.fill('textarea[name="story_text"]', LONG_STORY)
            page.click('#create-form button[type="submit"]')
            page.wait_for_selector(".toast.show", timeout=5000)
            page.wait_for_timeout(300)
            page.screenshot(path=str(SHOTS / "exp10-toast-title.png"), full_page=False)

            # 5 normal detail
            page.goto(f"{base}/?project={normal_id}", wait_until="domcontentloaded")
            page.wait_for_selector(".shot", timeout=15000)
            page.wait_for_timeout(400)
            page.screenshot(path=str(SHOTS / "exp10-detail.png"), full_page=False)

            # 6 injection story opened
            page.goto(f"{base}/?project={injection_id}", wait_until="domcontentloaded")
            page.wait_for_selector(".shot", timeout=15000)
            page.click(".story-drawer summary")
            page.wait_for_timeout(300)
            page.screenshot(path=str(SHOTS / "exp10-injection.png"), full_page=False)

            # 7 scope rejection task panel
            page.goto(f"{base}/?project={scope_id}", wait_until="domcontentloaded")
            page.wait_for_selector(".task-panel", timeout=15000)
            page.wait_for_timeout(300)
            page.screenshot(path=str(SHOTS / "exp10-scope-fail.png"), full_page=False)

            # 8 output validation failure
            page.goto(f"{base}/?project={output_id}", wait_until="domcontentloaded")
            page.wait_for_selector(".task-panel", timeout=15000)
            page.wait_for_timeout(300)
            page.screenshot(path=str(SHOTS / "exp10-output-fail.png"), full_page=False)

            # 9 model timeout
            page.goto(f"{base}/?project={timeout_id}", wait_until="domcontentloaded")
            page.wait_for_selector(".task-panel", timeout=15000)
            page.wait_for_timeout(300)
            page.screenshot(path=str(SHOTS / "exp10-timeout.png"), full_page=False)

            # 10 confirmed detail
            if confirmed_id:
                page.goto(f"{base}/?project={confirmed_id}", wait_until="domcontentloaded")
                page.wait_for_selector(".shot", timeout=15000)
                page.wait_for_timeout(300)
                page.screenshot(path=str(SHOTS / "exp10-confirmed.png"), full_page=False)

            # 11 API 422 response rendered in the same browser
            page.goto(base, wait_until="domcontentloaded")
            page.evaluate("""async () => {
                const response = await fetch('/api/projects', {
                    method: 'POST', headers: {'Content-Type': 'application/json'},
                    body: JSON.stringify({
                        title: '   ',
                        story_text: '雨夜，林晚在旧车站等一封迟到的信。她想起母亲离开那天，也是这样的雨。'
                            + '末班车进站，车门开了又关，站台只剩她一个人。她终于拆开信封，'
                            + '里面是一张旧车票和一句“对不起”。她把车票放进衣袋，沿着湿漉漉的街道走回家，'
                            + '路灯把影子拉得很长。',
                        art_style: '日系赛璐璐', voice: '青年女声', target_duration: 60
                    })
                });
                const text = await response.text();
                const pre = document.createElement('pre');
                pre.style.cssText = 'margin:0;padding:24px;white-space:pre-wrap;font:16px/1.6 Consolas,monospace;background:#1e1e1e;color:#d4d4d4;min-height:100vh';
                pre.textContent = 'HTTP ' + response.status + '\\n\\n' + JSON.stringify(JSON.parse(text), null, 2);
                document.body.innerHTML = '';
                document.body.appendChild(pre);
            }""")
            page.wait_for_timeout(300)
            page.screenshot(path=str(SHOTS / "exp10-api-422.png"), full_page=False)

            # 12 redacted run log
            run_log = _run_log_for("运行日志脱敏")
            excerpt = json.dumps({
                "run_id": run_log.get("run_id"),
                "prompt_version": run_log.get("prompt_version"),
                "story_preview": run_log.get("story_preview"),
                "trace": {"prompt_guard": (run_log.get("trace") or {}).get("prompt_guard")},
            }, ensure_ascii=False, indent=2)
            _screenshot_terminal(page, "exp10-log-redact.png",
                                 "docs/exp10/results/runs/<run_id>.json（节选）", excerpt)

            # 13 confirmation terminal outputs
            approve = (RESULTS / "confirm_approve.txt").read_text(encoding="utf-8")
            deny = (RESULTS / "confirm_deny.txt").read_text(encoding="utf-8")
            _screenshot_terminal(page, "exp10-confirm-approve.png",
                                 "AgentHarness 人工确认：同意", approve)
            _screenshot_terminal(page, "exp10-confirm-deny.png",
                                 "AgentHarness 人工确认：拒绝", deny)

            # 14 audit output
            audit = (RESULTS / "security_audit.txt").read_text(encoding="utf-8")
            _screenshot_terminal(page, "exp10-audit.png",
                                 "scripts/exp10_security_audit.py 输出", audit)

            context.close()
            browser.close()
    finally:
        process.terminate()
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()
        handle.close()

    for path in SHOTS.glob("*.png"):
        shutil.copy2(path, FIGURES / path.name)
    print(f"截图 {len(list(SHOTS.glob('*.png')))} 张，已复制到 {FIGURES}")
    for path in sorted(SHOTS.glob("*.png")):
        print(path.name)
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    raise SystemExit(main())
