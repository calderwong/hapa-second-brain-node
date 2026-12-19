"""Offline source census. Run with -B. Never print source-controlled strings."""
import argparse
import collections
import contextlib
import datetime
import hashlib
import json
import os
import re
import sqlite3
import subprocess
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

Counter = collections.Counter
groups = lambda: collections.defaultdict(list)
UTC = datetime.timezone.utc
HOME = Path.home()
LIMIT = 256 << 20


def now():
    return datetime.datetime.now(UTC).isoformat(timespec="seconds")


def sha(b):
    return hashlib.sha256(b).hexdigest()


def body(s):
    return sha(s.encode("utf8")) if isinstance(s, str) else None


def sid(prefix, *parts):
    # Local foreign key convention only. Never use as the source identity.
    b = "::".join(str(x or "") for x in parts).encode()
    return prefix + ":" + hashlib.sha1(b).hexdigest()[:16]


def stamp(t):
    if isinstance(t, (float, int)):
        return datetime.datetime.fromtimestamp(t / 1000 if t > 1e11 else t, UTC).isoformat()
    return t.replace("Z", "+00:00") if isinstance(t, str) else None


def ident(s):
    if not isinstance(s, str) or not s or not s.strip():
        raise ValueError()
    return s


def unique(pairs):
    d = dict(pairs)
    if len(d) != len(pairs):
        raise ValueError()
    return d


def decode(raw):
    return json.loads(raw, object_pairs_hook=unique)


def ro(path):
    c = sqlite3.connect(path.resolve(strict=True).as_uri() + "?mode=ro", uri=True, timeout=3)
    c.row_factory = sqlite3.Row
    c.execute("pragma query_only=on")
    c.execute("pragma temp_store=memory")
    c.execute("pragma cache_size=-16384")
    return c


def parts(values):
    if isinstance(values, str):
        return values
    if not isinstance(values, list):
        return None
    texts = [i if isinstance(i, str) else i.get("text") if isinstance(i, dict) else None
             for i in values]
    return "\n".join(t for t in texts if isinstance(t, str)) if texts else None


@dataclass
class Msg:
    role: str
    digest: object
    time: object
    parent: object = None
    node: object = None
    task: object = None
    phase: object = None
    status: object = None
    update: object = None
    index: object = None
    partial: bool = False
    key: object = None


@dataclass
class Chat:
    messages: dict = field(default_factory=dict)
    aliases: dict = field(default_factory=dict)
    expected: dict = field(default_factory=dict)  # user -> permissible ordered reply paths
    excluded: dict = field(default_factory=dict)
    revisions: set = field(default_factory=set)
    incomplete: bool = False
    branch: object = None
    updated: object = None
    created: object = None
    origin: object = None
    projected: set = field(default_factory=set)
    editions: dict = field(default_factory=dict)
    clocks: dict = field(default_factory=dict)
    historical: set = field(default_factory=set)

    def add(self, key, msg):
        if key in self.messages:
            self.incomplete = True
            raise ValueError()
        self.messages[key] = msg
        self.aliases[key] = key


def delta(counts, label, expected, actual):
    keys = set(expected)
    c = Counter(actual)
    missing, extra = keys - c.keys(), c.keys() - keys
    duplicates = sum(c.values()) - len(c)
    for k, v in dict(expected=len(keys), stored=len(c), matched=len(keys & c.keys()),
                     missing=len(missing), extra=len(extra), duplicates=duplicates,
                     chats_missing=bool(missing), chats_extra=bool(extra),
                     chats_duplicate=bool(duplicates), equal_sets=not missing and not extra,
                     equal_once=not (missing or extra or duplicates)).items():
        counts[label + "_" + k] += int(v)


