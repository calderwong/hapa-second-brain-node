"""Prepare a sealed owner edition and restore its evidence only when needed."""
from __future__ import annotations

from collections import Counter
from contextlib import closing
from dataclasses import dataclass
import json
import os
from pathlib import Path
import sys
import time

import contribution_metrics as cm
import contribution_sources as cs
import skill_sources as source
import skill_readings as reading
import skill_refresh as fresh
import skill_ids as ids


@dataclass
class Edition:
    stats: dict
    items: dict
    reading: object
    count: Counter
    scope: dict
    pins: dict
    projects: list
    reconciliation: dict | None = None


def crosswalk(baseline,items):
    """Compare the existing owner denominator by exact occurrence, never two totals alone.

    A late visible reply, a new input and a media-only reference affect the
    calculation differently. Do not infer a loss of history from their net delta.
    """
    if baseline.keys()-items.keys():
        raise ValueError('owner_input_dropped')
    names=('paired','withoutReply','newToView')
    outcomes=('textPaired','textWithoutReply','referencePaired','referenceWithoutReply')
    rows={n:dict.fromkeys(outcomes,0) for n in names}
    channels={}
    for ref,v in items.items():
        if ref in baseline:
            digest,paired=baseline[ref]
            if digest!=v.digest:
                raise ValueError('owner_input_changed')
            group='paired' if paired else 'withoutReply'
        else:
            group='newToView'
        key=('text' if v.input_kind=='text' else 'reference')+('Paired' if v.paired else 'WithoutReply')
        rows[group][key]+=1
        section=channels.setdefault(v.platform,{n:dict.fromkeys(outcomes,0) for n in names})
        section[group][key]+=1
    return dict(baseline=len(baseline),current=len(items),rows=rows,byHarness=channels)


def configuration(path):
    path = path.resolve(strict=True)
    cm.require_home(path)
    if path.stat().st_size>32768 or path.stat().st_mode&0o077:
        raise ValueError('expected_private_configuration')
    raw = json.loads(path.read_bytes())
    known = {'database','harness','home','decoder','library','inbox','registry','ledger',
             'receipts','scope','projects','target','corrections','supplements'}
    if raw.keys() - known or (known-{'inbox','corrections','supplements'}) - raw.keys():
        raise ValueError('skill_config_fields')
    if any(not isinstance(p,str) or not Path(p).is_absolute() for p in raw.values()):
        raise ValueError('absolute_owner_paths_required')
    cfg = {k:Path(v) for k,v in raw.items()}
    if cfg['target'].resolve(strict=True) != path.parent or cfg['scope'].parent != cfg['target']:
        raise ValueError('private_target_required')
    return cfg


def load(cfg, *, summaries=True, aligned=False):
    """One shot. All private text lives only in process and the original sources."""
    started = time.monotonic()
    registry = cfg['registry']
    # The explicit registered source roots must be trusted code from the owner.
    sys.path.insert(1,str(registry.resolve(strict=True).parents[1]))
    sys.path.insert(2,str(cfg['ledger'].resolve(strict=True)))
    scope = fresh.snapshot(cfg['home'],cfg['receipts'],cfg['scope'])
    projects = json.loads(cfg['projects'].read_bytes())
    cm.Names(projects)
    with closing(cs.ro(cfg['database'])) as db, reading.gateway(registry) as g:
        db.execute('BEGIN')
        stats, items = source.collect(db)
        baseline={k:(v.digest,v.paired) for k,v in items.items()}
        source.load_answers(db, items)
        links, counts = reading.bind(g,db,items)
        collector, dirs, runs = None, [], None
        if aligned:
            from skill_alignment import Collector, supplements
            from skill_runs import History
            runs=History(cfg["target"])
            collector = Collector(db)
            dirs = supplements(cfg)
        fresh.sessions(items, cfg['home'], cfg['receipts'], cfg['decoder'], scope,
                       counts, started+3600, collector=collector, history=runs)
        fresh.sources(items, cfg['library'], cfg.get('inbox'), counts, collector=collector,extra=dirs)
        if collector:
            collector.finish(db, items, counts)
            runs.apply(items,counts)
            # Link new inputs on the same terms as the baseline. Keep earlier
            # link diagnostics but never add two overlapping totals.
            links, latest = reading.bind(g,db,items)
            for k, n in latest.items():
                counts[k] = n
        ids.lookup(items)
        if any((not x.request and x.input_kind=='text') or (x.paired and not (x.response and (x.reply_refs or x.base_refs)))
               for x in items.values()):
            raise ValueError('unresolved_human_or_visible_reply_source')
        if summaries:
            notes = reading.read(g,links,counts)
        else:
            notes = None
        pins = dict(scope=source.key(scope), inputs=source.key(sorted((k, x.presentation) for k,x in items.items())),
                    policy=g.pin, registry=reading.file_pin(registry), projects=source.key(projects))
        if notes:
            pins.update(notes.pins)
        return Edition(stats, items, notes, counts, scope, pins, projects,crosswalk(baseline,items))
