"""Experiment 8 end-to-end checks against a live uvicorn server.

Run from the project root:

    ./.venv/Scripts/python.exe tests/e2e_exp8.py

The model call is replaced by a controllable fake so success, failure, slow
response and cancellation are deterministic.  Everything below the model
boundary is the real application: HTTP routes, SQLite task rows, worker
threads, cancellation, retry and startup recovery.
"""

from __future__ import annotations

import json
import os
import sqlite3
import sys
import threading
import time
import uuid
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
DB_PATH = ROOT / "storage" / "exp8_e2e.db"
RESULTS_PATH = ROOT.parent / "实验8-LaTeX" / "evidence" / "e2e_exp8_results.json"
if DB_PATH.exists():
    DB_PATH.unlink()
os.environ["DATABASE_PATH"] = str(DB_PATH)
os.environ["EXP7_RUNS_DIR"] = str(ROOT / "storage" / "exp7_runs")

import uvicorn  # noqa: E402

from app.exp7.result import GenerationResult, new_run_id  # noqa: E402
from app.main import app  # noqa: E402
from app.schemas import StoryboardCreate  # noqa: E402
from app.services import tasks as task_service  # noqa: E402

STORY = (
    "深夜的旧车站只剩一盏灯。林夏拖着行李箱走下车，发现长椅上放着一封写给她的信。"
    "信封没有寄件人，只有一枚已经停走的旧车票。她抬头时，广播忽然响起十年前的班次。"
    "雨从站台尽头涌来，信纸上的字迹一点点亮起，像有人在另一段时间里等她回答。"
)

SCENARIO = {"name": "normal", "delay": 0.15}


def fake_generate(story_text, art_style, target_duration, **kwargs):
    time.sleep(float(SCENARIO["delay"]))
    if SCENARIO["name"] == "invalid":
        return GenerationResult(
            status="failed", error_type="SCHEMA_ERROR",
            message="模型返回的分镜 JSON 不满足字段约束：scene_description 缺失",
            run_id=new_run_id(),
        )
    items = [
        StoryboardCreate(
            sequence=index,
            scene_description=f"测试镜头 {index}：{story_text[:30]}",
            dialogue=f"台词 {index}",
            emotion="紧张" if index == 2 else "平静",
            duration=round(target_duration / 3, 1),
            image_prompt=f"{art_style}，9:16 竖屏，测试镜头 {index}",
        )
        for index in (1, 2, 3)
    ]
    return GenerationResult(status="success", items=items, run_id=new_run_id())


task_service.pipeline.generate = fake_generate


class LiveServer:
    def __init__(self) -> None:
        self.server = None
        self.thread = None
        self.port = None

    def start(self) -> None:
        config = uvicorn.Config(app, host="127.0.0.1", port=0, log_level="warning",
                                access_log=False)
        self.server = uvicorn.Server(config)
        self.thread = threading.Thread(target=self.server.run, daemon=True)
        self.thread.start()
        deadline = time.time() + 15
        while time.time() < deadline and not self.server.started:
            time.sleep(0.02)
        if not self.server.started:
            raise RuntimeError("uvicorn 未能在 15 秒内启动")
        self.port = self.server.servers[0].sockets[0].getsockname()[1]

    def stop(self) -> None:
        if not self.server:
            return
        self.server.should_exit = True
        if self.thread:
            self.thread.join(10)
        self.server = None
        self.thread = None


LIVE = LiveServer()


def call(method: str, path: str, payload=None, timeout: float = 10.0):
    url = f"http://127.0.0.1:{LIVE.port}{path}"
    data = None if payload is None else json.dumps(payload).encode("utf-8")
    request = Request(url, data=data, method=method,
                      headers={"Content-Type": "application/json"})
    try:
        with urlopen(request, timeout=timeout) as response:
            body = response.read()
            return response.status, json.loads(body) if body else None
    except HTTPError as exc:
        body = exc.read()
        try:
            parsed = json.loads(body) if body else None
        except json.JSONDecodeError:
            parsed = body.decode("utf-8", "replace")
        return exc.code, parsed


