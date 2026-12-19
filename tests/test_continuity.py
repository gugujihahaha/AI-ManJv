import unittest
from app.services.continuity import image_prompt

class ContinuityTests(unittest.TestCase):
    def test_middle_shot_receives_both_neighbors_and_identity_anchor(self):
        shots=[{'id':str(i),'scene_description':name,'image_prompt':name} for i,name in enumerate(['红手套准备','侧身闪避','直拳命中'])]
        p={'art_style':'动漫','story_text':'拳赛','storyboards':shots}
        prompt=image_prompt(p,shots[1])
        for value in ['红手套准备','侧身闪避','直拳命中','前镜','后镜','首镜造型依据']: self.assertIn(value,prompt)
    def test_endpoints_do_not_wrap_around(self):
        shots=[{'id':'a','scene_description':'起点'},{'id':'b','scene_description':'终点'}]
        p={'art_style':'动漫','story_text':'故事','storyboards':shots}
        self.assertIn('"前镜": null',image_prompt(p,shots[0]))
        self.assertIn('"后镜": null',image_prompt(p,shots[1]))
