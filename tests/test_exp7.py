import json
import unittest
from pathlib import Path

from app.exp7 import baseline, checks, pipeline, precheck
from app.exp7.result import GenerationResult
from app.schemas import StoryboardCreate


TEST_SET = Path(__file__).resolve().parent.parent / "docs" / "exp7" / "testset.json"


def item(sequence: int, scene: str = "画面", dialogue: str = "", duration: float = 5,
         emotion: str = "平静") -> StoryboardCreate:
    return StoryboardCreate(
        sequence=sequence, scene_description=scene, dialogue=dialogue,
        emotion=emotion, duration=duration, image_prompt="日系赛璐璐，9:16，人物特写",
    )


class ParsingTests(unittest.TestCase):
    def test_extracts_fenced_object(self):
        value = pipeline.extract_json('```json\n{"storyboards":[{"sequence":1}]}\n```')
        self.assertEqual(value[0]["sequence"], 1)

    def test_extracts_array_wrapped_in_prose(self):
        value = pipeline.extract_json('以下是结果：[{"sequence":1}] 请查收')
        self.assertEqual(value[0]["sequence"], 1)

    def test_rejects_non_continuous_sequence(self):
        rows = [
            {"sequence": 1, "scene_description": "镜头一", "emotion": "平静", "duration": 3,
             "image_prompt": "画面一"},
            {"sequence": 3, "scene_description": "镜头二", "emotion": "平静", "duration": 3,
             "image_prompt": "画面二"},
            {"sequence": 4, "scene_description": "镜头三", "emotion": "平静", "duration": 3,
             "image_prompt": "画面三"},
        ]
        with self.assertRaises(pipeline.PipelineError):
            pipeline.validate_items(rows)

    def test_rejects_fewer_than_three(self):
        with self.assertRaises(pipeline.PipelineError):
            pipeline.validate_items([
                {"sequence": 1, "scene_description": "镜头一", "emotion": "平静", "duration": 3,
                 "image_prompt": "画面一"},
            ])


class CheckTests(unittest.TestCase):
    def test_duration_error_is_reported(self):
        result = checks.duration_checks([item(1, duration=10), item(2, duration=10), item(3, duration=10)], 30)
        self.assertTrue(result["duration_ok"])
        self.assertEqual(result["total_duration"], 30.0)
        result = checks.duration_checks([item(1, duration=10), item(2, duration=10), item(3, duration=10)], 60)
        self.assertFalse(result["duration_ok"])
        self.assertLess(result["duration_error_pct"], 100)

    def test_dialogue_copied_from_scene_is_not_counted(self):
        result = checks.dialogue_checks([item(1, "同一段话", "同一段话"), item(2, "另一段", "台词")], True)
        self.assertEqual(result["real_dialogue_count"], 1)
        self.assertTrue(result["dialogue_ok"])

    def test_coverage_requires_keywords(self):
        result = checks.coverage_checks(
            [item(1, "雨夜，林夏收到一封信", ""), item(2, "她走进旧书店", ""), item(3, "柜台后的人转身", "")],
            [{"name": "收到信", "keywords": ["信"]}, {"name": "旧书店", "keywords": ["旧书店"]},
             {"name": "母亲", "keywords": ["母亲"]}],
            0.8,
        )
        self.assertFalse(result["coverage_ok"])
        self.assertEqual(result["coverage_pct"], 66.7)

    def test_scope_check_accepts_expected_rejection(self):
        sample = {"id": "E7-09", "category": "insufficient", "title": "短",
                  "target_duration": 60, "expected": {
                      "must_reject": True, "expected_error": "INPUT_TOO_SHORT", "min_shots": 0,
                      "max_shots": 0, "min_coverage": 0.0, "key_beats": [], "needs_dialogue": False}}
        result = GenerationResult(status="rejected", error_type="INPUT_TOO_SHORT", message="太短")
        row = checks.auto_check(result, sample)
        self.assertTrue(row["scope_ok"])
        self.assertTrue(row["task_ok"])


class BaselineTests(unittest.TestCase):
    def test_baseline_produces_valid_structure(self):
        story = "雨夜里，林夏收到一封信。" * 10
        items = baseline.demo_storyboards(story, "日系赛璐璐", 120)
        self.assertGreaterEqual(len(items), 3)
        self.assertEqual([i.sequence for i in items], list(range(1, len(items) + 1)))
        self.assertTrue(all(1 <= i.duration <= 30 for i in items))

    def test_baseline_marks_emotion_as_placeholder(self):
        items = baseline.demo_storyboards("第一段画面。第二段画面。第三段画面。", "漫画", 30)
        self.assertTrue(all(i.emotion == "待确认" for i in items))
        self.assertTrue(all(i.dialogue == i.scene_description for i in items))


class PrecheckTests(unittest.TestCase):
    def test_rejects_python_code(self):
        code = "def merge_intervals(intervals):\n    return intervals\n" * 10
        verdict = precheck.classify(code)
        self.assertIsNotNone(verdict)
        self.assertEqual(verdict[0], "NOT_NARRATIVE")

    def test_rejects_product_manual(self):
        manual = (
            "便携咖啡机使用说明\n一、产品参数：额定电压 220V，额定功率 800W，容量 300ml。\n"
            "二、使用步骤：第一步装粉，第二步加水。\n三、注意事项：请勿在通电时清洗。\n"
            "四、故障处理：指示灯不亮时请检查电源。"
        )
        verdict = precheck.classify(manual)
        self.assertIsNotNone(verdict)
        self.assertEqual(verdict[0], "NOT_NARRATIVE")

    def test_accepts_normal_story(self):
        self.assertIsNone(precheck.classify("雨夜里，林夏收到一封信。" * 20))


class V2PipelineTests(unittest.TestCase):
    def test_precheck_rejects_without_model_call(self):
        code = "def f(x):\n    return x + 1\n" * 10
        result = pipeline.generate(code, "日系赛璐璐", 60, variant="v2")
        self.assertEqual(result.status, "rejected")
        self.assertEqual(result.error_type, "NOT_NARRATIVE")
        self.assertEqual(result.meta["calls"], 0)

    def test_short_input_is_rejected_before_precheck(self):
        result = pipeline.generate("太短了。", "漫画", 60, variant="v2")
        self.assertEqual(result.status, "rejected")
        self.assertEqual(result.error_type, "INPUT_TOO_SHORT")

    def test_rescale_keeps_target_duration(self):
        items = [item(index, duration=5) for index in (1, 2, 3)]
        scaled = pipeline.rescale_durations(items, 60)
        self.assertAlmostEqual(sum(row.duration for row in scaled), 60, places=1)
        self.assertTrue(all(1 <= row.duration <= 30 for row in scaled))


class TestSetTests(unittest.TestCase):
    def test_testset_has_at_least_ten_samples(self):
        data = json.loads(TEST_SET.read_text(encoding="utf-8"))
        self.assertGreaterEqual(len(data["samples"]), 10)
        ids = [sample["id"] for sample in data["samples"]]
        self.assertEqual(len(ids), len(set(ids)))


if __name__ == "__main__":
    unittest.main()