def create_project(title: str) -> dict:
    status, body = call("POST", "/api/projects", {
        "title": title, "story_text": STORY, "art_style": "日系赛璐璐",
        "voice": "青年女声", "target_duration": 90,
    })
    assert status == 201, (status, body)
    return body


def get_task(task_id: str) -> dict:
    status, body = call("GET", f"/api/tasks/{task_id}")
    assert status == 200, (status, body)
    return body


def wait_task(task_id: str, timeout: float = 15.0) -> dict:
    deadline = time.time() + timeout
    last = None
    while time.time() < deadline:
        last = get_task(task_id)
        if last["status"] in ("succeeded", "failed", "cancelled"):
            return last
        time.sleep(0.05)
    raise AssertionError(f"任务 {task_id[:8]} 超时，最后状态 {last}")


def wait_until_running(task_id: str, timeout: float = 5.0) -> dict:
    deadline = time.time() + timeout
    last = None
    while time.time() < deadline:
        last = get_task(task_id)
        if last["status"] == "running":
            return last
        time.sleep(0.02)
    raise AssertionError(f"任务 {task_id[:8]} 未进入 running，最后状态 {last}")


def submit(project_id: str, mode: str = "ai"):
    return call("POST", f"/api/projects/{project_id}/storyboard-tasks", {"mode": mode})


RESULTS = []


def run_case(case_id: str, name: str, precondition: str, actions: str,
             expected: str, func) -> None:
    started = time.perf_counter()
    try:
        actual = func()
        outcome = "通过"
        detail = actual
    except Exception as exc:  # noqa: BLE001 - the report needs the failure text
        outcome = "失败"
        detail = f"{type(exc).__name__}: {exc}"
    elapsed = round(time.perf_counter() - started, 2)
    RESULTS.append({
        "编号": case_id, "用例": name, "前置条件": precondition, "操作": actions,
        "预期": expected, "实际": detail, "结果": outcome, "耗时秒": elapsed,
    })
    print(f"{case_id} {outcome} {elapsed:>5.2f}s  {name}")
    if outcome == "失败":
        print("      ", detail)


# ---------------------------------------------------------------- cases

def case_01():
    project = create_project("E2E-01 创建与打开")
    status, detail = call("GET", f"/api/projects/{project['id']}")
    assert status == 200
    assert detail["status"] == "draft", detail["status"]
    assert detail["storyboards"] == []
    return {"创建": 201, "详情": 200, "初始状态": detail["status"], "分镜数": 0}


def case_02():
    project = create_project("E2E-02 正常生成")
    SCENARIO.update(name="normal", delay=0.2)
    status, task = submit(project["id"])
    assert status == 202, (status, task)
    assert task["status"] in ("queued", "running")
    final = wait_task(task["id"])
    assert final["status"] == "succeeded", final
    assert final["storyboard_count"] == 3, final
    _, detail = call("GET", f"/api/projects/{project['id']}")
    assert detail["status"] == "storyboard_ready", detail["status"]
    assert len(detail["storyboards"]) == 3
    return {"提交": 202, "初始任务态": task["status"], "最终任务态": final["status"],
            "stage": final["stage"], "写入分镜": len(detail["storyboards"])}


def case_03():
    project = create_project("E2E-03 重复提交")
    SCENARIO.update(name="normal", delay=0.8)
    first_status, first = submit(project["id"])
    second_status, second = submit(project["id"])
    assert first_status == 202
    assert second_status == 409, (second_status, second)
    assert "已有生成任务" in second["detail"], second
    wait_task(first["id"])
    _, tasks = call("GET", f"/api/projects/{project['id']}/tasks")
    assert len(tasks) == 1, tasks
    return {"首次": first_status, "重复": second_status, "提示": second["detail"],
            "任务历史条数": len(tasks)}


