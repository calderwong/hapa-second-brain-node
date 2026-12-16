"""Offline owner UI for selecting exact turns. No transcript body is embedded."""
import json
from pathlib import Path
import shlex
import sys

import skill_inventory as inv
import skill_paths as paths
import skill_rubric as rules


def render(index,config):
    inv.validate(index)
    script=Path(__file__).resolve().with_name('second_brain.py')
    preamble=shlex.join([sys.executable,'-B',str(script),'skill-turns','--config',str(config)])
    projects=index['catalog']
    project_slot={k:i for i,k in enumerate(projects)}
    convo={}
    body=[]
    paths.downstream(index['rows'])
    slots={r['occurrence']:i for i,r in enumerate(index['rows'])}
    for r in index['rows']:
        # Compact, anonymous conversation ordinals are for navigation, never stable IDs.
        seq=convo.setdefault(r['conversation'],len(convo))
        run=r.get('runWindow') or {}
        child=0
        start=0
        for end,_,_,kind in run.get('groups',()):
            if kind=='child' and r['paired']:
                child+=end-start
            start=end
        body.append([r['id'],seq,r['position'],r['conversationLength'],r['tags'],
                     r['ownerReplyState'],r['replyCount'],r['words'],r['replyWords'],
                     sorted(r['reading']['sources']),r['timeBasis'],r['agentBasis'],
                     [a['support'] for a in r['attribution']],[project_slot[k] for k in r['projects']],
                     r['inputKind'],len((r.get('matches') or {}).get('cards') or ()),
                     r['replyPhases'].count('F'),r['replyPhases'].count('C'),r['aliases'],
                     run.get('turn'),child,run.get('archiveCount',r['replyCount'])-r['replyCount'],
                     [slots[r['previous'][0]],r['previous'][1]] if r.get('previous') else None,
                     r.get('primary'),r.get('contextual'),r.get('actorChecks')])
    topics={k:{'topic':v['topic'],'area':v['area'] if k!='other' else None}
            for k,v in rules.SUBJECTS.items()}
    topics['none']=dict(topic='Subject not specified',area=None)
    doc=dict(pathLimit=paths.WINDOW,edition=index['edition'],through=index['through'],legend=index['legend'],
             base=preamble,codes=rules.CODES,families=rules.TRACK,projects=projects,
             roles=rules.ROLES,topics=topics,rows=body)
    safe=json.dumps(doc,ensure_ascii=True,separators=(',',':')).replace('<',r'\u003c').replace('>',r'\u003e').replace('&',r'\u0026')
    tmpl=Path(__file__).with_suffix('.html').read_text()
    marker='<!-- SEALED-TURN-INDEX -->'
    if tmpl.count(marker)!=1:
        raise ValueError('template')
    html=tmpl.replace(marker,safe)
    if len(html.encode())>9*inv.MIB:
        raise ValueError('explorer_too_large')
    return html
