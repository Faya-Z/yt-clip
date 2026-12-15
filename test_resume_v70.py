"""Resume regression matching a legacy 33/34-batch job at 14 attempts.
Requires the saved replay fixture, never dispatches live AI or media requests.
"""
import hashlib,json,os,shutil,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import discovery_v68 as old
import job_runner as j
import pipeline as p


def answer(packet,events=None):
    events=events or {}
    return dict(decisions=[dict(block_id=b['id'],outcome='needs_media' if b['id'] in events else 'reject',reason='Synthetic migration fixture only',events=[events[b['id']]] if b['id'] in events else []) for b in packet['blocks']])


class LegacyResumeTests(unittest.TestCase):
    def run_case(self,receipt):
        source=os.environ.get('STREAMCUT_RELEASE_JOB')
        if not source:self.skipTest('Set STREAMCUT_RELEASE_JOB to saved replay job')
        base=Path(source)
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);job=root/'discovery';shutil.copyfile(base/'source.zip',root/'source.zip')
            shutil.copytree(base/'discovery',job,ignore=shutil.ignore_patterns('responses','partial_v69','active_discovery_v68.json','active_discovery_v69.json'))
            state,m,packets=p.job_scope(job);self.assertEqual(len(packets),34);vid=m['video_id'];model='gpt-6.3-astra'
            events={}
            # Two deliberately synthetic hypotheses anchored in actual frames.
            for _,q in packets[:10]:
                for b in q['blocks']:
                    for i in b['frame_ids']:
                        t=m['frames'][i][0];a=max(b['context'][0],t-10);z=min(b['context'][1],t+10)
                        if b['core'][0]<=t<b['core'][1] and a<=t<z and z-a>=8:
                            events[b['id']]=dict(start=a,end=z,event_time=t,premise='Synthetic fixture event',payoff_to_check='Synthetic fixture payoff',evidence=[['frame',i]],priority='high');break
                    if len(events)>=2:break
                if len(events)>=2:break
            self.assertEqual(len(events),2)
            for _,q in packets[:-1]:p.accept(job,m,q,p.decode_discovery(json.dumps(answer(q,events)),m,q),model,'ChatGPT plan')
            j.write(root/'settings.json',dict(schema=1,video_id=vid,model=model,max_seconds=240,local_sha256=None))
            old_files={f.name:f.read_bytes() for f in (job/'responses').glob('*.json')}
            requests=root/'requests';requests.mkdir();last=packets[-1:];packet,parts=old.content_for(job,state,m,last);raw=json.dumps(answer(packet));key=j.fingerprint(dict(model=model,content=parts,instructions=old.PROMPT));checksum=hashlib.sha256(raw.encode()).hexdigest()
            for i in range(1,15):
                row=dict(attempt=i,status='received',request_sha256=key if i==14 else f'fixture-{i}',response_sha256=checksum,model=model,usage={'total_tokens':100})
                j.write(requests/f'{i:06}.json',row)
            if receipt:
                j.write(requests/'pending'/(key+'.json'),dict(request_sha256=key,raw=raw))
                j.write(job/'active_discovery_v68.json',dict(schema=1,package_id=m['package_id'],batches=[packet['batch_id']]))
            seen=[]
            def mock(s,mod,content,prompt,**kw):
                doc=json.loads(content[0]['text']);kw['usage_observer']({'total_tokens':20})
                if 'blocks' in doc:
                    seen.append('discovery');self.assertEqual(len(doc['blocks']),7);return json.dumps(answer(doc))
                seen.append('ranking');return json.dumps(dict(order=list(reversed(range(len(doc['candidates']))))))
            # Existing cap is respected. No media retrieval until a fresh run
            # has an allowance for editing. A saved receipt costs zero calls.
            budget=j.RequestBudget(requests,1 if receipt else 2,16,mock)
            with patch.object(j,'call',side_effect=AssertionError('No media at cap')),patch.object(j.cloud,'http',side_effect=AssertionError('No live AI')):
                result=j.run(root,vid,budget,None,model,max_seconds=240)
            self.assertEqual(result['status'],'paused');self.assertEqual(result['discovery']['reviewed_batches'],34)
            self.assertEqual(seen,['ranking'] if receipt else ['discovery','ranking']);self.assertEqual(budget.used,len(seen));self.assertEqual(len(budget.entries),14+len(seen))
            self.assertTrue((root/'candidate_ranking.json').exists());self.assertTrue((root/'media_pages.json').exists());self.assertFalse(budget.recoverable)
            self.assertFalse((root/'page_001').exists())
            for name,data in old_files.items():self.assertEqual((job/'responses'/name).read_bytes(),data)
    def test_legacy_response_recoverable(self):self.run_case(True)
    def test_legacy_response_missing(self):self.run_case(False)

if __name__=='__main__':unittest.main()