class Audit:
    def __init__(self, db, platform):
        self.db, self.p = db, platform
        self.c = Counter()
        self.threads = groups()
        self.seen = set()
        self.file_revs = {}
        for r in db.execute("""select t.*,s.file_sha256 from ai_chat_threads t
            left join ai_chat_sources s using(source_id) where t.platform=?""", (platform,)):
            ext = r["external_thread_id"]
            if not ext:
                self.c["stored_no_chat_id"] += 1
                continue
            native = ext.removeprefix("contribution:")
            self.threads[native].append(r)

    def check(self, tid, src):
        c, p = self.c, self.p
        self.seen.add(tid)
        if p=="codex":
            self.file_revs[tid] = src.revisions.copy()
        if not self.threads.get(tid):
            c["absent_chat_with_expected"] += bool(src.expected)
        elif not src.expected:
            c["stored_chat_without_expected"] += 1
        found, users, turns, pairs, archive_turns = [], [], [], [], []
        c["partial_chats"] += src.incomplete
        c["chats_with_expected"] += bool(src.expected)
        c["expected_in_unstored_chats"] += len(src.expected) if not self.threads.get(tid) else 0
        for reason in src.excluded.values():
            c["excluded_" + reason] += 1
        for t in self.threads.get(tid, []):
            thread = t["thread_id"]
            sup = t["external_thread_id"] != tid
            meta = decode(t["metadata_json"] or "{}")
            c["bad_thread_key"] += thread != sid("ai_thread", p, t["external_thread_id"])
            if sup:
                c["bad_supplement_chat"] += meta.get("sourceThread") != tid
            else:
                clocks = src.clocks.get(t["file_sha256"],(src.created,src.updated))
                for name, value in zip(("created","updated"),clocks):
                    if value is not None:
                        c["thread_"+name+"_diff"] += value != t[name+"_at_source"]
                if p == "codex":
                    c["thread_branch_diff"] += meta.get("git_branch") != src.branch
                    c["thread_origin_diff"] += meta.get("thread_source") != src.origin
            ids = {}
            historical_ids = {}
            q = """select message_id,external_message_id,parent_message_id,role,content_text,
                content_sha256,created_at_source,updated_at_source,message_index,metadata_json,source_link
                from ai_chat_messages where thread_id=? and platform=? order by message_index"""
            for m in self.db.execute(q, (thread,p)):
                ext = m["external_message_id"]
                md = decode(m["metadata_json"] or "{}")
                rev = md.get("revision") if sup else t["file_sha256"]
                edition = src.editions.get(rev, {})
                original = edition.get(ext)
                key = src.aliases.get(ext)
                if p=="chatgpt":
                    c["edition_unavailable" if rev not in src.editions else
                      "edition_id_missing" if not original else "edition_id_present"] += 1
                    if original and key is None:
                        c["historical_only_rows"] += 1
                    if original:
                        c["edition_role_diff"] += original.role!=m["role"]
                        if original.role in ("user","assistant"):
                            label = original.role + "_edition_"
                            if original.partial or original.digest is None:
                                label += "unverifiable"
                            else:
                                label += "exact" if body(m["content_text"])==original.digest else "different"
                            c[label] += 1
                        if not sup:
                            c["edition_parent_diff"] += original.parent!=m["parent_message_id"]
                            c["edition_node_diff"] += original.node!=md.get("node_id")
                            c["edition_order_diff"] += original.index!=m["message_index"]
                        if original.time is not None:
                            c["edition_created_diff"] += original.time!=m["created_at_source"]
                        if original.update is not None:
                            c["edition_updated_diff"] += original.update!=m["updated_at_source"]
                ids[m["message_id"]] = (key, m["role"])
                if original and m["role"]==original.role=="user":
                    historical_ids[m["message_id"]] = ext
                if m["role"] == "user":
                    users.append(key if key else ("unknown",ext))
                if m["role"] in ("user","assistant"):
                    found.append(key if key else ("unknown",ext))
                if key is None:
                    c["unresolved_stored_messages"] += 1
                    continue
                raw = src.messages[key]
                # Compare exact representation at this locator, even for mirrored events.
                s = src.messages.get(ext, raw)
                c["role_diff"] += m["role"] != s.role
                c["matched_rows"] += 1
                if s.role not in ("user","assistant"):
                    c["other_role_matched"] += 1
                    continue
                if ext in src.projected:
                    c["projected_user_locator"] += 1
                if p=="codex" and s.role=="user":
                    kind = "derived_item" if ext in src.projected else "supplement" if sup else "direct"
                    c[kind+"_user_rows"] += 1
                    c[kind+"_user_body_exact"] += s.digest==body(m["content_text"])
                if p=="codex" and rev in src.revisions:
                    c["revision_and_text_exact"] += s.digest==body(m["content_text"])
                tag = s.role + "_"
                rev = md.get("revision") if sup else t["file_sha256"]
                c[tag+"revision_absent" if not rev else tag+"revision_match" if rev in src.revisions
                  else tag+"revision_diff"] += 1
                c[tag+"created_diff"] += s.time != m["created_at_source"]
                c[tag+"updated_diff"] += s.update != m["updated_at_source"]
                bad = False
                if sup:
                    bad = md.get("originalThread") != tid or md.get("native") != ext
                    c["derived_parent_rows"] += 1
                    c["supplement_phase_diff"] += (md.get("phase") or "") != (s.phase or "")
                elif p == "chatgpt":
                    bad = (m["message_id"] != sid("ai_msg", p, ext) or md.get("node_id") != s.node)
                    c["graph_parent_diff"] += m["parent_message_id"] != s.parent
                    c["graph_status_diff"] += md.get("message_status") != s.status
                    c["graph_order_diff"] += m["message_index"] != s.index
                else:
                    bad = (md.get("rollout_line") != s.node or m["message_id"] != s.key)
                    c["task_id_diff"] += md.get("codex_turn_id") != s.task
                    c["codex_phase_diff"] += md.get("phase") != s.phase
                    c["linear_parent_diff"] += m["parent_message_id"] != s.parent
                    c["linear_order_diff"] += m["message_index"] != s.index
                c["message_identity_diff"] += bad
                actual = body(m["content_text"])
                if m["content_sha256"] is None:
                    c[tag+"stored_hash_absent"] += 1
                else:
                    c[tag+"stored_hash_diff"] += m["content_sha256"] != actual
                case = ("unavailable" if not s.digest else "partial" if s.partial else
                        "exact" if s.digest == actual else "different")
                c[tag + case] += 1
            rows = list(self.db.execute("""select turn_id,turn_index,user_message_id,assistant_message_id,
                response_message_ids_json,previous_turn_id,next_turn_id,user_text,assistant_text
                from ai_chat_turns where thread_id=? and platform=? order by turn_index""",(thread,p)))
            for i, r in enumerate(rows):
                u, role = ids.get(r["user_message_id"],(None,None))
                a = r["assistant_message_id"]
                archive_turns.append(historical_ids.get(r["user_message_id"],u or ("invalid",r["user_message_id"])))
                c["turn_id_diff"] += r["turn_id"] != sid("ai_turn",p,thread,r["user_message_id"],a,r["turn_index"])
                c["turn_chain_diff"] += (i != r["turn_index"] or
                    r["previous_turn_id"] != (rows[i-1]["turn_id"] if i else None) or
                    r["next_turn_id"] != (rows[i+1]["turn_id"] if i+1<len(rows) else None))
                if role != "user" or u is None or src.messages[u].role != "user":
                    if u is None:
                        c["unresolved_turn_locator"] += 1
                    else:
                        c["nonuser_turn_locator"] += 1
                    c["invalid_turn_anchor"] += 1
                    turns.append(("invalid",r["user_message_id"]))
                    continue
                turns.append(u)
                if u not in src.expected:
                    c["extra_turn_"+src.excluded.get(u,"other")] += 1
                    continue
                c["turn_prompt_diff"] += body(r["user_text"]) != src.messages[u].digest
                refs = decode(r["response_message_ids_json"] or "[]")
                response = [ids.get(k,(None,None)) for k in refs]
                seq = tuple(k for k,role in response if role == "assistant")
                if (seq and seq in src.expected[u] and ids.get(a)==(seq[0],"assistant")
                        and all(k and role in ("assistant","tool") for k,role in response)):
                    pairs.append(u)
                    if len(seq) == 1:
                        c["single_answer_rows"] += 1
                        c["single_answer_diff"] += body(r["assistant_text"]) != src.messages[seq[0]].digest
                else:
                    c["wrong_reply_path"] += 1
        wanted = {k for k,m in src.messages.items() if src.aliases[k]==k and m.role in ("user","assistant")}
        delta(c,"raw",wanted,found)
        delta(c,"user_rows",{k for k in wanted if src.messages[k].role=="user"},users)
        delta(c,"turn",src.expected,turns)
        if p=="chatgpt":
            delta(c,"all_editions",src.historical|src.expected.keys(),archive_turns)
        delta(c,"reply_path",src.expected,pairs)
        if src.expected or turns:
            c["nonempty_chats"] += 1
            c["nonempty_equal_once"] += Counter(turns)==Counter(src.expected.keys())
        if p=="codex" and src.origin in ("user","realtime_voice"):
            delta(c,"human_turn",src.expected,turns)
        if not src.incomplete:
            delta(c,"resolved_turn",src.expected,turns)

    def report(self, known):
        c = self.c
        delta(c,"chat",known,[k for k,rows in self.threads.items() for _ in rows])
        c["unknown_turn_chats"] = len(known-self.seen)
        for tid in self.threads.keys()-self.seen:
            for row in self.threads[tid]:
                n = self.db.execute("select count(*) from ai_chat_turns where thread_id=?",
                                    (row["thread_id"],)).fetchone()[0]
                c["turns_without_source" if tid not in known else "turns_unassessed"] += n
        return dict(sorted(c.items()))

