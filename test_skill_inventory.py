"""Synthetic-only end-to-end checks. No network, user files, model or DB import."""
from collections import Counter
from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

import contribution_sources as cs
import skill_decisions as dec
import skill_find as find
import skill_ids as ids
import skill_inventory as inv
import skill_projection as projection
import skill_recall as recall
import skill_refresh as fresh
import skill_sources as src
from skill_cli import choose
from test_skill_alignment import fake


def example(n,request,tags,*,reply='Example',thread='one',projects=(),when='2026-03-02T10:01:02Z'):
    v=fake(n,when,text=request)
    v.thread=thread
    v.message='input-'+str(n)
    v.body_hash=cs.digest(request)
    v.owner_reply_state='linked' if reply else 'no-visible-text'
    v.input_kind='text' if request else 'media'
    v.response=reply
    v.reply_digest=src.checksum(reply) if reply else None
    v.paired=bool(reply)
    v.complete=v.paired
    v.reply_parts=(('a',v.reply_digest,len(reply)),) if reply else ()
    v.reply_phases='F' if reply else ''
    v.native_thread=thread
    v.reply_refs=(('a','a',v.reply_digest),) if reply else ()
    row=ids.locator(v)
    row.update(conversation=v.conversation,position=n,conversationLength=2,reading=inv.lineage([]),
               words=cs.count_words(request),replyWords=cs.count_words(reply or ''),matches=None,
               tags=tags,attribution=[dict(agreement='exact',support='both-reads') for _ in tags],
               primary=tags,contextual=tags,projects=list(projects),replyProjects=[],
               replyCount=int(bool(reply)),sourceLabels=[],reportedByAssistant=[],ownerReview=None,
               aliases=[],responseHash=cs.digest(reply) if reply else None)
    return row,v


def fixture():
    rows,sources=zip(
        example(1,'How does refraction work?', ['R2q.physics','E1q.physics'],reply='A prism changes direction',
                projects=('optics',)),
        example(2,'The diagram is missing a ray. Please revise.', ['V3d.physics','G2q.image'],
                projects=('optics',),reply=None),
        example(3,'I checked that physics diagram.', ['V4r.physics'],thread='two',when=None),
        example(4,'Use only the newest brief.', ['D3d.none'],thread='two'),
        example(5,'', ['C1c.none'],thread='three'),
        example(6,'Thanks', ['C4c.none'],thread='four'),
        example(7,'Compare these proofs.', ['R3q.math','V1q.math'],thread='four',when=None))
    ed=SimpleNamespace(items={v.ref:v for v in sources},count=Counter(),
                       reading=SimpleNamespace(coverage={},notes={},scopes={}))
    report=inv.evidence(rows,{},ed,{})
    doc=dict(schema=inv.SCHEMA,edition='a'*64,rows=sorted(rows,key=lambda x:x['id']),
             report=report,through='2026-03-02T10:01:02Z',scopeAt='2026-03-06T00:00:00Z',
             catalog=['optics','prism'],legend=ids.legend(rows))
    return json.loads(inv.compact(doc)),ed


def explorer_fixture():
    """One literal note covers untrusted markup and astral Unicode in the offline reader."""
    import skill_readings
    doc,_=fixture()
    row=next(r for r in doc['rows'] if 'R2q.physics' in r['tags'])
    row['attribution'][row['tags'].index('R2q.physics')]['unit']=[9,19]
    row['statements']=[dict(start=0,end=8,labels=['E1q']),dict(start=9,end=25,labels=['R2q'])]
    row['reading']=inv.lineage([skill_readings.Note('sol','synthetic','prism',
                                 '🌈 <style>not markup</style>',basis='linked')])
    return doc


