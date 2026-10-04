"""Owner fixtures only: no live DB, services, processes, or inference."""
import copy
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest import mock

import agent_memory as m


class MemoryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.db = self.root / "owner.db"
        with sqlite3.connect(self.db) as con:
            con.execute("CREATE TABLE agent_notes(note_id TEXT PRIMARY KEY,target_type TEXT NOT NULL,target_id TEXT NOT NULL,agent_name TEXT NOT NULL,note_type TEXT NOT NULL,body_md TEXT NOT NULL,confidence REAL NOT NULL,provenance_json TEXT,created_at TEXT NOT NULL)")
        self.ns = "agent:writer-story-architect"
        self.other = "agent:writer-voice-keeper"
        self.author = "instance:codex:fixture-seeder"
        self.grant_path = self.root / "access.json"
        self.grant = {"contract": "hapa.context-access/v1", "epoch": "fixture-1", "namespaces": sorted([self.ns, self.other]), "excluded_note_ids": [],
                      "memory_write": {"namespaces": sorted([self.ns, self.other]), "provision_author_instances": [self.author]}}
        self.save_grant()
        profile = {"namespace": self.ns, "label": "Story Architect", "mandate": "Keep causality and dramatic structure legible.", "boundaries": ["Offer proposals; preserve author choice."],
                   "sources": [{"ref": "fixture:card-catalog", "sha256": "a" * 64, "scope": "test only"}], "card_ids": ["card:one"]}
        self.manifest = {"contract": "hapa.agent-memory-provision/v1", "author_instance_id": self.author, "profiles": [profile]}

    def tearDown(self):
        self.tmp.cleanup()

    def save_grant(self):
        self.grant_path.write_text(json.dumps(self.grant))
        self.grant_path.chmod(0o600)
        self.binding = m.access(self.grant_path)

    def count(self):
        with sqlite3.connect(self.db) as con:
            return con.execute("SELECT count(*) FROM agent_notes").fetchone()[0]

    def provision(self):
        return m.provision(self.db, self.binding, self.manifest, True)

    def note(self, **changes):
        return {"title": "A bounded finding", "body": "The event causal order is clear in this snapshot.", "kind": "observation", "epistemic": "observed",
                "instance_id": "instance:writer-story-architect:run-001", "sources": [{"ref": "fixture:project:r1"}],
                "context_scope": {"kind": "story", "project_id": "project-one", "snapshot_id": "r1", "scene_id": "sc-1", "perspective": "author"}, **changes}

    def test_dryrun_no_mutation(self):
        before = self.db.read_bytes()
        r = m.provision(self.db, self.binding, self.manifest)
        self.assertEqual(r["state"], "validated_dry_run")
        self.assertEqual(self.db.read_bytes(), before)
        self.assertEqual(self.count(), 0)

    def test_provision_idempotent_exact_readback(self):
        r = self.provision()
        again = self.provision()
        self.assertEqual(self.count(), 2)
        self.assertEqual(r["profiles"][0]["notes"][0]["note_id"], again["profiles"][0]["notes"][0]["note_id"])
        self.assertTrue(all(n["state"] == "already_saved" for n in again["profiles"][0]["notes"]))
        self.assertEqual(m.status(self.db, self.binding, self.ns)["state"], "provisioned")

    def test_namespace_filter_before_counts_and_content(self):
        p = copy.deepcopy(self.manifest["profiles"][0]); p.update(namespace=self.other,label="Voice Keeper",mandate="Private unique voice finding.")
        self.manifest["profiles"].append(p); self.provision()
        records, obs = m.packs.load_notes(self.db, self.binding, self.ns)
        pack = m.packs.compile_pack(records, self.binding, self.ns, purpose="review", max_bytes=20000, observation=obs)
        self.assertNotIn("Private unique voice", json.dumps(pack))
        self.assertEqual(m.status(self.db,self.binding,self.ns)["note_count"],2)

    def test_exclusion_before_counts(self):
        r=self.provision(); denied=r["profiles"][0]["notes"][0]["note_id"]
        self.grant["excluded_note_ids"]=[denied];self.save_grant()
        result=m.status(self.db,self.binding,self.ns)
        self.assertEqual(result["note_count"],1)
        self.assertNotIn(denied,json.dumps(result))
        with self.assertRaises(m.MemoryError):m.append(self.db,self.binding,self.ns,self.note(),True)

    def test_context_is_living_rings_compatible(self):
        self.provision();m.append(self.db,self.binding,self.ns,self.note(),True)
        records,obs=m.packs.load_notes(self.db,self.binding,self.ns)
        self.assertEqual(obs["invalid_visible_records"],0)
        self.assertEqual(len(records),3)
        self.assertIn("project_id=project-one",records[-1]["body"])

    def test_append_dryrun_and_idempotence(self):
        self.provision();before=self.db.read_bytes()
        m.append(self.db,self.binding,self.ns,self.note())
        self.assertEqual(self.db.read_bytes(),before)
        r=m.append(self.db,self.binding,self.ns,self.note(),True)
        again=m.append(self.db,self.binding,self.ns,self.note(),True)
        self.assertEqual(r["note_id"],again["note_id"]);self.assertEqual(self.count(),3)

    def test_profile_change_requires_append_correction(self):
        self.provision();self.manifest["profiles"][0]["mandate"]="Changed mandate"
        with self.assertRaises(m.MemoryError):self.provision()
        self.assertEqual(self.count(),2)

    def test_atomic_provision_failure(self):
        p=copy.deepcopy(self.manifest["profiles"][0]);p["namespace"]="agent:not-granted"
        self.manifest["profiles"].append(p)
        with self.assertRaises(m.packs.PackError):self.provision()
        self.assertEqual(self.count(),0)

    def test_root_provision_attribution_explicit(self):
        self.manifest["author_instance_id"]="instance:codex:ungranted"
        with self.assertRaises(m.MemoryError):self.provision()

    def test_author_namespace_mismatch_refused(self):
        self.provision()
        with self.assertRaises(m.MemoryError):m.append(self.db,self.binding,self.ns,self.note(instance_id="instance:writer-voice-keeper:run-001"),True)

    def test_story_context_required(self):
        self.provision()
        with self.assertRaises(m.MemoryError):m.append(self.db,self.binding,self.ns,self.note(context_scope={"kind":"story"}),True)

    def test_correction_preserves_original(self):
        self.provision();first=m.append(self.db,self.binding,self.ns,self.note(),True)
        correction=self.note(kind="correction",body="Later evidence changes the interpretation.",supersedes=[first["note_id"]])
        m.append(self.db,self.binding,self.ns,correction,True)
        self.assertEqual(self.count(),4)
        records,obs=m.packs.load_notes(self.db,self.binding,self.ns)
        pack=m.packs.compile_pack(records,self.binding,self.ns,purpose="review",max_bytes=20000,observation=obs)
        self.assertIn(first["note_id"],json.dumps(pack));self.assertIn("Later evidence",json.dumps(pack))

    def test_cross_namespace_correction_refused(self):
        self.provision()
        with self.assertRaises(m.MemoryError):m.append(self.db,self.binding,self.ns,self.note(kind="correction",supersedes=["note:foreign"]),True)

    def test_event_key_conflict_refused(self):
        self.provision();m.append(self.db,self.binding,self.ns,self.note(event_key="one"),True)
        with self.assertRaises(m.MemoryError):m.append(self.db,self.binding,self.ns,self.note(event_key="one",body="Different"),True)

    def test_readonly_grant_cannot_write(self):
        self.grant.pop("memory_write");self.save_grant()
        with self.assertRaises(m.MemoryError):self.provision()

    def test_grant_privacy_and_symlink(self):
        self.grant_path.chmod(0o644)
        with self.assertRaises(m.MemoryError):m.access(self.grant_path)
        self.grant_path.chmod(0o600); link=self.root/'link.json';link.symlink_to(self.grant_path)
        with self.assertRaises(OSError):m.access(link)

    def test_fifo_refused_before_blocking_read(self):
        fifo=self.root/'input.fifo';os.mkfifo(fifo)
        with self.assertRaises(m.MemoryError):m.bounded_json(fifo)
        with self.assertRaises(m.MemoryError):m.access(fifo)

    def test_access_uses_one_policy_snapshot(self):
        self.grant['excluded_note_ids']=['note:withheld'];self.grant['epoch']='new-revision'
        with mock.patch.object(m,'bounded_json',return_value=copy.deepcopy(self.grant)) as read:
            binding=m.access(self.grant_path)
        self.assertEqual(read.call_count,1)
        self.assertEqual(binding['excluded_note_ids'],['note:withheld'])
        self.assertEqual(binding['epoch'],'new-revision')
        with self.assertRaises(m.MemoryError):m.require(binding,self.ns,write=True)

    def test_missing_db_not_created(self):
        missing=self.root/'missing.db'
        with self.assertRaises(m.MemoryError):m.provision(missing,self.binding,self.manifest,True)
        self.assertFalse(missing.exists())

    def test_append_capacity_preserves_readable_namespace_and_idempotence(self):
        self.provision()
        with mock.patch.object(m,'MAX_ROWS',2):
            with self.assertRaises(m.MemoryError):m.append(self.db,self.binding,self.ns,self.note(),True)
            self.assertEqual(m.status(self.db,self.binding,self.ns)['note_count'],2)
            self.assertTrue(all(n['state']=='already_saved' for n in self.provision()['profiles'][0]['notes']))
        self.assertEqual(self.count(),2)

    def test_byte_capacity_dryrun_and_apply_refuse_without_changes(self):
        self.provision()
        with sqlite3.connect(self.db) as con:size=sum(len(str(v).encode()) for row in con.execute('SELECT note_id,body_md,provenance_json,created_at,agent_name,note_type FROM agent_notes') for v in row)
        before=self.db.read_bytes()
        with mock.patch.object(m,'MAX_SOURCE_BYTES',size):
            for apply in (False,True):
                with self.assertRaises(m.MemoryError):m.append(self.db,self.binding,self.ns,self.note(),apply)
        self.assertEqual(self.db.read_bytes(),before)

    def test_capacity_definition_matches_context_reader_at_exact_edge(self):
        self.provision()
        with sqlite3.connect(self.db) as con:size=sum(len(str(v).encode()) for row in con.execute('SELECT note_id,body_md,provenance_json,created_at,agent_name,note_type FROM agent_notes') for v in row)
        with mock.patch.object(m,'MAX_SOURCE_BYTES',size),mock.patch.object(m.packs,'MAX_SOURCE_BYTES',size):
            self.assertEqual(m.status(self.db,self.binding,self.ns)['note_count'],2)
            records,obs=m.packs.load_notes(self.db,self.binding,self.ns)
            self.assertEqual(len(records),2);self.assertEqual(obs['invalid_visible_records'],0)
            with self.assertRaises(m.MemoryError):m.append(self.db,self.binding,self.ns,self.note(),True)

    def test_provision_capacity_rolls_back_whole_transaction(self):
        with mock.patch.object(m,'MAX_ROWS',1):
            with self.assertRaises(m.MemoryError):self.provision()
        self.assertEqual(self.count(),0)

    def test_managed_namespace_metadata_drift_refused(self):
        self.provision()
        with sqlite3.connect(self.db) as con:con.execute('UPDATE agent_notes SET target_id=?',(self.other,))
        with self.assertRaises(m.MemoryError):m.status(self.db,self.binding,self.other)
        records,obs=m.packs.load_notes(self.db,self.binding,self.other)
        self.assertEqual(records,[]);self.assertEqual(obs['invalid_visible_records'],2)
        with self.assertRaises(m.MemoryError):m.main(['context','--db',str(self.db),'--access-file',str(self.grant_path),'--namespace',self.other,'--scope','author'])

    def test_managed_row_author_kind_and_id_drift_refused(self):
        self.provision()
        for field,value in [('agent_name','instance:other:wrong'),('note_type','wrong'),('note_id','note:wrong')]:
            with sqlite3.connect(self.db) as con:
                row=con.execute('SELECT note_id,'+field+' FROM agent_notes LIMIT 1').fetchone()
                con.execute('UPDATE agent_notes SET '+field+'=? WHERE note_id=?',(value,row[0]))
            with self.assertRaises(m.MemoryError):m.status(self.db,self.binding,self.ns)
            records,obs=m.packs.load_notes(self.db,self.binding,self.ns)
            self.assertEqual(obs['invalid_visible_records'],1)
            with sqlite3.connect(self.db) as con:con.execute('UPDATE agent_notes SET '+field+'=? WHERE '+field+'=?',(row[1],value))

    def test_tampered_record_refused(self):
        self.provision()
        with sqlite3.connect(self.db) as c:c.execute("UPDATE agent_notes SET body_md='tampered'")
        with self.assertRaises(m.MemoryError):m.status(self.db,self.binding,self.ns)

    def test_cli_capabilities_no_database(self):
        self.assertTrue(m.main(['capabilities'])["ok"])

    def test_context_requires_author_scope(self):
        with self.assertRaises(m.MemoryError):m.main(['context','--access-file',str(self.grant_path),'--namespace',self.ns,'--scope','grey'])


if __name__ == '__main__':unittest.main()