INJECTED = re.compile(r"^\s*(?:# AGENTS\.md\b|<(?:environment_context|subagent_notification|"
    r"agent_message|codex_delegation|realtime_delegation|turn_aborted|permissions|"
    r"developer_instructions|skill|codex_internal_context|heartbeat|goal_context|"
    r"external_codex_apps_\w+|current_time_reminder|context_summary|system_reminder|"
    r"app-context|collaboration_mode|instructions|attachment_context|user_shell_command|"
    r"model_switch|recommended_plugins|memory_summary|in-app-browser-context)\b)")
TOOLS = {"function_call","function_call_output","custom_tool_call","custom_tool_call_output",
         "web_search_call","tool_search_call","tool_search_output","image_generation_call"}


@contextlib.contextmanager
def stream(path, decoder):
    with path.open("rb") as f:
        if path.suffix != ".zst":
            yield f
            return
        with subprocess.Popen([str(decoder),"-qdc","-M128MB"], stdin=f, stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL, bufsize=1<<20) as child:
            try:
                yield child.stdout
                if child.wait(timeout=10):
                    raise ValueError()
            finally:
                child.stdout.close()
                if child.poll() is None:
                    child.kill()


def rollout(f, size, c):
    chat, tid, active, last, current = Chat(), None, None, None, None
    idx = used = line = 0
    previous = mirror = None
    aborted, complete, tasks = set(), set(), set()
    asks, replies = {}, groups()
    digest = hashlib.sha256()
    while size is None or used < size:
        b = f.readline(min(64<<20, size-used) if size is not None else 64<<20)
        if not b:
            break
        if not b.endswith(b"\n"):
            if len(b) >= 64<<20:
                raise ValueError()
            chat.incomplete = True
            c["partial_tail"] += 1
            break
        used += len(b)
        if used > 96<<30:
            raise ValueError()
        digest.update(b)
        line += 1
        try:
            obj = json.loads(b)
            kind = obj["type"]
            v = obj.get("payload") or {}
            typ = v.get("type")
            ts = stamp(obj.get("timestamp"))
        except (ValueError, KeyError, AttributeError, TypeError):
            c["malformed_lines"] += 1
            chat.incomplete = True
            continue
        if kind == "session_meta":
            native = ident(v["id"])
            if tid and native != tid:
                c["conflicting_meta"] += 1
                chat.incomplete = True
            else:
                tid = native
                chat.origin = v.get("thread_source")
            continue
        if kind == "turn_context" and v.get("turn_id"):
            if active != v["turn_id"]:
                current = mirror = None
            active = v["turn_id"]
            continue
        event = kind == "event_msg"
        if event and typ == "task_started":
            active = v.get("turn_id") or ("missing",line)
            tasks.add(active)
            current = mirror = None
            continue
        if event and typ in ("turn_aborted","task_complete","task_cancelled","task_canceled"):
            target = v.get("turn_id") or active
            (complete if typ=="task_complete" else aborted).add(target)
            current = mirror = None
            continue
        item = v.get("item") or {}
        projected = event and typ == "item_completed" and item.get("type") == "UserMessage"
        if projected:
            if v.get("thread_id") != tid or v.get("turn_id") != active:
                c["item_context_diff"] += 1
                chat.incomplete = True
            role, text = "user", parts(item.get("content"))
            typ = "user_message"
            chat.projected.add(f"{tid}:{line}:{typ}")
        elif event and typ == "user_message":
            role, text = "user", v.get("message")
        elif kind == "response_item" and typ == "message" and v.get("role") in ("user","assistant"):
            role, text = v["role"], parts(v.get("content"))
        elif idx and ((kind=="response_item" and typ in TOOLS) or kind=="compacted"):
            typ = typ or kind
            role, text = "tool", None
        else:
            continue
        if not tid:
            raise ValueError()
        represented = role != "user" or event
        key = f"{tid}:{line}:{typ}" if represented else str(v.get("id") or line)
        local = sid("ai_msg","codex",tid,"line",line,typ,*(
            [] if event else [v.get("call_id") or v.get("id") or ""]))
        m = Msg(role,body(text),ts,previous,line,active,v.get("phase"),index=idx,key=local,update=ts)
        chat.add(key,m)
        if represented:
            previous, idx = local, idx+1
        alt = str((item if projected else v).get("id") or line) if role!="tool" else str(line)
        if alt != key:
            if alt in chat.aliases:
                c["ambiguous_alias"] += 1
                chat.incomplete = True
            else:
                chat.aliases[alt] = key
        if role == "user":
            if projected:
                c["user_items"] += 1
            if not text or not text.strip() or INJECTED.match(text):
                chat.excluded[key] = "context_or_empty"
                continue
            if mirror and mirror[0]!=kind and mirror[2]==active:
                if chat.messages[mirror[1]].digest == m.digest:
                    chat.aliases[key] = mirror[1]
                    chat.aliases[alt] = mirror[1]
                    c["mirrored_user"] += 1
                    mirror = None
                    continue
                c["unequal_mirror_candidates"] += 1
                chat.incomplete = True
                # The native completed item wins over a conflicting adjacent
                # model input. Keep both bodies, never call the pair exact.
                if projected and mirror[0]=="response_item" and mirror[1] in asks:
                    chat.excluded[mirror[1]] = "ambiguous_representation"
                    del asks[mirror[1]]
            current = key
            asks[key] = active
            mirror = kind,key,active
        elif role == "assistant":
            mirror = None
            if current and text and text.strip() and v.get("channel") in (None,"final","commentary"):
                replies[current].append(key)
            elif not current:
                c["unanchored_assistant"] += 1
    c["decoded_bytes"] += used
    c["decoded_lines"] += line
    if size is not None and size != used:
        chat.incomplete = True
    chat.revisions.add(digest.hexdigest())
    c["aborted_tasks"] += len(aborted)
    c["tasks_no_input"] += len(tasks-set(asks.values()))
    for key,task in asks.items():
        seq = replies[key]
        if task in aborted:
            chat.excluded[key] = "aborted"
        elif not seq:
            chat.excluded[key] = "no_assistant"
        elif task not in complete and not any(chat.messages[k].phase=="final_answer" for k in seq):
            chat.excluded[key] = "unconfirmed_end"
        else:
            chat.expected[key] = {tuple(seq)}
    return ident(tid),chat