class Inventory(TestCase):
    def test_statement_order_and_displayed_evidence_are_bound(self):
        row=next(r for r in explorer_fixture()['rows'] if 'statements' in r)
        row['inputCharacters']=25
        for unit in row['statements']:
            unit['window']='f'*64
        with self.assertRaisesRegex(ValueError,'unverified_statement'):
            inv.validate_statements(row)
        row['statements'][1]['end']=19
        inv.validate_statements(row)
        row['statements'].reverse()
        with self.assertRaisesRegex(ValueError,'wrong_statement_position'):
            inv.validate_statements(row)

    def test_verified_finder_excludes_note_and_response_text(self):
        import skill_explorer as explorer
        doc=explorer_fixture()
        html=explorer.render(doc,Path('synthetic.json'))
        self.assertNotIn('not markup',html)
        self.assertNotIn('A prism changes direction',html)
        row=next(r for r in doc['rows'] if 'R2q.physics' in r['tags'])
        self.assertTrue(all(explorer.seals(row)))
        altered=deepcopy(row)
        altered['replyPhases']='C'
        self.assertNotEqual(explorer.seals(row),explorer.seals(altered))
        altered=deepcopy(row)
        altered['replyParts'][0][0]='different'
        self.assertNotEqual(explorer.seals(row),explorer.seals(altered))

    def test_ids_link_exact_ordered_replies_only(self):
        doc,_=fixture()
        row=next(r for r in doc['rows'] if r['paired'])
        old=row['id'].replace('-SOL-','-UNK-')
        row['aliases']=[old]
        self.assertIs(find.get(doc,old),row)
        with self.assertRaises(ValueError):
            find.get(doc,row['id'][:30])
        row.update(replyDigest=src.checksum('first\nsecond'),responseHash=cs.digest('first\nsecond'),
                   replyParts=[('a',src.checksum('first'),5),('b',src.checksum('second'),6)],
                   replyCount=2,replyPhases='CF')
        parts=recall.response(row,'first\nsecond')
        self.assertEqual([x['phase'] for x in parts],['commentary','final_answer'])
        with self.assertRaises(ValueError):
            recall.response(row,'second\nfirst')
        with self.assertRaises(ValueError):
            recall.response(row,'first second')
        self.assertIsNone(recall.checked_input(row,'Different prompt'))
        row['replyParts'].reverse()
        with self.assertRaisesRegex(ValueError,'boundary'):
            recall.response(row,'first\nsecond')

    def test_visibility_and_aliases(self):
        doc,_=fixture()
        inv.validate(doc)
        row=doc['rows'][0]
        for field,bad in [('aliases',[doc['rows'][1]['id']]),('replyPhases','Z'),
                          ('tags',['D1d.none','D3d.none']),('tags',['V1q.math','C1c.none'])]:
            prior=row[field]
            row[field]=bad
            with self.assertRaises(ValueError):
                inv.validate(doc)
            row[field]=prior
        other=deepcopy(doc)
        other['rows'][0]['inputDigest']='1'*64
        with self.assertRaisesRegex(ValueError,'changed_input_revision'):
            ids.alias_table(doc['rows'],other['rows'])

    def test_source_splits_return_the_same_human_inputs_as_search(self):
        doc,_=fixture()
        doc['rows'][next(i for i,r in enumerate(doc['rows']) if 'V4r.physics' in r['tags'])]['replyProjects']=['optics']
        a=projection.export(doc)
        for name,action in a['actions'].items():
            for dimension,group in action['bySource'].items():
                option='harness' if dimension=='channels' else 'mention'
                self.assertEqual(set(group),set(a[dimension]))
                for role in projection.ROLES:
                    label=a['roles'][role]
                    self.assertEqual(sum(v[role] for v in group.values()),action['roles'][role])
                    for key,counts in group.items():
                        self.assertEqual(counts[role],find.lookup(doc,family=name,role=label,**{option:key})['total'])
        self.assertEqual(find.lookup(doc,mention='responses')['total'],1)
        self.assertEqual(find.lookup(doc,mention='other')['total'],3)

    def test_measurements(self):
        doc,_=fixture()
        p=projection.export(doc)
        self.assertEqual((p['active']['inputs'],p['context']['inputs'],p['measurements']['nontext']),(5,1,1))
        self.assertEqual(p['tagsPerInput'],[1,2,3,0])
        self.assertEqual(p['actions']['review']['roles'],dict(q=1,d=1,r=1))
        self.assertEqual(p['actions']['research']['also']['explain'],1)
        self.assertEqual(p['skills']['physics.review']['undated'],1)
        self.assertEqual(p['areas']['World']['inputs'],3)
        self.assertEqual(p['subjects']['physics']['inputs'],3)
        self.assertEqual(p['actions']['decide']['unspecified'],1)
        self.assertNotIn('none.decide',p['skills'])
        self.assertEqual(p['projects']['optics']['inputs'],2)
        self.assertEqual(p['projects']['optics']['links']['physics.research'],1)
        self.assertEqual(p['actions']['review']['kinds']['V3']['paired'],0)
        self.assertEqual(p['allText']['conversations'],3)
        self.assertEqual(p['measurements']['referencePairs'],1)
        self.assertEqual(sum(b['inputs'] for b in p['calendar']),6)
        self.assertEqual(p['mentions']['inputs']['inputs'],2)
        self.assertEqual(p['channels']['codex']['conversations'],3)
        self.assertEqual(sum(b['inputWords'] for b in p['calendar']),p['measurements']['inputWords'])

    def test_response_dates_are_separate_from_human_mentions(self):
        doc,_=fixture()
        seen=0
        for row in doc['rows']:
            if row['inputKind']=='text' and row['paired']:
                row['replyProjects']=['optics','prism']
                seen+=1
        data=projection.export(doc)
        p=data['projects']
        self.assertEqual(p['prism']['inputs'],0)
        self.assertEqual(p['prism']['responseOnly'],seen)
        self.assertEqual(p['optics']['inputs'],2)
        self.assertEqual(p['optics']['responseOnly'],seen-1)
        self.assertEqual(p['prism']['responseUndated'],2)
        self.assertEqual(p['prism']['responseFirst'],'2026-03-02')
        self.assertEqual(p['prism']['responseLast'],'2026-03-02')
        self.assertIsNone(p['prism']['first'])
        self.assertEqual(p['prism']['links'],{})

    def test_closed_projection(self):
        doc,_=fixture()
        raw=inv.compact(projection.export(doc))
        for key in ('id','occurrence','nativeInput','replyDigest','revision','inputMessage','sourceVersion'):
            if val:=doc['rows'][0].get(key):
                if len(val)>6:
                    self.assertNotIn(val,raw)
        for k in ('rawKey','nativeThread','actor','secret','label'):
            doc['rows'][0][k]='unexpectedCanary'
        doc['report']['reading']['anything']='unexpectedCanary'
        self.assertEqual(raw,inv.compact(projection.export(doc)))
        doc['rows'][0]['projects']=['unknown']
        with self.assertRaisesRegex(ValueError,'project'):
            projection.export(doc)

    def test_same_tag_intersection(self):
        doc,_=fixture()
        self.assertEqual(find.lookup(doc,family='review',role='asked',topic='physics')['total'],0)
        self.assertEqual(find.lookup(doc,family='review',topic='physics')['total'],2)
        self.assertEqual(find.lookup(doc,family='review',role='demonstrated')['total'],1)
        self.assertEqual(find.lookup(doc,topic='physics',limit=1)['next'],1)
        self.assertEqual(find.lookup(doc,topic='physics',since='2026-03-01')['total'],2)
        self.assertEqual(find.lookup(doc,code='R3',role='asked')['undated'],1)
        prompt=find.lookup(doc,code='R2')['hits'][0]['id']
        self.assertEqual(find.lookup(doc,thread=prompt)['total'],2)
        self.assertTrue(find.lookup(doc,near=prompt)['hits'][0]['relatedBy'])

    def test_lookup_is_not_classification(self):
        doc,ed=fixture()
        raw=find.build(ed,doc)
        self.assertNotIn(b'refraction',raw)
        entries=find.Terms(raw,doc)
        self.assertEqual(find.lookup(doc,'prism',entries,side='response')['total'],1)
        self.assertEqual(find.lookup(doc,'prism',entries,side='human')['total'],0)
        self.assertEqual(find.lookup(doc,'physics',entries)['total'],1)
        self.assertEqual(find.lookup(doc,topic='physics')['total'],3)
        with self.assertRaises(ValueError):
            find.Terms(raw,dict(doc,edition='b'*64))

    def test_private_atomic_pointer(self):
        doc,ed=fixture()
        with TemporaryDirectory() as t:
            root=Path(t).resolve()
            root.chmod(0o700)
            cfg=dict(target=root)
            data=inv.pack(doc)
            p=inv.versioned(cfg,doc['edition'])
            inv.store(p,data)
            inv.store(p,data)
            self.assertEqual(p.stat().st_mode&0o777,0o600)
            with self.assertRaises(ValueError):
                inv.store(p,b'something else')
            head=dict(edition=doc['edition'],sha256=inv.content_hash(data))
            inv.store(inv.pointer(cfg),inv.compact(head).encode())
            self.assertEqual(inv.current(cfg,check=False)[0],doc)
            with self.assertRaises(ValueError):
                choose(cfg,'../outside.private.json')
            p.write_bytes(b'bad')
            with self.assertRaisesRegex(ValueError,'integrity'):
                inv.current(cfg,check=False)

    def test_hermes_authorship_needs_root_context(self):
        prompts=[cs.Pair(cs.Message(str(i),'','fixture text','source'),
                         [cs.Message('r'+str(i),'','visible answer','source')]) for i in range(2)]
        pending=[('hermes','thread','rev','session',p) for p in prompts]
        def roles(config,by_native):
            for k in by_native:
                yield k,'fixture text','root',fresh.cr.hermes_placement('fixture text','cli',len(by_native))
        with patch.object(fresh.cr,'hermes_sides',roles):
            self.assertEqual(fresh.verified_people({},pending[:1]),{})
            self.assertEqual(fresh.verified_people({},pending),{'0':'root','1':'root'})

    def test_review_is_a_preview_then_a_guarded_append(self):
        from skill_cli import review
        index,_=fixture()
        r=next(x for x in index['rows'] if x['inputKind']=='text')
        with TemporaryDirectory() as t,patch.object(inv,'approved'):
            root=Path(t).resolve()
            root.chmod(0o700)
            cfg=dict(target=root,corrections=root/'test.private.jsonl')
            kwargs=dict(reason='subject',reviewer='test',revision=r['revision'],tags=['R2q.physics'])
            draft=review(cfg,index,r['id'],**kwargs)
            self.assertFalse(draft['recorded'])
            self.assertFalse(cfg['corrections'].exists())
            applied=review(cfg,index,r['id'],**kwargs,append=True)
            self.assertEqual(draft['review'],applied['review'])
            with self.assertRaisesRegex(ValueError,'head_changed'):
                review(cfg,index,r['id'],**kwargs,append=True)
            cancel=review(cfg,index,r['id'],reason='withdraw',reviewer='test',tags=[],
                          revision=r['revision'],append=True,head=applied['review']['id'])
            self.assertTrue(cancel['recorded'])
            self.assertEqual(len(cfg['corrections'].read_text().splitlines()),2)

