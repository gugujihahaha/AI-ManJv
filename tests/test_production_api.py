"""API downloads and range requests in an isolated workspace."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
from app.main import app
from app.config import settings
from app.database import initialize_database
from app import repository
from app.schemas import ProjectCreate
from app.services import production as p

class ProductionAPITests(unittest.TestCase):
    def test_downloads_range_and_private_file_denial(self):
        with tempfile.TemporaryDirectory() as temp:
            original=settings.database_path
            object.__setattr__(settings,'database_path',Path(temp)/'test.db')
            try:
                initialize_database()
                project=repository.create_project(ProjectCreate(title='测试',story_text='雨夜里她收到一封信，决定回家寻找失踪多年的哥哥。'*8))
                pid=project['id']
                with patch.object(p,'ROOT',Path(temp)/'media'):
                    p.save(pid,{'status':'succeeded','shots':{}})
                    for name in ['movie.mp4','editable.zip','jianying.zip','subtitles.srt','timeline.json']:
                        (p.folder(pid)/name).write_bytes(b'x'*200)
                    client=TestClient(app)
                    for name in ['movie.mp4','editable.zip','jianying.zip','subtitles.srt','timeline.json']:
                        self.assertEqual(client.get(f'/api/projects/{pid}/media/{name}').status_code,200)
                    self.assertEqual(client.get(f'/api/projects/{pid}/media/manifest.json').status_code,404)
                    response=client.get(f'/api/projects/{pid}/media/movie.mp4',headers={'Range':'bytes=0-99'})
                    self.assertEqual(response.status_code,206); self.assertEqual(len(response.content),100)
            finally: object.__setattr__(settings,'database_path',original)