def files(root, c):
    def fail(_):
        c["walk_errors"] += 1
    for d,dirs,names in os.walk(root,onerror=fail):
        dirs[:] = [n for n in dirs if n not in (".git","node_modules",".venv","__pycache__")]
        for name in names:
            yield Path(d)/name


def codex(audit, args):
    h,c = args.codex,audit.c
    with contextlib.closing(ro(h/"state_5.sqlite")) as state:
        rows = {ident(r["id"]):r for r in state.execute(
            "select id,thread_source,rollout_path,archived,created_at_ms,updated_at_ms,git_branch from threads")}
    index = set()
    with (h/"session_index.jsonl").open("rb") as src:
        for b in src:
            try:
                key = ident(decode(b)["id"])
                c["repeat_index"] += key in index
                index.add(key)
            except (ValueError,TypeError,KeyError):
                c["bad_index"] += 1
    c.update(state=len(rows),index=len(index),index_only=len(index-rows.keys()),
             state_only=len(rows.keys()-index),archived_flag=sum(r["archived"] for r in rows.values()))
    roster = {}
    for folder in (h/"sessions", h/"archived_sessions"):
        if not folder.exists():
            c["absent_archive_directory" if folder.name=="archived_sessions" else "absent_sessions"] += 1
            continue
        for p in files(folder,c):
            if p.name.endswith((".jsonl",".jsonl.zst")):
                roster[p] = p.stat()
            elif p.name.startswith("rollout-"):
                c["unsupported_file"] += 1
    for r in rows.values():
        p = Path(r["rollout_path"])
        if p not in roster and Path(str(p)+".zst") not in roster:
            c["state_path_unresolved"] += 1
    known = set(rows)|index
    def accept(tid,chat,path):
        known.add(tid)
        if tid in audit.seen:
            c["duplicate_file_chat"] += 1
            c["alternate_file_revision"] += chat.revisions != audit.file_revs[tid]
            return
        if tid in rows:
            r = rows[tid]
            if path and str(path) not in (r["rollout_path"],r["rollout_path"]+".zst"):
                c["file_id_conflict"] += 1
                chat.incomplete = True
            chat.branch = r["git_branch"]
            chat.created,chat.updated = stamp(r["created_at_ms"]),stamp(r["updated_at_ms"])
            chat.origin = r["thread_source"]
        else:
            c["rollout_only_vs_state"] += 1
        if chat.origin not in ("user","realtime_voice"):
            why = ("automated" if chat.origin in ("guardian_review","automation","subagent")
                   else "uncertain_origin")
            c[why+"_chats"] += 1
            chat.excluded.update(dict.fromkeys(chat.expected,why))
            chat.expected.clear()
        else:
            c["human_origin_chats"] += 1
            c["human_origin_stored"] += tid in audit.threads
        audit.db.execute("begin")
        try:
            audit.check(tid,chat)
        finally:
            audit.db.rollback()
    c["roster_files"] = len(roster)
    for p,stat in sorted(roster.items()):
        z = p.suffix==".zst"
        c["archives" if z else "plain"] += 1
        try:
            with stream(p,args.decoder) as f:
                tid,chat = rollout(f,None if z else stat.st_size,c)
            after = p.stat()
            if (after.st_ino,after.st_size,after.st_mtime_ns)!=(stat.st_ino,stat.st_size,stat.st_mtime_ns):
                chat.incomplete = True
                c["changed_file"] += 1
        except (OSError,ValueError,KeyError,TypeError,AttributeError,subprocess.SubprocessError):
            c["failed_files"] += 1
            continue
        accept(tid,chat,p)
    for p in args.zip_roots:
        for f in p.glob("*.zip"):
            try:
                with zipfile.ZipFile(f) as z:
                    for member in z.infolist():
                        if re.fullmatch(r"rollout-.*\.jsonl",Path(member.filename).name):
                            with z.open(member) as src:
                                tid,chat = rollout(src,member.file_size,c)
                            c["zip_rollouts"] += 1
                            accept(tid,chat,None)
            except (OSError,zipfile.BadZipFile,ValueError,RuntimeError):
                c["zip_errors"] += 1
    return audit.report(known)


