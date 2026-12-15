"""Delivery and compatibility regressions; no remote calls or user Downloads writes."""
import tempfile, unittest, shutil
from pathlib import Path
from unittest.mock import patch, Mock
from fastapi.testclient import TestClient
import download_exports_v83 as d, web_app as w, review_v73 as r
from test_web_app import VID,HOST,TOKEN,AUTH

class Delivery(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory();self.addCleanup(t.cleanup);self.root=Path(t.name);self.job=self.root/'Jobs'/VID;self.archive=self.job/'Exports';self.archive.mkdir(parents=True);self.dest=self.root/'Downloads'/'StreamCut';self.digest=r.batch.sha(self._make());self.source=self.archive/f'{VID}_page_001_c0000_1080p_{self.digest[:12]}.mp4';(self.archive/'fixture').rename(self.source)
    def _make(self):
        p=self.archive/'fixture';p.write_bytes(b'approved video fixture');return p
    def test_default_custom_and_collision(self):
        with patch.object(d,'default_folder',return_value=self.dest):
            self.assertEqual(d.folder(self.root),self.dest);self.assertFalse(self.dest.exists())
            path=d.save(self.root,self.source,self.digest);self.assertEqual(path.parent,self.dest);self.assertEqual(path.read_bytes(),self.source.read_bytes());self.assertEqual(d.save(self.root,self.source,self.digest),path)
            path.write_bytes(b'user edited file');second=d.save(self.root,self.source,self.digest);self.assertNotEqual(second,path);self.assertEqual(path.read_bytes(),b'user edited file');self.assertEqual(d.save(self.root,self.source,self.digest),second)
            custom=self.root/'Custom folder';custom.mkdir();d.set_folder(self.root,str(custom));self.assertEqual(d.folder(self.root),custom);self.assertEqual(d.save(self.root,self.source,self.digest).parent,custom)
            with self.assertRaises(ValueError):d.set_folder(self.root,'relative')
            with self.assertRaises(ValueError):d.set_folder(self.root,str(self.root/'missing'))
            d.set_folder(self.root,'');self.assertEqual(d.folder(self.root),self.dest)
    def test_corruption_and_copy_failure(self):
        with patch.object(d,'default_folder',return_value=self.dest):
            c=w.Controller(self.root,account=Mock());path,err=c.deliver(self.source,self.digest);self.assertIsNone(err);self.assertTrue(Path(path).is_file())
            self.source.write_bytes(b'changed');self.assertRaises(ValueError,d.archived,self.job,self.source.name);self.assertRaises(ValueError,d.save,self.root,self.source,self.digest)
            path,err=c.deliver(self.source,self.digest);self.assertIsNone(path);self.assertIn('no rendering needed',err);self.assertTrue(self.source.exists())
    def test_api_settings_library_copy_and_session(self):
        c=w.Controller(self.root,account=Mock());custom=self.root/'Custom';custom.mkdir()
        with patch.object(d,'default_folder',return_value=self.dest),TestClient(w.create_app(c,HOST,TOKEN),base_url='http://'+HOST) as client:
            self.assertEqual(client.get('/api/downloads').status_code,403)
            res=client.get('/api/downloads',headers=AUTH);self.assertEqual(res.status_code,200);self.assertEqual(res.json()['items'][0]['name'],self.source.name)
            self.assertEqual(client.post('/api/downloads/settings',json={'folder':str(custom)},headers=AUTH).status_code,200)
            data={'job_id':VID,'name':self.source.name};res=client.post('/api/downloads/copy',json=data,headers=AUTH);self.assertEqual(res.status_code,200,res.text);self.assertEqual(Path(res.json()['path']).parent,custom)
            self.assertEqual(client.post('/api/downloads/copy',json=data|{'name':'../fixture'},headers=AUTH).status_code,400)
            with patch.object(d,'open_folder',return_value=str(custom)) as op:
                self.assertEqual(client.post('/api/downloads/open',json={},headers=AUTH).json()['folder'],str(custom));op.assert_called_once_with(self.root)
            c.run={'running':True};self.assertEqual(client.post('/api/downloads/settings',json={'folder':''},headers=AUTH).status_code,400);c.run=None
if __name__=='__main__':unittest.main()
