import json,tempfile,unittest,base64,io
from pathlib import Path
from unittest.mock import Mock
from PIL import Image,ImageDraw
import job_runner as runner
import editorial_batch_v78 as grouped
import efficient_edit_v94 as v

def fixture(root,n,index):
    name=f'section_{index:02}'
    folder=root/name
    folder.mkdir(parents=True)
    frames=[];images=[]
    for i in range(0,n,20):
        count=min(n-i,20);cols=min(count,4)
        sheet=Image.new('RGB',(cols*320,((count+cols-1)//cols)*204))
        draw=ImageDraw.Draw(sheet)
        filename=f'frames_{i//20+1:02}.jpg'
        for j in range(count):
            k=i+j
            x=j%cols*320;y=j//cols*204
            draw.rectangle((x,y,x+319,y+179),fill=(k*3%256,70,160))
            draw.text((x+4,y+184),f'frame {k:03} | ~{100+k:.2f}s',fill='white')
            frames.append(dict(id=k,time=100+k,file=filename,tile=j))
        images.append(filename)
        sheet.save(folder/filename,quality=86)
    cid=f'c{index:04}'
    data=dict(name=name,source_start=100,source_end=100+n,frames=frames,images=images,
        items=[dict(clip_id=cid,start=115,end=100+n-15)],
        tracks=dict(primary=dict(lines=[dict(id=0,start=110,end=113,text='Sí, exact text!')])),
        audio=dict(pauses=[[114,115]],peaks=[[127,1]]))
    file=folder/'evidence.json';file.write_text(json.dumps(data))
    return dict(name=name,items=[cid],frames=n,sheets=len(images),evidence=v.edit.render.sha(file))

def build(root,counts):
    m=dict(schema=1,status='complete',video_id='abcdefghijk',plan_sha256='a'*64,
           sections=[fixture(root,n,i+1) for i,n in enumerate(counts)])
    (root/'manifest.json').write_text(json.dumps(m))
    return m

class EfficientReview(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory();self.addCleanup(t.cleanup)
        self.root=Path(t.name).resolve()
    def test_preserve(self):
        m=build(self.root,[77,62])
        _,by=grouped.sections(self.root)
        parts=grouped.group_parts(self.root,m,by,list(by))
        rules=grouped.V90_TRANSLATION_PROMPT+'\nVAULT_FIXTURE'
        new,short,stats=v.pack(parts,rules)
        self.assertEqual(stats[0],139)
        self.assertLess(stats[2],stats[1])
        self.assertLess(stats[4],stats[3])
        self.assertIn(grouped.GROUP_FORMAT,short)
        self.assertTrue(short.endswith('VAULT_FIXTURE'))
        self.assertIn('subtitle_translations',short)
        self.assertIn('post_description',short)
        self.assertIn('boundary_review',short)
        for p in new[1:]:
            if p['type']=='input_text':
                e=json.loads(p['text']);orig=by[e['name']]
                self.assertEqual(e['frames'],[[f['id'],f['time']] for f in orig['frames']])
                self.assertEqual(e['tracks']['primary']['lines'],[[0,110,113,'Sí, exact text!']])
                self.assertEqual(e['audio'],orig['audio'])
                self.assertEqual(e['items'],orig['items'])
                offset=0
            else:
                im=Image.open(io.BytesIO(base64.b64decode(p['image_url'].split(',')[1])))
                top=0
                for j in range(0,min(20,len(e['frames'])-offset),4):
                    h=135 if any(12<=k<=len(e['frames'])-10 for k in range(offset+j,min(offset+j+4,len(e['frames'])))) else 108
                    for col in range(min(4,len(e['frames'])-offset-j)):
                        red=im.getpixel((col*im.width//min(4,len(e['frames'])-offset)+90,top+45))[0]
                        self.assertLessEqual(abs(red-3*(offset+j+col)),4)
                    top+=h+22
                self.assertEqual(top,im.height)
                offset+=20
    def check_receipt(self,legacy,group):
        root=self.root
        build(root,[62,77] if group else [62])
        module=grouped if group else v.edit
        if group:self.assertTrue(grouped.enable(root))
        rows=[dict(section=f'section_{i:02}',decisions=[dict(clip_id=f'c{i:04}',outcome='reject',reason='Repetitive routine.')]) for i in range(1,3)]
        provider=Mock(return_value=json.dumps(dict(sections=rows) if group else dict(decisions=rows[0]['decisions'])))
        b=runner.RequestBudget(root/'requests',1,1,provider)
        b.stage='editing'
        req=b if legacy else v.EditingRequest(b)
        original=b.editorial
        def crash(*args):
            return original(*args[:-1],Mock(side_effect=OSError('temporary lock')))
        b.editorial=crash
        with self.assertRaises(OSError):module.review(root,None,'model',1,request=req)
        resumed=v.EditingRequest(runner.RequestBudget(root/'requests',1,1,provider))
        self.assertTrue(module.has_pending(root,'model',resumed))
        result=module.review(root,None,'model',1,request=resumed)
        self.assertEqual(result['reviewed_sections'],2 if group else 1)
        self.assertEqual(provider.call_count,1)
        self.assertFalse(resumed.recoverable)
    def test_single(self):self.check_receipt(False,False)
    def test_group(self):self.check_receipt(False,True)
    def test_old_single(self):self.check_receipt(True,False)
    def test_old_group(self):self.check_receipt(True,True)