"""Source-only ChatGPT export and captured-page readers for independent_audit."""


def graph(conv, rev, c):
    chat = Chat(created=stamp(conv.get("create_time")),updated=stamp(conv.get("update_time")))
    chat.revisions.add(rev)
    nodes = conv["mapping"]
    current, path = conv.get("current_node"), set()
    while current:
        if current in path or current not in nodes:
            c["broken_current_path"] += 1
            chat.incomplete = True
            break
        path.add(current)
        current = nodes[current].get("parent")
    visible, children = {}, groups()
    for k,n in nodes.items():
        parent = n.get("parent")
        children[parent].append(k)
        if parent and parent not in nodes:
            c["missing_parent"] += 1
            chat.incomplete = True
        if n.get("id") != k:
            c["node_id_diff"] += 1
            chat.incomplete = True
        m = n.get("message")
        if not m:
            continue
        key = ident(m["id"])
        role = m["author"]["role"]
        content = m.get("content") or {}
        text = parts(content.get("parts",content.get("text")))
        typ = content.get("content_type")
        md = m.get("metadata") or {}
        partial = (any(not isinstance(x,str) for x in content.get("parts") or [])
                   or bool(md.get("attachments")) or typ not in ("text","multimodal_text"))
        status = m.get("status")
        c["missing_status"] += status is None
        c["missing_update"] += "update_time" not in m
        chat.add(key,Msg(role,body(text),stamp(m.get("create_time")),parent,k,
                         status=status,update=stamp(m.get("update_time")),partial=partial))
        if role not in ("user","assistant"):
            continue
        if status in ("cancelled","canceled","interrupted","aborted","failed","in_progress"):
            if role=="user":
                chat.excluded[key] = "canceled_or_open"
            c["nonfinal_messages"] += 1
            continue
        if (typ not in ("text","multimodal_text") or md.get("is_visually_hidden_from_conversation")
                or m.get("channel") in ("analysis","tool") or m.get("recipient") not in (None,"all")
                or not text or not text.strip()):
            if role=="user":
                chat.excluded[key] = "hidden_context_or_nontext"
            continue
        visible[k] = key
    order = sorted(chat.messages,key=lambda k:((chat.messages[k].time or "0000")[:19],k))
    for i,key in enumerate(order):
        chat.messages[key].index = i
    c["branch_points"] += sum(len(v)>1 for k,v in children.items() if k)
    # Traverse ancestors. Alternate assistant branches remain separate paths.
    paths = groups()
    for node,key in visible.items():
        if chat.messages[key].role != "assistant":
            continue
        seen,chain,cur = set(),[],node
        while cur in nodes and cur not in seen:
            seen.add(cur)
            msg = nodes[cur].get("message") or {}
            if (msg.get("author") or {}).get("role") == "user":
                if cur in visible:
                    paths[visible[cur]].append((node in path,tuple(reversed(chain))))
                break
            if cur in visible:
                chain.append(visible[cur])
            cur = nodes[cur].get("parent")
        else:
            c["unanchored_assistant"] += 1
            if cur in seen:
                chat.incomplete = True
    for key in visible.values():
        if chat.messages[key].role!="user":
            continue
        replies = paths[key]
        if not replies:
            chat.excluded[key] = "no_assistant"
            continue
        active = [seq for marked,seq in replies if marked]
        if active:
            chat.expected[key] = {max(active,key=len)}
        else:
            all_paths = {seq for _,seq in replies}
            chat.expected[key] = {s for s in all_paths if not any(t[:len(s)]==s and t!=s for t in all_paths)}
            c["off_current_branch"] += 1
    chat.editions[rev] = chat.messages.copy()
    chat.clocks[rev] = (chat.created,chat.updated)
    return chat


