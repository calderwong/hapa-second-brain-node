"""The only path from a private owner edition to shareable skill counts.

Construct from a closed vocabulary and approved project keys. Keep exact
identifiers, model names, messages, explanations, filenames and notes local.
"""
from collections import Counter,defaultdict
from datetime import date
import re

import skill_decisions as dec
import skill_inventory as inv
import skill_ids as ids
import skill_paths as paths
import skill_rubric as vocab

SCHEMA='hapa.skill-activity/2'
ACTIVE=tuple(f for f in vocab.TRACK if f not in ('coordinate','unresolved'))
ROLES='qdr'
SUBJECTS={k:v for k,v in vocab.SUBJECTS.items() if k!='other'}
AREAS=sorted({x['area'] for x in SUBJECTS.values()})
CODES={k:v for k,v in vocab.CODES.items() if v[0] in ACTIVE}
COVER=('interpretedInputs','focalInputs','attachedNotes','chaptersSaved','chaptersLinked',
       'volumesSaved','volumesLinked','libraryInputs')
REPLY=('linked','partial','nonterminal','no-visible-text','open')
MEASURE=('placements','textInputs','nontext','inputWords','textReplyWords','visibleReplyWords',
         'textPairs','referencePairs','dated','withReadings','withFullReading','overlappingPasses',
         'intervals','replyParts','finalParts','commentaryParts',
         'conversations','textConversations','pairedConversations','hasCard')


def day(value):
    if not value:
        return None
    return date.fromisoformat(value[:10]).isoformat()


def metrics(records,*,sparse=False):
    dates=[day(r['at']) for r in records if r['at']]
    counts=dict(inputs=len(records),conversations=len({r['conversation'] for r in records}),
                paired=sum(bool(r['paired']) for r in records),
                undated=len(records)-len(dates),first=min(dates,default=None),last=max(dates,default=None))
    if not sparse:
        counts.update(complete=sum(r['ownerReplyState']=='linked' for r in records),
                      readings=sum(bool(r['reading']['sources']) for r in records),
                      cards=sum(bool(r['matches'] and r['matches']['cards']) for r in records))
    return counts


def checked_value(value):
    if type(value)!=int or not 0<=value<=10**11:
        raise ValueError('unknown_or_invalid_measurement')
    return value


def shape(rows,tag_index,*,codes=False):
    """A row can have only one tag per activity. Subjects may span activities."""
    data=metrics(rows)
    roles=Counter()
    slices=Counter()
    consensus=0
    for r,i in zip(rows,tag_index,strict=True):
        t=r['tags'][i]
        family,code,role,topic=dec.parsed(t)
        if family not in ACTIVE or role not in ROLES:
            raise ValueError('activity_role_scope')
        roles[role]+=1
        consensus+=int(r['attribution'][i]['agreement'] in ('exact','family'))
        slices[code]+=1
    data.update(roles={k:roles[k] for k in ROLES},bothReads=consensus)
    if codes:
        data['kinds']=dict(sorted(slices.items()))
    return data


def aggregate(pairs,*,codes=False):
    return shape([r for r,i in pairs],[i for r,i in pairs],codes=codes)


def activity(family,pairs,*,following=None):
    result=aggregate(pairs)
    topics=Counter()
    months=Counter()
    codes=defaultdict(list)
    areas=defaultdict(list)
    complements=Counter()
    for r,i in pairs:
        name,code,role,topic=dec.parsed(r['tags'][i])
        if name!=family:
            raise ValueError('mismatched_family')
        topics[topic]+=1
        areas[SUBJECTS.get(topic,{}).get('area','general')].append((r,i))
        if r['at']:
            months[day(r['at'])[:7]]+=1
        codes[code].append((r,i))
        complements.update(dec.parsed(t)[0] for j,t in enumerate(r['tags']) if i!=j)
    if following is not None:
        # Keep the index and handles private. This endpoint measures future
        # *inputs*, counted once per start and destination across branches.
        result['followedBy']={selector:paths.summarize(
            [(r,i) for r,i in pairs if selector=='all' or r['tags'][i][2]==selector],following)
            for selector in ('all',*ROLES)}
    return dict(result,
                kinds={k:aggregate(codes[k]) for k,v in CODES.items() if v[0]==family},
                areas={k:aggregate(areas[k]) for k in [*AREAS,'general']},
                months=dict(sorted(months.items())),also=dict(sorted(complements.items())),
                unspecified=topics['none']+topics['other'])


def project(pairs,others):
    hits=Counter()
    for r in pairs:
        for t in dec.practice(r['tags']):
            family,_,_,topic=dec.parsed(t)
            if topic in SUBJECTS:
                hits[topic+'.'+family]+=1
    reply=metrics(others,sparse=True)
    return dict(metrics(pairs,sparse=True),responseOnly=reply['inputs'],
                responseFirst=reply['first'],responseLast=reply['last'],responseUndated=reply['undated'],
                months=dict(Counter(day(r['at'])[:7] if r['at'] else 'undated' for r in pairs)),
                links=dict(sorted(hits.items())))


def dimensions(pairs,harnesses):
    """Disjoint counts within each split. Never group by private thread or actor."""
    channels={h:{k:0 for k in ROLES} for h in sorted(harnesses)}
    mentions={name:{k:0 for k in ROLES} for name in ('inputs','responses','other')}
    for r,i in pairs:
        role=r['tags'][i][2]
        channels[r['harness']][role]+=1
        mentions[inv.mention_group(r)][role]+=1
    return dict(channels=channels,mentions=mentions)