def case_04():
    project = create_project("E2E-04 刷新恢复")
    SCENARIO.update(name="normal", delay=1.0)
    status, task = submit(project["id"])
    assert status == 202
    time.sleep(0.15)
    _, detail = call("GET", f"/api/projects/{project['id']}")
    _, tasks = call("GET", f"/api/projects/{project['id']}/tasks")
    assert tasks and tasks[0]["id"] == task["id"], tasks
    assert tasks[0]["status"] in ("queued", "running"), tasks[0]
    final = wait_task(task["id"])
    _, detail = call("GET", f"/api/projects/{project['id']}")
    assert final["status"] == "succeeded"
    assert len(detail["storyboards"]) == 3
    return {"刷新后任务": tasks[0]["status"], "任务号一致": True,
            "最终": final["status"], "分镜数": len(detail["storyboards"])}


def case_05():
    project = create_project("E2E-05 取消运行中任务")
    SCENARIO.update(name="normal", delay=1.5)
    status, task = submit(project["id"])
    assert status == 202
    wait_until_running(task["id"])
    cancel_status, cancelled = call("POST", f"/api/tasks/{task['id']}/cancel")
    assert cancel_status == 200, (cancel_status, cancelled)
    assert cancelled["cancel_requested"] is True, cancelled
    final = wait_task(task["id"])
    assert final["status"] == "cancelled", final
    assert final["error_code"] == "USER_CANCELLED", final
    _, detail = call("GET", f"/api/projects/{project['id']}")
    assert detail["storyboard_count"] == 0, detail
    assert detail["status"] == "draft", detail["status"]
    return {"取消请求": "cancel_requested=true", "最终任务": final["status"],
            "error_code": final["error_code"], "迟到结果写入": "否（分镜数 0）"}


def case_06():
    project = create_project("E2E-06 输出校验失败")
    SCENARIO.update(name="invalid", delay=0.15)
    status, task = submit(project["id"])
    assert status == 202
    final = wait_task(task["id"])
    assert final["status"] == "failed", final
    assert final["error_code"] == "SCHEMA_ERROR", final
    assert "scene_description" in final["error_message"], final
    _, detail = call("GET", f"/api/projects/{project['id']}")
    assert detail["status"] == "draft" and detail["storyboard_count"] == 0
    return {"任务": final["status"], "error_code": final["error_code"],
            "提示": final["error_message"], "项目分镜数": 0}


def case_07():
    project = create_project("E2E-07 失败后重试")
    SCENARIO.update(name="invalid", delay=0.1)
    status, first = submit(project["id"])
    assert status == 202
    wait_task(first["id"])
    SCENARIO.update(name="normal", delay=0.2)
    retry_status, retried = call("POST", f"/api/tasks/{first['id']}/retry")
    assert retry_status == 202, (retry_status, retried)
    final = wait_task(retried["id"])
    assert final["status"] == "succeeded", final
    _, tasks = call("GET", f"/api/projects/{project['id']}/tasks")
    _, detail = call("GET", f"/api/projects/{project['id']}")
    assert len(tasks) == 2, tasks
    assert len(detail["storyboards"]) == 3, detail
    return {"首次": "failed", "重试提交": retry_status, "重试结果": final["status"],
            "任务历史条数": len(tasks), "分镜数": len(detail["storyboards"])}


def case_08():
    project = create_project("E2E-08 重启恢复")
    orphan_id = str(uuid.uuid4())
    now = "2026-11-21T12:00:00+00:00"
    with sqlite3.connect(DB_PATH) as db:
        db.execute("""INSERT INTO generation_tasks
            (id,project_id,mode,status,stage,created_at,updated_at)
            VALUES (?,?,'ai','running','generating',?,?)""", (orphan_id, project["id"], now, now))
    LIVE.stop()
    LIVE.start()
    recovered = get_task(orphan_id)
    assert recovered["status"] == "failed", recovered
    assert recovered["error_code"] == "SERVER_RESTART", recovered
    SCENARIO.update(name="normal", delay=0.2)
    retry_status, retried = call("POST", f"/api/tasks/{orphan_id}/retry")
    assert retry_status == 202, (retry_status, retried)
    final = wait_task(retried["id"])
    assert final["status"] == "succeeded", final
    return {"重启前": "running（直接写入的遗留记录）",
            "重启后": f"{recovered['status']}/{recovered['error_code']}",
            "重试": retry_status, "重试结果": final["status"]}