def export_data(args,c,known):
    result,seen,latest = {},set(),0

    def ingest(b):
        nonlocal latest
        rev = sha(b)
        if rev in seen:
            c["duplicate_shard"] += 1
            return
        seen.add(rev)
        data = decode(b)
        if not isinstance(data,list):
            raise ValueError()
        c["export_shards"] += 1
        for conv in data:
            try:
                tid = ident(conv.get("conversation_id") or conv.get("id"))
                known.add(tid)
                if conv.get("id",tid)!=tid:
                    c["conflicting_chat_id"] += 1
                updated = conv.get("update_time") or 0
                latest = max(latest,updated)
                candidate = graph(conv,rev,c)
                if tid in result:
                    c["repeated_export_chat"] += 1
                    prev,old = result[tid]
                    tie = updated==prev
                    if updated < prev:
                        candidate,old,updated = old,candidate,prev
                    overlap = candidate.messages.keys() & old.messages.keys()
                    c["version_body_diff"] += sum(candidate.messages[k].digest!=old.messages[k].digest for k in overlap)
                    c["older_only_prompts"] += len(old.expected.keys()-candidate.expected.keys())
                    candidate.historical.update(old.historical|old.expected.keys())
                    candidate.editions.update(old.editions)
                    candidate.clocks.update(old.clocks)
                    if tie and candidate.messages!=old.messages:
                        c["ambiguous_version"] += 1
                        candidate.incomplete = True
                result[tid] = updated,candidate
            except (ValueError,TypeError,KeyError,AttributeError,OverflowError):
                c["malformed_conversation"] += 1

    for root in args.export:
        for p in sorted(x for x in files(root,c) if x.suffix.lower()==".zip" or x.name.startswith("conversations")):
            try:
                if re.fullmatch(r"conversations(?:-\d+)?\.json",p.name):
                    if p.stat().st_size > LIMIT:
                        raise ValueError()
                    ingest(p.read_bytes())
                elif p.suffix.lower()==".zip":
                    with zipfile.ZipFile(p) as z:
                        for info in z.infolist():
                            if re.fullmatch(r"conversations(?:-\d+)?\.json",Path(info.filename).name):
                                c["zip_shards"] += 1
                                if info.file_size > LIMIT:
                                    raise ValueError()
                                ingest(z.read(info))
            except (OSError,ValueError,zipfile.BadZipFile,RuntimeError):
                c["unreadable_zip" if p.suffix.lower()==".zip" else "bad_shard"] += 1
    c["export_chats"] = len(result)
    c["latest_export_update"] = stamp(latest) if latest else None
    return {k:v[1] for k,v in result.items()}