class MapSelection(TestCase):
    def test_activity_subject_role_paths_and_counts(self):
        import skill_find
        doc,_=fixture()
        first,second=sorted([r for r in doc['rows'] if 'optics' in r['projects']],key=lambda r:r['position'])
        second['previous']=[first['occurrence'],'native-parent']
        for spec in ('research:q:all:physics:all:1','research:all:Mind:all:all:1',
                     'research:all:all:all:all:2','research:all:all:all:also-explain:1',
                     'research:q:all:all:then-review:1','research:q:all:all:same-review:1',
                     'research:q:all:all:same-generate:0','review:d:World:all:all:1','decide:d:general:all:all:1'):
            token='hpt1:'+spec+':'+doc['edition']
            res=skill_find.from_selection(doc,token,order='earliest',offset=0,limit=1)
            self.assertEqual(res['total'],int(spec[-1]))
            self.assertLessEqual(len(res['hits']),1)
        first['tags']=['R2q.other']
        res=skill_find.from_selection(doc,'hpt1:research:q:Mind:all:all:1:'+doc['edition'])
        self.assertNotIn(first['id'],[e['id'] for e in res['hits']])

    def test_no_unchecked_filter_changes(self):
        import skill_find
        doc,_=fixture()
        token='hpt1:research:q:all:physics:all:1:'+doc['edition']
        for s in [token[:-1]+'f',token.replace('physics','other'),token.replace(':all:',':Mind:'),
                  token.replace(':1:',':3:'),token.replace('research','../research'),
                  token.replace(':physics:all',':physics:then-build'),token+' ',token+';echo']:
            with self.assertRaises(ValueError):
                skill_find.from_selection(doc,s)
        with self.assertRaisesRegex(ValueError,'without_extra_filters'):
            skill_find.from_selection(doc,token,query='extra')

class OwnerReconciliation(TestCase):
    def test_baseline_movement_not_a_net_delta(self):
        import skill_scaffold as sc
        _,ed=fixture()
        items=list(ed.items.values())
        old={v.ref:(v.digest,v.paired) for v in items[:-1]}
        old[items[0].ref]=(items[0].digest,False)
        rows=sc.crosswalk(old,ed.items)['rows']
        self.assertEqual(rows['withoutReply']['textPaired'],1)
        self.assertEqual(rows['newToView']['textPaired'],1)
        self.assertEqual(rows['paired']['referencePaired'],1)
        self.assertEqual(sum(sum(d.values()) for d in rows.values()),len(items))
        damaged={**old,items[0].ref:('bad',True)}
        with self.assertRaisesRegex(ValueError,'changed'):
            sc.crosswalk(damaged,ed.items)
        with self.assertRaisesRegex(ValueError,'dropped'):
            sc.crosswalk(old,{})