def case_09():
    project = create_project("E2E-09 放弃本次分镜")
    SCENARIO.update(name="normal", delay=0.2)
    status, task = submit(project["id"])
    assert status == 202
    wait_task(task["id"])
    delete_status, detail = call("DELETE", f"/api/projects/{project['id']}/storyboards")
    assert delete_status == 200, (delete_status, detail)
    assert detail["status"] == "draft", detail["status"]
    assert detail["storyboard_count"] == 0
    return {"删除前": 3, "删除返回": delete_status, "之后状态": detail["status"],
            "分镜数": detail["storyboard_count"]}


def case_10():
    project = create_project("E2E-10 转人工与锁定")
    rows = [
        {"sequence": i, "scene_description": f"人工镜头 {i}：雨夜车站",
         "dialogue": f"人工台词 {i}", "emotion": "平静", "duration": 4,
         "image_prompt": "日系赛璐璐，9:16 竖屏，雨夜车站"}
        for i in (1, 2, 3)
    ]
    status, detail = call("PUT", f"/api/projects/{project['id']}/storyboards/manual",
                          {"storyboards": rows})
    assert status == 200, (status, detail)
    assert len(detail["storyboards"]) == 3
    board_id = detail["storyboards"][0]["id"]
    patch_status, board = call("PATCH", f"/api/storyboards/{board_id}",
                               {"dialogue": "人工修改后的台词"})
    assert patch_status == 200 and board["dialogue"] == "人工修改后的台词"
    confirm_status, confirmed = call("POST", f"/api/projects/{project['id']}/storyboards/confirm")
    assert confirm_status == 200, (confirm_status, confirmed)
    assert confirmed["status"] == "storyboard_confirmed"
    delete_status, delete_body = call("DELETE", f"/api/projects/{project['id']}/storyboards")
    assert delete_status == 409, (delete_status, delete_body)
    task_status, task_body = submit(project["id"])
    assert task_status == 409, (task_status, task_body)
    return {"人工写入": 3, "单格修改": "成功", "确认": confirmed["status"],
            "锁定后放弃": delete_status, "锁定后生成": task_status}


def case_11():
    project = create_project("E2E-11 AI 不可用降级")
    SCENARIO.update(name="invalid", delay=0.1)
    status, failed_task = submit(project["id"])
    assert status == 202
    failed = wait_task(failed_task["id"])
    assert failed["status"] == "failed"
    SCENARIO.update(name="normal", delay=0.1)
    demo_status, demo_task = submit(project["id"], "demo")
    assert demo_status == 202, (demo_status, demo_task)
    demo = wait_task(demo_task["id"])
    assert demo["status"] == "succeeded", demo
    _, detail = call("GET", f"/api/projects/{project['id']}")
    assert detail["storyboard_count"] >= 3, detail
    return {"AI 任务": failed["status"], "离线提交": demo_status,
            "离线结果": demo["status"], "分镜数": detail["storyboard_count"]}


def case_12():
    first = create_project("E2E-12 交错任务 A")
    second = create_project("E2E-12 交错任务 B")
    SCENARIO.update(name="normal", delay=0.8)
    status_a, task_a = submit(first["id"])
    status_b, task_b = submit(second["id"])
    assert status_a == status_b == 202
    final_a, final_b = wait_task(task_a["id"]), wait_task(task_b["id"])
    assert final_a["status"] == final_b["status"] == "succeeded"
    _, detail_a = call("GET", f"/api/projects/{first['id']}")
    _, detail_b = call("GET", f"/api/projects/{second['id']}")
    assert detail_a["storyboard_count"] == detail_b["storyboard_count"] == 3
    assert task_a["id"] != task_b["id"]
    return {"任务 A": final_a["status"], "任务 B": final_b["status"],
            "A 分镜": detail_a["storyboard_count"], "B 分镜": detail_b["storyboard_count"]}


