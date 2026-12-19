"""Staged deferred screening, with completed footage feedback between groups.
Existing journals are not migrated. Unassessed hypotheses are not rejections.
"""
from pathlib import Path
import adaptive_planner as a
import initial_planner as initial
import cloud_editor as cloud
import pipeline as p
import edit_job as edit

GROUP=20
REUSE_ADMISSION = dict(schema=1, strategy='reuse_initial_admission_v77')
PAIR_ADMISSION = dict(schema=2, strategy='paired_admission_v95')


def extended_feedback(root,base,records):
    original=initial.feedback(root,base)
    outcomes=list(original['outcomes'])
    for rec in records:
        plan=rec['plan'];folder=Path(root)/f'page_{rec["page"]:03}'/'editing'
        doc=p.load(edit.finish(folder)['decisions'])
        if doc['video_id']!=base['video_id'] or doc['plan_sha256']!=a.fingerprint(plan):raise ValueError('Adaptive round feedback plan mismatch')
        cuts = {c['clip_id']:c for c in doc['cuts']}
        rejected = {c['clip_id']:c for c in doc['rejected']}
        ids = {item['clip_id'] for item in plan['items']}
        if len(doc['cuts'])+len(doc['rejected'])!=len(ids) or (cuts.keys() | rejected.keys())!=ids:
            raise ValueError('Adaptive round feedback outcome mismatch')
        for item,candidate in zip(plan['items'],a.choices(rec),strict=True):
            cid=item['clip_id']
            i=candidate['event_index']
            if cid in cuts:
                row=cuts[cid]
                outcomes.append(dict(id=i,outcome='proposed',anchor=row['event_anchor'][:300],duration=round(row['end']-row['start'],2)))
            else:
                row=rejected[cid]
                outcomes.append(dict(id=i,outcome=row['outcome'],reason=row['reason'][:300]))
    return dict(schema=1,base_sha256=a.fingerprint(base),outcomes=outcomes)


def slots(root,base,ledger,model,initial_assessment=None):
    ids=a.eligible(ledger,base);done={}
    if initial_assessment is not None:
        rows=initial.validate({'decisions':initial_assessment},ledger)
        done={row['id']:row for row in rows if row['id'] in ids and row['outcome']=='review'}
        # New plans put admitted-but-over-budget leads first. This preserves
        # append-only record ordering when later deferred leads are promoted.
        if ids[:len(done)]!=[i for i in ids if i in done]:raise ValueError('Initial admission priority mismatch')
    ids=[i for i in ids if i not in done]
    groups=[ids[i:i+GROUP] for i in range(0,len(ids),GROUP)];root=Path(root)/'adaptive_rounds';pending=None;completed=0
    for n,scope in enumerate(groups,1):
        directory=root/f'round_{n:03}';snapshot=directory/'feedback.json';result=directory/'adaptive_screening.json'
        if not snapshot.exists():
            if directory.exists() and any(x for x in directory.iterdir() if not x.name.startswith('.tmp-')):raise ValueError('Missing adaptive round snapshot')
            pending=(directory,scope,None);break
        feedback=p.load(snapshot)
        if feedback.get('schema')!=1 or feedback.get('base_sha256')!=a.fingerprint(base) or not isinstance(feedback.get('outcomes'),list):raise ValueError('Invalid adaptive round snapshot')
        if not result.exists() or (directory/'adaptive_screening_active.json').exists():
            pending=(directory,scope,feedback);break
        saved=p.load(result)
        expected=dict(schema=1,ledger_id=ledger['ledger_id'],base_sha256=a.fingerprint(base),model=model,scope=scope,feedback_sha256=a.fingerprint(feedback))
        if any(saved.get(k)!=v for k,v in expected.items()):raise ValueError('Saved adaptive round differs')
        rows,errors=a.validated_rows({'decisions':saved.get('decisions')},ledger,scope)
        if errors:raise errors[0]
        done.update(rows);completed+=1
    # No skipping ahead in the journal. Seeded admissions have no round files.
    allowed=completed+(1 if pending and pending[0].exists() else 0)
    if len(list(root.glob('round_*')))>allowed:raise ValueError('Non-sequential adaptive round journal')
    return done,pending