def inbox(root,c,known):
    pages = groups()
    for p in files(root,c):
        if p.suffix!=".json" or p.parent==root:
            continue
        try:
            if p.stat().st_size > 8<<20:
                raise ValueError()
            b = p.read_bytes()
            rev = sha(b)
            doc = decode(b)
            r,q = doc["response"],doc["request"]
            tid = ident(r["thread"]["id"])
            if not doc.get("schema"):
                c["unversioned_pages"] += 1
                if q["threadId"]==tid and p.parent.name==tid and p.stem==rev:
                    known.add(tid)
                continue
            if (q["threadId"]!=tid or p.parent.name!=tid or p.stem!=rev
                    or doc["schema"]!="hapa.chatgpt-connector-page.v1"):
                raise ValueError()
            known.add(tid)
            pages[tid].append((r["thread"].get("updatedAt") or 0,p.stat().st_mtime_ns,
                               rev,q.get("cursor"),r))
            c["connector_pages"] += 1
            c["paginated_pages"] += bool(r["page"].get("hasMore"))
        except (ValueError,TypeError,KeyError,OSError):
            c["bad_page"] += 1
    c["connector_chats"] = len(pages)
    c["latest_page_update"] = stamp(max((x[0] for v in pages.values() for x in v),default=None))
    return pages