def case_13():
    status, body = call("POST", "/api/projects", {
        "title": "E2E-13 无效输入", "story_text": "太短", "art_style": "日系赛璐璐",
        "voice": "青年女声", "target_duration": 90,
    })
    assert status == 422, (status, body)
    project = create_project("E2E-13 无效模式")
    task_status, task_body = call(
        "POST", f"/api/projects/{project['id']}/storyboard-tasks", {"mode": "magic"})
    assert task_status == 422, (task_status, task_body)
    return {"剧情过短": status, "非法 mode": task_status}


def case_14():
    projects = [create_project(f"E2E-14 排队取消 {index}") for index in (1, 2, 3)]
    SCENARIO.update(name="normal", delay=1.2)
    statuses = [submit(project["id"]) for project in projects]
    assert all(status == 202 for status, _ in statuses), statuses
    third_status, third = statuses[2]
    cancel_status, cancelled = call("POST", f"/api/tasks/{third['id']}/cancel")
    assert cancel_status == 200, (cancel_status, cancelled)
    final_third = wait_task(third["id"])
    assert final_third["status"] == "cancelled", final_third
    first_final = wait_task(statuses[0][1]["id"])
    second_final = wait_task(statuses[1][1]["id"])
    assert first_final["status"] == second_final["status"] == "succeeded"
    _, detail = call("GET", f"/api/projects/{projects[2]['id']}")
    assert detail["storyboard_count"] == 0
    return {"第三个任务提交": "queued", "取消后": final_third["status"],
            "前两个": "succeeded", "第三个项目分镜数": 0}


def case_15():
    project = create_project("E2E-15 生成中禁止锁定操作")
    SCENARIO.update(name="normal", delay=0.15)
    status, first = submit(project["id"])
    assert status == 202
    wait_task(first["id"])
    SCENARIO.update(name="normal", delay=1.2)
    status, running = submit(project["id"])
    assert status == 202
    wait_until_running(running["id"])
    rows = [
        {"sequence": i, "scene_description": f"任务中人工镜头 {i}",
         "dialogue": "", "emotion": "平静", "duration": 4, "image_prompt": ""}
        for i in (1, 2, 3)
    ]
    confirm_status, confirm_body = call(
        "POST", f"/api/projects/{project['id']}/storyboards/confirm")
    manual_status, manual_body = call(
        "PUT", f"/api/projects/{project['id']}/storyboards/manual", {"storyboards": rows})
    discard_status, discard_body = call(
        "DELETE", f"/api/projects/{project['id']}/storyboards")
    final = wait_task(running["id"])
    _, detail = call("GET", f"/api/projects/{project['id']}")
    observed = {"确认": confirm_status, "人工覆盖": manual_status, "放弃": discard_status,
                "任务": final["status"], "项目状态": detail["status"]}
    assert (confirm_status, manual_status, discard_status) == (409, 409, 409), observed
    assert final["status"] == "succeeded"
    assert detail["status"] == "storyboard_ready", detail["status"]
    return observed


