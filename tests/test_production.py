"""Media workflow regression tests use isolated files and no external services."""
import io
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch
from PIL import Image
from app.services import production as p

class ProductionTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.root=patch.object(p,'ROOT',Path(self.tmp.name)); self.root.start(); self.addCleanup(self.root.stop)
        self.pid=str(uuid.uuid4()); self.sids=[str(uuid.uuid4()) for _ in range(3)]
        self.project={'id':self.pid,'status':'storyboard_confirmed','title':'测试','voice':'青年男声','storyboards':[{'id':sid,'sequence':i+1,'duration':1,'dialogue':'','emotion':'平静'} for i,sid in enumerate(self.sids)]}
        buf=io.BytesIO(); Image.new('RGB',(32,32),'blue').save(buf,format='PNG'); self.image=buf.getvalue()
    def test_confirmation_required(self):
        self.project['status']='draft'
        with self.assertRaisesRegex(ValueError,'确认'): p.start(self.project)
    def test_upload_invalidates_exports(self):
        p.save(self.pid,{'status':'succeeded','shots':{},'video':'movie.mp4','editable':'editable.zip'})
        result=p.upload(self.project,self.sids[0],self.image)
        self.assertIsNone(result['video']); self.assertEqual(result['shots'][self.sids[0]]['image_source'],'upload')
    def test_interrupted_job_is_retryable(self):
        p.save(self.pid,{'status':'running','shots':{self.sids[0]:{'image':'saved.png'}}})
        result=p.status(self.pid)
        self.assertEqual(result['status'],'failed'); self.assertIn(self.sids[0],result['shots'])
    def test_failed_image_preserves_prior_assets_and_retry_skips_them(self):
        data={'status':'running','shots':{}}
        with patch.object(p,'generate_image',side_effect=[self.image,RuntimeError('timeout')]),patch.object(p,'audio',return_value=1):
            p.worker(self.project,data,None,True,False)
        self.assertEqual(data['status'],'failed')
        first=p.folder(self.pid)/f'{self.sids[0]}.png'; before=first.read_bytes()
        # Simulate the saved WAV that the mocked audio writer would create.
        (p.folder(self.pid)/f'{self.sids[0]}.wav').write_bytes(b'cached')
        with patch.object(p,'generate_image',return_value=self.image) as generator,patch.object(p,'audio',return_value=1),patch.object(p,'render',return_value=3):
            p.worker(self.project,data,None,True,False)
        self.assertEqual(generator.call_count,2); self.assertEqual(before,first.read_bytes()); self.assertEqual(data['status'],'succeeded')
    def test_single_image_rerun_preserves_cached_audio_and_other_images(self):
        data={'status':'running','shots':{}}
        for sid in self.sids:
            (p.folder(self.pid)/f'{sid}.png').write_bytes(self.image)
            (p.folder(self.pid)/f'{sid}.wav').write_bytes(b'audio')
            data['shots'][sid]={'image':f'{sid}.png','audio':f'{sid}.wav','duration':1,'muted':False}
        with patch.object(p,'generate_image',return_value=self.image) as generator,patch.object(p,'audio') as audio,patch.object(p,'render',return_value=3):
            p.worker(self.project,data,self.sids[1],False,False)
        self.assertEqual(generator.call_count,1); audio.assert_not_called()
        for sid in self.sids: self.assertEqual((p.folder(self.pid)/f'{sid}.wav').read_bytes(),b'audio')
    def test_invalid_upload_rejected(self):
        with self.assertRaises(OSError): p.upload(self.project,self.sids[0],b'not an image')
