import unittest
from app.services.animatic import render_animatic

class AnimaticTests(unittest.TestCase):
    def test_story_cannot_break_out_of_data_script(self):
        page = render_animatic({'title': '</script><script>alert(1)</script>', 'storyboards': []})
        self.assertNotIn('</script><script>alert(1)', page)
        self.assertIn('\\u003c/script', page)
        self.assertIn('application/json', page)

    def test_unicode_story_is_preserved(self):
        page = render_animatic({'title': '雨夜的信', 'storyboards': [{'dialogue': '你好'}]})
        self.assertIn('雨夜的信', page)
        self.assertIn('你好', page)