def case_16():
    project = create_project("E2E-16 并发重复提交")
    SCENARIO.update(name="normal", delay=1.0)
    barrier = threading.Barrier(6)
    outcomes = []
    lock = threading.Lock()

    def submit_once():
        barrier.wait()
        result = submit(project["id"])
        with lock:
            outcomes.append(result)

    threads = [threading.Thread(target=submit_once) for _ in range(6)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    accepted = [task for status, task in outcomes if status == 202]
    rejected = [status for status, _ in outcomes if status == 409]
    for task in accepted:
        call("POST", f"/api/tasks/{task['id']}/cancel")
    for task in accepted:
        wait_task(task["id"])
    _, tasks = call("GET", f"/api/projects/{project['id']}/tasks")
    observed = {"201/202 数量": len(accepted), "409 数量": len(rejected),
                "任务历史条数": len(tasks)}
    assert len(accepted) == 1, observed
    assert len(rejected) == 5, observed
    assert len(tasks) == 1, observed
    return observed


def main() -> int:
    LIVE.start()
    try:
        run_case("E2E-01", "创建作品并从普通入口打开",
                 "服务已启动，数据库为空", "POST /api/projects，再 GET 详情",
                 "201；draft；0 个分镜", case_01)
        run_case("E2E-02", "AI 生成任务正常完成",
                 "已有作品，模型返回 3 个合法分镜", "提交 AI 任务并轮询到终态",
                 "202；succeeded；项目 3 个分镜", case_02)
        run_case("E2E-03", "重复提交被拒绝",
                 "同一作品已有一个运行中的任务", "连续提交两次 AI 任务",
                 "第二次 409；任务历史只有 1 条", case_03)
        run_case("E2E-04", "刷新后重新附着任务",
                 "任务运行中，页面重新打开", "重新 GET 项目与任务列表，再轮询",
                 "仍能看到同一任务并拿到结果", case_04)
        run_case("E2E-05", "取消运行中的任务",
                 "AI 任务已进入 running", "POST 取消，等待模型迟到返回",
                 "cancelled；迟到结果不写入；项目仍为 draft", case_05)
        run_case("E2E-06", "模型输出校验失败",
                 "模型返回缺少字段的结果", "提交任务并轮询",
                 "failed/SCHEMA_ERROR；项目不被污染", case_06)
        run_case("E2E-07", "失败后重试且不重复写入",
                 "上一任务已失败", "POST 重试，轮询到成功",
                 "202；succeeded；任务 2 条；分镜 3 个", case_07)
        run_case("E2E-08", "服务重启后的任务恢复",
                 "数据库中遗留一条 running 任务", "重启服务，读取该任务并重试",
                 "failed/SERVER_RESTART；重试可成功", case_08)
        run_case("E2E-09", "放弃本次分镜",
                 "项目已有 3 个未确认分镜", "DELETE /storyboards",
                 "200；回到 draft；0 个分镜", case_09)
        run_case("E2E-10", "转人工、编辑与锁定",
                 "项目没有分镜", "PUT 人工分镜，PATCH 单格，确认后再放弃/生成",
                 "人工 3 格；确认后 409 拒绝覆盖", case_10)
        run_case("E2E-11", "AI 不可用时改用离线试排",
                 "AI 任务失败", "提交 mode=demo 的任务",
                 "demo 任务成功，项目获得 >=3 个分镜", case_11)
        run_case("E2E-12", "两个作品的任务交错执行",
                 "两个作品同时提交 AI 任务", "并行轮询两个任务",
                 "两个任务都成功，各自写入 3 个分镜", case_12)
        run_case("E2E-13", "无效输入被后端拒绝",
                 "剧情少于 100 字；mode 非法", "POST 项目与任务",
                 "两次均返回 422", case_13)
        run_case("E2E-14", "取消排队中的任务",
                 "两个任务占满工作槽，第三个在排队", "取消第三个任务",
                 "cancelled；前两个成功；第三个项目无分镜", case_14)
        run_case("E2E-15", "生成任务进行中禁止确认、人工覆盖与放弃",
                 "旧分镜存在，重新生成任务处于 running", "同时尝试确认、人工覆盖、放弃",
                 "三个请求均 409；任务结果正常写入", case_15)
        run_case("E2E-16", "并发重复提交只创建一个任务",
                 "同一作品没有活动任务", "6 个请求同时提交 AI 任务",
                 "1 个 202、5 个 409、任务历史 1 条", case_16)
    finally:
        LIVE.stop()

    passed = sum(1 for item in RESULTS if item["结果"] == "通过")
    summary = {
        "环境": {"Python": sys.version.split()[0], "数据库": str(DB_PATH),
                 "模型层": "测试内可注入假实现（成功/失败/慢响应）"},
        "合计": len(RESULTS), "通过": passed, "失败": len(RESULTS) - passed,
        "用例": RESULTS,
    }
    RESULTS_PATH.parent.mkdir(parents=True, exist_ok=True)
    RESULTS_PATH.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n",
                            encoding="utf-8")
    print(f"\n{passed}/{len(RESULTS)} 通过；结果写入 {RESULTS_PATH}")
    return 0 if passed == len(RESULTS) else 1


if __name__ == "__main__":
    raise SystemExit(main())