def time_buckets(rows):
    """Full human text scope, including rows with no visible reply."""
    by_month=defaultdict(list)
    by_source=defaultdict(list)
    by_mention=defaultdict(list)
    def volume(items):
        return dict(inputs=len(items),conversations=len({x['conversation'] for x in items}),
                    paired=sum(bool(x['paired']) for x in items),
                    inputWords=sum(x['words'] for x in items),replyWords=sum(x['replyWords'] for x in items))
    for row in rows:
        month=day(row['at'])[:7] if row['at'] else 'undated'
        h=row['harness']
        if h not in ids.HARNESSES:
            raise ValueError('unsupported_channel')
        by_month[month,h].append(row)
        by_source[h].append(row)
        k=inv.mention_group(row)
        by_mention[k].append(row)
    return dict(
        calendar=[dict(month=m,harness=h,**volume(by_month[m,h])) for m,h in sorted(by_month)],
        channels={h:volume(r) for h,r in sorted(by_source.items())},
        mentions={k:volume(by_mention[k]) for k in ('inputs','responses','other')})


def export(index):
    inv.validate(index)
    report=index['report']
    rows=index['rows']
    text=[r for r in rows if r['inputKind']=='text']
    practice,context=[],[]
    families=defaultdict(list)
    skills=defaultdict(list)
    subjects=defaultdict(list)
    areas=defaultdict(list)
    projects=defaultdict(list)
    mentioned=defaultdict(list)
    counts=Counter()
    total=Counter()
    states=Counter()
    years=defaultdict(list)
    if (len(set(index['catalog']))!=len(index['catalog']) or
            any(not re.fullmatch('[a-z0-9-]{1,96}',k) for k in index['catalog'])):
        raise ValueError('unsupported_project_key')
    if not text:
        raise ValueError('empty_source_edition')
    for row in text:
        tags=dec.practice(row['tags'])
        phase=row['ownerReplyState']
        # The private result keeps the distinction. Later runs are not
        # matched text for this input and have no public turn-level label.
        if phase=='later-run-only':
            phase='no-visible-text'
        if phase not in REPLY:
            raise ValueError('unknown_response_status')
        states[phase]+=1
        counts[len(tags)]+=1
        years[day(row['at'])[:4] if row['at'] else 'undated'].append(row)
        seen_topics=set()
        seen_areas=set()
        if tags:
            practice.append(row)
        else:
            context.append(row)
            total[dec.parsed(row['tags'][0])[1]]+=1
        for i,t in enumerate(tags):
            family,code,role,topic=dec.parsed(t)
            families[family].append((row,i))
            if topic not in SUBJECTS:
                continue
            seen_topics.add(topic)
            seen_areas.add(SUBJECTS[topic]['area'])
            skills[topic+'.'+family].append((row,i))
        for topic in seen_topics:
            subjects[topic].append(row)
        for area in seen_areas:
            areas[area].append(row)
        for key in set(row['projects']):
            projects[key].append(row)
        for key in set(row['replyProjects'])-set(row['projects']):
            mentioned[key].append(row)
    if (projects.keys()|mentioned.keys())-set(index['catalog']):
        raise ValueError('uncatalogued_project')
    source={k:checked_value(report['measured'][k]) for k in MEASURE}
    units={k:checked_value(report['reading'][k]) for k in COVER if k in report['reading']}
    lanes={k:checked_value(report['lanes'][k]) for k in inv.KINDS}
    if (source['textInputs']!=len(text) or len(rows)!=source['placements'] or
        source['textPairs']!=sum(bool(r['paired']) for r in text) or
        sum(n*counts[n] for n in range(4))!=sum(map(len,families.values()))):
        raise ValueError('aggregate_mismatch')
    following=None
    if 'roles' in report.get('methods',{}):
        if report['measured']['roleRead']!=len(text):
            raise ValueError('role_evidence_gap')
        source.update({k:checked_value(report['measured'][k]) for k in ('linkedPrevious','roleRead')})
        source['textIntervals']=sum(r['timeBasis']=='interval' for r in text)
        source['textReplyParts']=sum(r['replyCount'] for r in text)
        following=paths.downstream(rows)
    data=dict(schema=SCHEMA,edition=index['edition'],through=day(index['through']),
              snapshot=day(index['scopeAt']),measurements=source,linked=units,lanes=lanes,
              allText=metrics(text),active=metrics(practice),context=metrics(context),**time_buckets(text),
              contextTypes={k:total[k] for k in vocab.CODES if k not in CODES},
              tagsPerInput=[counts[k] for k in range(4)],responses={k:states[k] for k in REPLY},
              years={k:metrics(v) for k,v in years.items()},
              actions={k:activity(k,families[k],following=following) for k in ACTIVE},
              labels={k:vocab.TRACK[k] for k in ACTIVE},
              codes={k:list(v) for k,v in vocab.CODES.items()},
              roles=dict(vocab.ROLES),
              subjects={k:{**v,**metrics(subjects[k],sparse=True)} for k,v in SUBJECTS.items()},
              areas={a:metrics(areas[a]) for a in AREAS},
              skills={k:aggregate(v,codes=True) for k,v in sorted(skills.items())},
              projects={k:project(projects[k],mentioned[k]) for k in sorted(index['catalog'])})
    for key,row in data['actions'].items():
        row['bySource']=dimensions(families[key],data['channels'])
    # No raw values from free-form inputs, profile metadata, notes or model rationales.
    if len(inv.compact(data).encode())>1536*1024:
        raise ValueError('aggregate_too_large')
    return data
