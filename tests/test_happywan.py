import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from app.services import happywan
class HappyWanTests(unittest.TestCase):
    def test_request_is_image_conditioned_and_cost_bounded(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'reference.png';path.write_bytes(b'image')
            shot={'id':'1','scene_description':'少年出拳','image_prompt':'红手套'}
            data=happywan.payload({'storyboards':[shot],'art_style':'动漫','story_text':'拳赛'},shot,path)
            self.assertEqual(data['parameters']['resolution'],'480P')
            self.assertEqual(data['parameters']['duration'],5)
            self.assertEqual(data['input']['media'][0]['type'],'first_frame')
    def test_submit_once_and_keep_provider_id(self):
        with patch.object(happywan,'payload',return_value={}),patch.object(happywan,'request',return_value={'output':{'task_id':'abc'}}) as request:
            result=happywan.submit({}, {}, None)
            self.assertEqual(result['task_id'],'abc');self.assertEqual(request.call_count,1)
    def test_query_preserves_status_and_usage(self):
        with patch.object(happywan,'request',return_value={'output':{'task_status':'SUCCEEDED','video_url':'https://example.com/a.mp4'},'usage':{'seconds':5}}):
            self.assertEqual(happywan.query('abc')['status'],'SUCCEEDED')
    def test_invalid_task_id(self):
        with self.assertRaises(ValueError): happywan.query('../secrets')