def all_rows(base,done):
    # Internal placeholders allow reuse of the append-only planning validation;
    # never present them as screened outcomes or send them to the model.
    return [done.get(i,dict(id=i,outcome='defer',reason='Not yet assessed in this continuation')) for i in base['deferred']]


def run(root,m,ledger,base,session,model,budget,cap,summary,process,emit,pause,*,initial_assessment=None,auto_expand=False,pair=False):
    root=Path(root)
    while True:
        done,pending=slots(root,base,ledger,model,initial_assessment);rows=all_rows(base,done)
        records=a.load_records(root,m,ledger,base,rows,cap,pair=pair)
        st=a.state(m,ledger,base,rows,records,cap)
        if auto_expand and st['over_budget'] and not budget.paused and budget.remaining and not budget.recoverable:
            from analysis_config_v85 import expanded
            new_cap=expanded(cap,m['duration'],base['conservative_seconds'])
            if new_cap>cap:
                emit(f'Adaptive allowance expanded {cap}s → {new_cap}s for {len(st["over_budget"])} admitted leads; not a download target.')
                cap=new_cap;cloud.atomic_json(root/'adaptive_limit.json',dict(schema=1,additional_seconds=cap));continue
        summary['adaptive_seconds']=cap
        unassessed=len(base['deferred'])-len(done);screened=len(st['screened'])-unassessed
        summary.update(adaptive_selected=st['processed'],adaptive_seconds_committed=st['seconds'],adaptive_screened=screened,adaptive_unassessed=unassessed,adaptive_duplicate_hypotheses=len(st['duplicates']),adaptive_pending=len(st['pending']),adaptive_over_budget=len(st['over_budget']),adaptive_complete=not(st['pending'] or st['over_budget'] or unassessed),media_pages=len(base['pages'])+len(records),selected_events=len(base['chosen'])+st['processed'],planned_footage_seconds=round(base['conservative_seconds']+st['seconds'],3),deferred_events=screened+unassessed+len(st['pending'])+len(st['over_budget']))
        # Reopen durable results once per call to preserve the total count.
        summary['previews']=process(records)
        emit(f'Adaptive rounds: {len(done)}/{len(base["deferred"])} leads screened; {st["seconds"]:.1f}/{cap} additional seconds committed; {screened} deferred after screening.')
        # Resume a started screening before starting another media operation.
        if pending and pending[2] is not None:
            directory,scope,feedback=pending
        elif st['pending']:
            if budget.paused or not budget.remaining or budget.recoverable:raise pause('Adaptive review paused before next candidate; saved clips retained.')
            new_page=a.save_next(root,m,ledger,base,rows,records,cap,pair=pair)
            if new_page and new_page['schema']==2:
                emit('Two admitted leads share this page. Each keeps its own evidence and decision.')
            continue
        elif pending:
            # An eight-second interval with 15-second handles may use less at a
            # replay edge. Ten seconds is a conservative minimum incl. margin.
            if min(cap,max(0,m['duration']*.89-base['conservative_seconds']))-st['seconds']<10:
                if not auto_expand:return
                from analysis_config_v85 import expanded
                if expanded(cap,m['duration'],base['conservative_seconds'])<=cap:return
            if budget.paused or not budget.remaining or budget.recoverable:raise pause('Adaptive screening paused before next group; saved clips retained.')
            directory,scope,_=pending;feedback=extended_feedback(root,base,records)
            directory.mkdir(parents=True,exist_ok=True);cloud.atomic_json(directory/'feedback.json',feedback)
        else:return
        summary['feedback_events']=len(feedback['outcomes'])
        a.screening(directory,m,ledger,base,session,model,budget,feedback=feedback,only_ids=scope,reconsider=initial_assessment is not None,source_root=root)
