"""Follow recorded human input order without crossing a sibling or another session.

The bounded window is a navigation aid. Temporal proximity is not causation.
"""
from collections import defaultdict
import skill_ids as ids
import skill_study as study
import skill_decisions as rules

WINDOW=5


def links(ed):
    out={}
    for ref,(prior,how) in study.source_order(ed).items():
        current=ed.items[ref]
        if prior.native_thread!=current.native_thread or not current.native_thread:
            continue
        if how!='native-parent':
            before,after=ids.instant(prior),ids.instant(current)
            if prior.platform=='codex' and (prior.input_id or '').isdigit() and (current.input_id or '').isdigit():
                if int(prior.input_id)>=int(current.input_id):
                    continue
                how='native-order'
            elif before and after and before<after:
                how='recorded-time'
            elif (current.platform in ('notebooklm','windsurf','grok','bionic') and
                  prior.source_order is not None and current.source_order is not None and
                  prior.source_order<current.source_order):
                how='source-order'
            else:
                continue
        out[ref]=(prior.ref,how)
    return out


def downstream(rows):
    """Build one reverse map at query time. Store only the predecessor privately."""
    by_ref={r['occurrence']:r for r in rows}
    if len(rows)!=len(by_ref):
        raise ValueError('duplicate_input_path')
    # Reject a corrupt cycle even if it is longer than the UI preview window.
    checked=set()
    for row in rows:
        item=row
        visiting=set()
        while item and item['occurrence'] not in checked:
            where=item['occurrence']
            if where in visiting:
                raise ValueError('invalid_input_path')
            visiting.add(where)
            link=item.get('previous')
            if link is None:
                break
            if not isinstance(link,(tuple,list)) or len(link)!=2 or not isinstance(link[0],str):
                raise ValueError('invalid_input_path')
            item=by_ref.get(link[0])
        checked.update(visiting)
    out=defaultdict(list)
    for row in rows:
        item=row
        seen={row['occurrence']}
        for step in range(1,WINDOW+1):
            prior=item.get('previous')
            if prior is None:
                break
            parent=by_ref.get(prior[0])
            if (parent is None or not row.get('nativeThread') or
                parent['conversation']!=row['conversation'] or
                parent['nativeThread']!=row['nativeThread'] or
                parent['occurrence'] in seen or
                prior[1] not in ('native-parent','native-order','source-order','recorded-time')):
                raise ValueError('invalid_input_path')
            seen.add(parent['occurrence'])
            out[parent['occurrence']].append((step,row))
            item=parent
    for neighbors in out.values():
        neighbors.sort(key=lambda t:(t[0],t[1]['position'],t[1]['id']))
    return out


def subsequent(neighbors,activity,*,topics=None):
    for step,r in neighbors:
        for t in rules.practice(r['tags']):
            family,_,_,topic=rules.parsed(t)
            if family==activity and (topics is None or topic in topics):
                yield step,r,t


def summarize(pairs,paths):
    # Count each starting input at most once for each destination, even
    # where several follow-up branches continue the same work.
    groups=defaultdict(set)
    support=defaultdict(set)
    threads=defaultdict(set)
    eligible=0
    for item,i in pairs:
        neighbors=paths.get(item['occurrence'],())
        if neighbors:
            eligible+=1
        topic=rules.parsed(item['tags'][i])[3]
        for _,row in neighbors:
            for t in rules.practice(row['tags']):
                family,_,_,subject=rules.parsed(t)
                groups[family].add(item['occurrence'])
                threads[family].add(item['conversation'])
                if topic==subject and topic not in ('none','other'):
                    support[family].add(item['occurrence'])
    return dict(withNext=eligible,steps=WINDOW,
                activities={k:dict(inputs=len(g),sameSubject=len(support[k]),
                                   conversations=len(threads[k])) for k,g in sorted(groups.items())})