def add_pages(chat,pages,c):
    cursor = None
    seen = set()
    turns = set()
    edition = None
    while True:
        options = [v for v in pages if (v[3] or None)==cursor]
        if not options or cursor in seen:
            chat.incomplete = True
            c["page_gap_or_cycle"] += 1
            break
        seen.add(cursor)
        updated,_,rev,_,r = max(options,key=lambda x:x[:3])
        if edition is not None and updated!=edition:
            c["page_edition_change"] += 1
            chat.incomplete = True
        edition = updated
        chat.revisions.add(rev)
        chat.editions[rev] = {}
        c["used_pages"] += 1
        for t in r["turns"]:
            turn = ident(t["id"])
            if turn in turns:
                c["duplicate_connector_turn"] += 1
                continue
            turns.add(turn)
            ask = None
            seq = groups()
            if t.get("status") is None:
                chat.incomplete = True
            if not t.get("status"):
                c["unknown_interval_status"] += 1
            for item in t["items"]:
                role = {"agentMessage":"assistant","userMessage":"user"}.get(item["type"])
                if role is None:
                    c["connector_other_item"] += 1
                    continue
                key = ident(item["id"])
                content = item.get("content") if role=="user" else item.get("text")
                text = parts(content)
                clipped = bool(item.get("truncated")) or any(isinstance(x,dict) and x.get("truncated")
                                 for x in (content if isinstance(content,list) else []))
                if clipped:
                    c["clipped_items"] += 1
                    chat.incomplete = True
                ts = item.get("createdAt") or t.get("startedAt" if role=="user" else "completedAt")
                m = Msg(role,body(text),stamp(ts),task=turn,status=t.get("status"),partial=clipped)
                chat.editions[rev][key] = m
                if key in chat.messages:
                    c["overlap_item"] += 1
                    if m.digest!=chat.messages[key].digest or m.role!=chat.messages[key].role:
                        c["overlap_diff"] += 1
                else:
                    chat.add(key,m)
                if role=="user":
                    ask = key if text and text.strip() else None
                    if ask:
                        seq[ask]
                elif ask and text and text.strip():
                    seq[ask].append(key)
                elif not ask:
                    c["connector_unanchored_answer"] += 1
            for key,replies in seq.items():
                if key in chat.expected:
                    c["overlap_pair"] += 1
                    continue
                if t.get("status") not in ("completed",None):
                    chat.excluded[key] = "canceled_or_open"
                elif replies:
                    chat.expected[key] = {tuple(replies)}
                    chat.excluded.pop(key,None)
                    c["connector_added_pairs"] += 1
                else:
                    chat.excluded[key] = "no_assistant"
        page = r["page"]
        cursor = page.get("nextCursor")
        if not cursor:
            if page.get("hasMore"):
                chat.incomplete = True
                c["page_gap_or_cycle"] += 1
            break


def chatgpt(audit,args):
    known,c = set(),audit.c
    sources = export_data(args,c,known)
    pages = inbox(args.inbox,c,known) if args.inbox else {}
    c["connector_only_chats"] = len(pages.keys()-sources.keys())
    for tid,group in pages.items():
        chat = sources.setdefault(tid,Chat())
        try:
            add_pages(chat,group,c)
        except (TypeError,ValueError,KeyError,AttributeError):
            c["malformed_page_content"] += 1
            chat.incomplete = True
    for tid,chat in sources.items():
        c["prompt_status_unknown"] += sum(chat.messages[k].status is None for k in chat.expected)
        c["reply_status_unknown"] += sum(any(chat.messages[i].status is None for seq in paths for i in seq)
                                          for paths in chat.expected.values())
        audit.check(tid,chat)
    return audit.report(known)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("platform",choices=["codex","chatgpt"])
    ap.add_argument("--db",type=Path,required=True)
    ap.add_argument("--codex",type=Path,default=HOME/".codex")
    ap.add_argument("--decoder",type=Path,default=Path("/opt/homebrew/bin/zstd"))
    ap.add_argument("--export",type=Path,action="append",default=[])
    ap.add_argument("--zip-root",type=Path,action="append",dest="zip_roots",default=[])
    ap.add_argument("--inbox",type=Path)
    args = ap.parse_args()
    start = now()
    with contextlib.closing(ro(args.db)) as db:
        if args.platform=="chatgpt":
            db.execute("begin")
        version = db.execute("pragma data_version").fetchone()[0]
        audit = Audit(db,args.platform)
        counts = codex(audit,args) if args.platform=="codex" else chatgpt(audit,args)
        counts["db_changed_during_read"] = int(db.execute("pragma data_version").fetchone()[0]!=version)
    print(json.dumps(dict(platform=args.platform,start=start,end=now(),counts=counts)))


if __name__=="__main__":
    try:
        main()
    except Exception as exc:
        print(json.dumps({"incomplete":True,"failure":type(exc).__name__}))
        raise SystemExit(1)
