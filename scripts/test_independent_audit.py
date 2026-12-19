"""Synthetic only. No application, live data or connected service."""
import io
import json
import sqlite3
import unittest
from independent_audit import (Audit, Counter, Msg, Chat, add_pages, body, delta,
                               graph, rollout, sid)


class AuditTests(unittest.TestCase):
    def test_exact(self):
        self.assertEqual(len({body(x) for x in ("A", "a", "A ", "A\n", "A\r\n")}), 5)
        c = Counter()
        delta(c,"t",{"a","b"},["a","a","c"])
        self.assertEqual([c["t_"+k] for k in ("missing","extra","duplicates","equal_once")],
                         [1,1,1,0])

    def test_branches(self):
        nodes = {}
        for key,parent,role in [("q",None,"user"),("a","q","assistant"),
                                ("b","q","assistant"),("c","q","tool"),("d","c","user")]:
            nodes[key] = dict(id=key,parent=parent,message=dict(id=key,author=dict(role=role),
                content=dict(content_type="text",parts=[key])))
        nodes["d"]["message"]["status"] = "canceled"
        chat = graph(dict(mapping=nodes,current_node="b"),"rev",Counter())
        self.assertEqual(chat.expected,{"q":{("b",)}})
        self.assertEqual(chat.messages["d"].parent,"c")

    def test_codex(self):
        rows = []
        def add(kind,**payload):
            rows.append(json.dumps(dict(type=kind,payload=payload)).encode()+b"\n")
        add("session_meta",id="tid")
        for n,end in [("1","turn_aborted"),("2","task_complete"),("3","task_complete")]:
            add("event_msg",type="task_started",turn_id=n)
            if n!="3":
                add("response_item",type="message",role="user",content=[dict(text="X")])
                add("event_msg",type="item_completed",turn_id=n,thread_id="tid",
                    item=dict(type="UserMessage",id="q"+n,content=[dict(text="X")]))
            add("response_item",type="function_call",id="tool"+n)
            add("response_item",type="message",role="assistant",content=[dict(text="answer")])
            add("event_msg",type=end,turn_id=n)
        c = Counter()
        _,chat = rollout(io.BytesIO(b"".join(rows)+b"bad\n"),None,c)
        self.assertTrue(chat.incomplete)
        self.assertEqual(list(chat.expected),[chat.aliases["q2"]])
        self.assertEqual(c["unanchored_assistant"],1)
        self.assertEqual(c["mirrored_user"],2)

    def test_clipped_page_gap(self):
        chat,c = Chat(),Counter()
        r = dict(page=dict(hasMore=True,nextCursor="missing"),turns=[dict(id="t",status="completed",
            items=[dict(type="userMessage",id="q",content=[dict(text="ask")]),
                   dict(type="agentMessage",id="a",text="an",truncated=True)])])
        add_pages(chat,[(1,1,"rev",None,r)],c)
        self.assertTrue(chat.incomplete)
        self.assertEqual(c["page_gap_or_cycle"],1)
        self.assertTrue(chat.messages["a"].partial)

    def test_db_corruption(self):
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        db.row_factory = sqlite3.Row
        db.executescript("""
        create table ai_chat_sources(source_id,file_sha256);
        create table ai_chat_threads(thread_id,external_thread_id,metadata_json,platform,source_id);
        create table ai_chat_messages(thread_id,platform,message_id,external_message_id,parent_message_id,
            role,content_text,content_sha256,created_at_source,updated_at_source,message_index,
            metadata_json,source_link);
        create table ai_chat_turns(thread_id,platform,turn_id,turn_index,user_message_id,assistant_message_id,
            response_message_ids_json,previous_turn_id,next_turn_id,user_text,assistant_text);
        insert into ai_chat_sources values(1,'stale');
        insert into ai_chat_threads values('t','chat','{}','chatgpt',1);
        insert into ai_chat_messages values('t','chatgpt','q','q','wrong','user','Ask','wrong',null,null,
            0,'{"node_id":"q"}',null);
        insert into ai_chat_turns values('t','chatgpt','turn',0,'q',null,'[]',null,null,'Ask','');
        pragma query_only=on;
        """)
        chat = Chat()
        chat.add("q",Msg("user",body("Ask "),None,node="q",index=0))
        chat.add("a",Msg("assistant",body("answer"),None))
        chat.expected["q"] = {("a",)}
        audit = Audit(db,"chatgpt")
        audit.check("chat",chat)
        for k in ("graph_parent_diff","user_different","user_revision_diff","user_stored_hash_diff",
                  "raw_missing","turn_matched","wrong_reply_path","reply_path_missing"):
            self.assertEqual(audit.c[k],1,k)


if __name__ == "__main__":
    unittest.main()
