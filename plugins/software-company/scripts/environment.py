"""Transactional local Pub/Sub state; never invokes a model or host agent."""

from __future__ import annotations

import argparse
from contextlib import contextmanager
from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import sys
from typing import Any, Iterator
from urllib.parse import quote
import uuid

sys.dont_write_bytecode = True
import protocol


IGNORED = {".git", ".software-company", ".runtime", "__pycache__", ".pytest_cache"}
PLANNING = {"prd": "ProductManager", "architecture": "Architect", "plan": "ProjectManager"}
REJECTION_OWNER = {"PRD_REJECTED": "ProductManager", "ARCH_REJECTED": "Architect",
                   "PLAN_REJECTED": "ProjectManager", "CODE_REJECTED": "Engineer"}
TECHNICAL_ERRORS = {"technical", "tool_unavailable", "permission_denied", "usage_limit", "protocol", "corruption"}
RESUMABLE_HOST_ERRORS = {"tool_unavailable", "permission_denied", "usage_limit"}


class EnvironmentError(ValueError):
    """A request cannot safely progress the run."""


class ForeignAttemptError(EnvironmentError):
    """A late, foreign, or conflicting packet must not mutate an execution."""


def encoded(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def identifier(value: str) -> str:
    if not isinstance(value, str) or not protocol.re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:-]*", value):
        raise EnvironmentError("Invalid identifier")
    return value


def relative(value: str) -> str:
    if not isinstance(value, str) or not value or "\\" in value or ":" in value or any(mark in value for mark in "*?[]"):
        raise EnvironmentError("Use a relative POSIX path")
    path = Path(value)
    if path.is_absolute() or ".." in path.parts or any(part in IGNORED for part in path.parts):
        raise EnvironmentError("Path escapes authorized source scope")
    return path.as_posix()


def inside(path: str, scopes: list[str]) -> bool:
    normalized = os.path.normcase(path).replace("\\", "/")
    return any(scope == "." or normalized == os.path.normcase(scope).replace("\\", "/")
               or normalized.startswith(os.path.normcase(scope).replace("\\", "/") + "/") for scope in scopes)


class Environment:
    """One run database, atomically attached to the workspace writer registry."""

    def __init__(self, workspace: str | Path, run_id: str):
        self.workspace = Path(workspace).resolve()
        self.run_id = identifier(run_id)
        self.root = self.workspace / ".software-company" / "runs" / run_id
        if not self.root.resolve().is_relative_to(self.workspace):
            raise EnvironmentError("Run state must stay inside its workspace")
        path = self.root / "state.sqlite"
        if not path.is_file():
            raise EnvironmentError("Run does not exist")
        self.db = sqlite3.connect(path, timeout=10, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.execute("ATTACH DATABASE ? AS workspace_state", (str(self.workspace / ".software-company/workspace.sqlite"),))
        for database in ("main", "workspace_state"):
            self.db.execute(f"PRAGMA {database}.journal_mode=DELETE")
            self.db.execute(f"PRAGMA {database}.synchronous=FULL")

    def close(self) -> None:
        self.db.close()

    @contextmanager
    def transaction(self) -> Iterator[None]:
        self.db.execute("BEGIN IMMEDIATE")
        try:
            yield
        except BaseException:
            self.db.execute("ROLLBACK")
            raise
        else:
            self.db.execute("COMMIT")

    @classmethod
    def create(cls, workspace: str | Path, run_id: str, mode: str, root_thread_id: str,
               source_scope: list[str], requirement: str = "", root_task_name: str = "/root",
               max_attempts: int = 100) -> Environment:
        identifier(run_id)
        protocol._mode(mode)
        if mode in {"plan", "boss"} and not requirement.strip():
            raise EnvironmentError("Plan and Boss require a requirement")
        if not root_thread_id or not root_task_name or not source_scope or type(max_attempts) is not int or max_attempts < 1:
            raise EnvironmentError("Missing root identity, source scope, or attempt budget")
        scopes = [relative(scope) for scope in source_scope]
        workspace = Path(workspace).resolve()
        if (workspace / ".software-company").is_symlink():
            raise EnvironmentError("Run state directory cannot be a symlink")
        root = workspace / ".software-company/runs" / run_id
        root.mkdir(parents=True, exist_ok=True)
        path = root / "state.sqlite"
        try:
            with path.open("xb"):
                pass
        except FileExistsError as exc:
            raise EnvironmentError("Run already exists") from exc
        db = sqlite3.connect(path)
        db.executescript("""
            CREATE TABLE run(id TEXT PRIMARY KEY, mode TEXT NOT NULL, status TEXT NOT NULL,
                reason TEXT, config TEXT NOT NULL, requirements TEXT NOT NULL DEFAULT '[]',
                plan_event TEXT, code_event TEXT);
            CREATE TABLE events(id TEXT PRIMARY KEY, body TEXT NOT NULL);
            CREATE TRIGGER immutable_events_update BEFORE UPDATE ON events BEGIN SELECT RAISE(ABORT, 'immutable event'); END;
            CREATE TRIGGER immutable_events_delete BEFORE DELETE ON events BEGIN SELECT RAISE(ABORT, 'immutable event'); END;
            CREATE TABLE deliveries(id TEXT PRIMARY KEY, event_id TEXT NOT NULL REFERENCES events(id),
                subscriber TEXT NOT NULL, work_item_id TEXT NOT NULL, state TEXT NOT NULL,
                inputs TEXT NOT NULL, technical_failures INTEGER NOT NULL DEFAULT 0,
                UNIQUE(event_id, subscriber, work_item_id));
            CREATE TABLE attempts(id TEXT PRIMARY KEY, delivery_id TEXT NOT NULL REFERENCES deliveries(id),
                state TEXT NOT NULL, context TEXT NOT NULL, baseline TEXT NOT NULL,
                expected_task_name TEXT NOT NULL,
                host_root_id TEXT, host_task_name TEXT, result_digest TEXT, result TEXT,
                error_class TEXT, error_message TEXT, stopped_evidence TEXT, bind_receipt TEXT);
            CREATE TABLE attempt_turns(attempt_id TEXT NOT NULL REFERENCES attempts(id), ordinal INTEGER NOT NULL,
                phase TEXT NOT NULL, message TEXT NOT NULL, tool TEXT NOT NULL, host_receipt TEXT NOT NULL,
                receipt_digest TEXT NOT NULL, PRIMARY KEY(attempt_id,ordinal), UNIQUE(attempt_id,receipt_digest));
            CREATE TABLE role_agents(role TEXT PRIMARY KEY, host_root_id TEXT NOT NULL,
                host_task_name TEXT NOT NULL, UNIQUE(host_root_id, host_task_name));
            CREATE TABLE host_history(host_root_id TEXT NOT NULL, host_task_name TEXT NOT NULL,
                role TEXT NOT NULL, retired_evidence TEXT, PRIMARY KEY(host_root_id,host_task_name));
            CREATE TABLE artifact_versions(artifact_id TEXT NOT NULL, version INTEGER NOT NULL,
                owner TEXT NOT NULL, path TEXT UNIQUE NOT NULL, sha256 TEXT NOT NULL,
                attempt_id TEXT, inputs TEXT NOT NULL, committed INTEGER NOT NULL DEFAULT 0,
                valid INTEGER NOT NULL DEFAULT 1, metadata TEXT NOT NULL,
                PRIMARY KEY(artifact_id, version));
            CREATE TRIGGER immutable_artifact_update BEFORE UPDATE OF artifact_id,version,owner,path,sha256,attempt_id,inputs,metadata,committed
                ON artifact_versions WHEN OLD.committed=1 BEGIN SELECT RAISE(ABORT, 'immutable artifact'); END;
            CREATE TRIGGER immutable_artifact_delete BEFORE DELETE ON artifact_versions WHEN OLD.committed=1
                BEGIN SELECT RAISE(ABORT, 'immutable artifact'); END;
            CREATE TABLE work_items(id TEXT PRIMARY KEY, definition TEXT NOT NULL, plan_version INTEGER NOT NULL,
                state TEXT NOT NULL, delivered_source TEXT);
            CREATE TABLE issues(issue_key TEXT PRIMARY KEY, work_item_id TEXT NOT NULL, owner TEXT NOT NULL,
                artifact_id TEXT NOT NULL, rejection_count INTEGER NOT NULL, status TEXT NOT NULL, aliases TEXT NOT NULL);
        """)
        db.close()
        env = cls(workspace, run_id)
        env.db.execute("CREATE TABLE IF NOT EXISTS workspace_state.writer_lease(workspace TEXT PRIMARY KEY, run_id TEXT NOT NULL, attempt_id TEXT NOT NULL)")
        config = {"root_thread_id": root_thread_id, "root_task_name": root_task_name,
                  "source_scope": scopes, "max_attempts": max_attempts,
                  "exclusions": sorted(IGNORED), "requirement": requirement}
        with env.transaction():
            env.db.execute("INSERT INTO run(id,mode,status,config) VALUES(?,?,?,?)",
                           (run_id, mode, "active", encoded(config)))
            if mode in {"plan", "boss"}:
                if not requirement.strip():
                    raise EnvironmentError("Plan and Boss require a requirement")
                env._control("REQUIREMENT_SUBMITTED", "plan-main", summary=requirement)
            elif mode == "generate":
                env.db.execute("UPDATE run SET status='awaiting_plan',reason='Complete imported plan required'")
            else:
                env.db.execute("UPDATE run SET status='awaiting_review',reason='Explicit review inputs required'")
        return env

    def _run(self) -> dict[str, Any]:
        row = dict(self.db.execute("SELECT * FROM run").fetchone())
        row["config"] = json.loads(row["config"])
        row["requirements"] = json.loads(row["requirements"])
        return row

    def _event(self, event_id: str) -> dict[str, Any]:
        row = self.db.execute("SELECT body FROM events WHERE id=?", (event_id,)).fetchone()
        if row is None:
            raise EnvironmentError("Unknown causation event")
        return json.loads(row[0])

    def _refs(self) -> list[dict[str, Any]]:
        rows = self.db.execute("SELECT artifact_id,MAX(version) AS version FROM artifact_versions WHERE committed=1 AND valid=1 GROUP BY artifact_id").fetchall()
        return [self._reference(self._artifact(row["artifact_id"], row["version"])) for row in rows]

    def _artifact(self, artifact_id: str, version: int) -> dict[str, Any]:
        row = self.db.execute("SELECT * FROM artifact_versions WHERE artifact_id=? AND version=?", (artifact_id, version)).fetchone()
        if row is None:
            raise EnvironmentError("Unknown artifact version")
        result = dict(row)
        result["inputs"] = json.loads(result["inputs"])
        result["metadata"] = json.loads(result["metadata"])
        return result

    @staticmethod
    def _reference(artifact: dict[str, Any], with_path: bool = False) -> dict[str, Any]:
        result = {key: artifact[key] for key in ("artifact_id", "version", "sha256")}
        if with_path:
            result["path"] = artifact["path"]
        return result

    def _latest(self, artifact_id: str) -> dict[str, Any] | None:
        row = self.db.execute("SELECT MAX(version) FROM artifact_versions WHERE artifact_id=? AND committed=1 AND valid=1", (artifact_id,)).fetchone()
        return self._artifact(artifact_id, row[0]) if row[0] is not None else None

    def _validate_inputs(self, refs: list[dict[str, Any]]) -> None:
        for ref in refs:
            artifact = self._artifact(ref["artifact_id"], ref["version"])
            latest = self._latest(ref["artifact_id"])
            if not artifact["committed"] or not artifact["valid"] or latest is None or latest["version"] != ref["version"] or artifact["sha256"] != ref["sha256"]:
                raise EnvironmentError("Stale or forged artifact input")
            self._check_file(artifact)

    def _check_file(self, artifact: dict[str, Any]) -> None:
        path = self.root / artifact["path"]
        if not path.resolve().is_relative_to(self.root.resolve()) or not path.is_file() or path.is_symlink() or digest(path.read_bytes()) != artifact["sha256"]:
            raise EnvironmentError("Missing or corrupt immutable artifact")
        if artifact["artifact_id"] == "code":
            for item in artifact["metadata"]["files"].values():
                blob = self.root / item["blob"]
                if not blob.resolve().is_relative_to(self.root.resolve()) or not blob.is_file() or blob.is_symlink() or digest(blob.read_bytes()) != item["sha256"]:
                    raise EnvironmentError("Missing or corrupt source blob")

    def _manifest(self) -> dict[str, str]:
        result = {}
        for directory, folders, files in os.walk(self.workspace, followlinks=False):
            folders[:] = sorted(name for name in folders if name not in IGNORED)
            for name in folders:
                child = Path(directory) / name
                if child.is_symlink() or child.is_junction() or not child.resolve().is_relative_to(self.workspace):
                    raise EnvironmentError("Source directory symlinks are unsupported")
            for name in sorted(files):
                if name.endswith((".pyc", ".pyo")):
                    continue
                path = Path(directory) / name
                if path.is_symlink() or not path.resolve().is_relative_to(self.workspace):
                    raise EnvironmentError("Source file escapes workspace")
                result[path.relative_to(self.workspace).as_posix()] = digest(path.read_bytes())
        return result

    def _deliver(self, event_id: str, subscriber: str, work_item_id: str, inputs: list[dict[str, Any]] | None = None) -> str:
        event = self._event(event_id)
        if subscriber not in protocol.subscribers(event["publish_event"], self._run()["mode"]) or subscriber == "Environment":
            raise EnvironmentError("Illegal delivery subscriber")
        delivery_id = "delivery-" + uuid.uuid4().hex
        self.db.execute("INSERT OR IGNORE INTO deliveries(id,event_id,subscriber,work_item_id,state,inputs) VALUES(?,?,?,?,?,?)",
                        (delivery_id, event_id, subscriber, work_item_id, "pending", encoded(self._refs() if inputs is None else inputs)))
        return self.db.execute("SELECT id FROM deliveries WHERE event_id=? AND subscriber=? AND work_item_id=?",
                               (event_id, subscriber, work_item_id)).fetchone()[0]

    def _append(self, event: dict[str, Any], route: bool = True) -> None:
        self.db.execute("INSERT INTO events(id,body) VALUES(?,?)", (event["event_id"], encoded(event)))
        if route:
            for recipient in protocol.subscribers(event["publish_event"], self._run()["mode"]):
                if recipient != "Environment":
                    work = "plan-main" if recipient in {"ProductManager", "Architect", "ProjectManager"} or event["publish_event"] == "PLAN_READY" else event["work_item_id"]
                    self._deliver(event["event_id"], recipient, work)

    def _control(self, name: str, work_item_id: str, cause: dict[str, Any] | None = None,
                 summary: str = "Environment transition", route: bool = True,
                 content: dict[str, Any] | None = None, refs: list[dict[str, Any]] | None = None) -> dict[str, Any]:
        run = self._run()
        event = {"schema_version": "2", "attempt_id": None, "run_id": self.run_id, "event_id": "evt-" + uuid.uuid4().hex,
                 "causation_id": cause["event_id"] if cause else None, "work_item_id": work_item_id,
                 "issue_id": None, "agent_role": "Environment", "agent_instance_id": None,
                 "triggered_by_event": cause["publish_event"] if cause else None,
                 "think_decision": "PAUSE" if name == "HUMAN_INTERVENTION_NEEDED" else "PROCEED",
                 "reasoning": "Environment transition", "publish_event": name,
                 "input_versions": self._refs(), "payload": {"summary": summary,
                    "content": content or {"requirement_ids": run["requirements"]},
                    "artifact_refs": refs or [], "target_fix_instructions": None}}
        protocol.validate_environment_event(event, run["mode"])
        self._append(event, route)
        return event

    def pending(self) -> list[dict[str, Any]]:
        return [dict(row) for row in self.db.execute("SELECT id,event_id,subscriber,work_item_id,state FROM deliveries WHERE state='pending' ORDER BY rowid")]

    def status(self) -> dict[str, Any]:
        run = self._run()
        return {"run_id": self.run_id, "mode": run["mode"], "status": run["status"], "reason": run["reason"],
                "requirements": run["requirements"], "pending": self.pending(),
                "attempts": [dict(row) for row in self.db.execute("SELECT id,delivery_id,state,expected_task_name,host_root_id,host_task_name,error_class,error_message FROM attempts ORDER BY rowid")],
                "work_items": [dict(row) for row in self.db.execute("SELECT * FROM work_items ORDER BY rowid")],
                "issues": [dict(row) for row in self.db.execute("SELECT * FROM issues ORDER BY rowid")]}

    def claim(self, delivery_id: str, expected_task_name: str | None = None) -> dict[str, Any]:
        with self.transaction():
            run = self._run()
            if run["status"] != "active":
                raise EnvironmentError("Run is not active")
            if self.db.execute("SELECT COUNT(*) FROM attempts").fetchone()[0] >= run["config"]["max_attempts"]:
                self._pause("attempt_budget", "Attempt budget exhausted")
                return {"status": "paused", "reason": "attempt_budget"}
            delivery = self.db.execute("SELECT * FROM deliveries WHERE id=?", (delivery_id,)).fetchone()
            if delivery is None or delivery["state"] != "pending":
                raise EnvironmentError("Delivery is not pending")
            inputs = json.loads(delivery["inputs"])
            self._validate_inputs(inputs)
            if self.db.execute("SELECT 1 FROM workspace_state.writer_lease WHERE workspace=?", (str(self.workspace),)).fetchone():
                raise EnvironmentError("Workspace has an unconfirmed active writer")
            event = self._event(delivery["event_id"])
            active_host = self.db.execute("SELECT host_task_name FROM role_agents WHERE role=?", (delivery["subscriber"],)).fetchone()
            expected_task_name = expected_task_name or (active_host[0] if active_host else run["config"]["root_task_name"] + "/" + delivery["subscriber"].lower())
            if not expected_task_name.startswith(run["config"]["root_task_name"] + "/"):
                raise EnvironmentError("Spawn intent must identify an independent child agent")
            history = self.db.execute("SELECT role,retired_evidence FROM host_history WHERE host_root_id=? AND host_task_name=?", (run["config"]["root_thread_id"], expected_task_name)).fetchone()
            if history is not None and (history["role"] != delivery["subscriber"] or history["retired_evidence"] is not None):
                raise EnvironmentError("Spawn intent cannot reuse another role or retired host")
            attempt_id = "attempt-" + uuid.uuid4().hex
            context = {"schema_version": "2", "attempt_id": attempt_id, "mode": run["mode"], "run_id": self.run_id, "work_item_id": delivery["work_item_id"],
                       "causation_id": delivery["event_id"], "triggered_by_event": event["publish_event"],
                       "agent_role": delivery["subscriber"], "agent_instance_id": None,
                       "input_versions": inputs, "requirement_ids": run["requirements"],
                       "import_only": bool(run["config"].get("import_only") and delivery["subscriber"] == "ProjectManager" and event["publish_event"] in {"PLAN_IMPORT_REQUESTED", "PLAN_REJECTED"})}
            self.db.execute("INSERT INTO workspace_state.writer_lease VALUES(?,?,?)", (str(self.workspace), self.run_id, attempt_id))
            self.db.execute("INSERT INTO attempts(id,delivery_id,state,context,baseline,expected_task_name) VALUES(?,?,?,?,?,?)",
                            (attempt_id, delivery_id, "claimed", encoded(context), encoded(self._manifest()), expected_task_name))
            self.db.execute("UPDATE deliveries SET state='claimed' WHERE id=?", (delivery_id,))
            (self.root / "attempts" / attempt_id / "output").mkdir(parents=True)
            return {"attempt_id": attempt_id, "context": context, "expected_task_name": expected_task_name,
                    "requested_task_name": expected_task_name.rsplit("/", 1)[-1],
                    "trigger_event": event,
                    "input_artifacts": [{**self._reference(self._artifact(ref["artifact_id"], ref["version"]), True),
                        "absolute_path": str(self.root / self._artifact(ref["artifact_id"], ref["version"])["path"])} for ref in inputs],
                    "task": self._work_definition(delivery["work_item_id"]),
                    "acceptance": self._acceptance(delivery["work_item_id"]),
                    "output_directory": str(self.root / "attempts" / attempt_id / "output"),
                    "role_contract": str(protocol.PACKAGE / "roles" / protocol.REGISTRY["roles"][delivery["subscriber"]]["contract"])}

    def _attempt(self, attempt_id: str) -> dict[str, Any]:
        row = self.db.execute("SELECT * FROM attempts WHERE id=?", (attempt_id,)).fetchone()
        if row is None:
            raise EnvironmentError("Unknown attempt")
        result = dict(row)
        result["context"] = json.loads(result["context"])
        result["baseline"] = json.loads(result["baseline"])
        return result

    def inspect_attempt(self, attempt_id: str) -> dict[str, Any]:
        result = self._attempt(attempt_id)
        result.pop("baseline")
        result["result"] = json.loads(result["result"]) if result["result"] else None
        result["output_directory"] = str(self.root / "attempts" / attempt_id / "output")
        result["turns"] = [dict(row) for row in self.db.execute("SELECT * FROM attempt_turns WHERE attempt_id=? ORDER BY ordinal", (attempt_id,))]
        exists = self.db.execute("SELECT 1 FROM sqlite_master WHERE name='dispatch_intents'").fetchone()
        result["dispatch_intents"] = [dict(row) for row in self.db.execute("SELECT * FROM dispatch_intents WHERE attempt_id=? ORDER BY ordinal", (attempt_id,))] if exists else []
        result["dispatch_records"] = [dict(row) for row in self.db.execute("SELECT * FROM turn_dispatches WHERE attempt_id=? ORDER BY ordinal", (attempt_id,))] if exists else []
        return result

    def _work_definition(self, work_item_id: str) -> dict[str, Any] | None:
        row = self.db.execute("SELECT definition FROM work_items WHERE id=?", (work_item_id,)).fetchone()
        return json.loads(row[0]) if row else None

    def bind(self, attempt_id: str, root_thread_id: str, canonical_task_name: str,
             host_receipt: dict[str, Any] | str | None = None) -> dict[str, Any]:
        with self.transaction():
            attempt = self._attempt(attempt_id)
            run = self._run()
            self._require_v2(attempt)
            if run["status"] != "active" or attempt["state"] != "claimed" or not self._holds_lease(attempt_id) or root_thread_id != run["config"]["root_thread_id"] or canonical_task_name != attempt["expected_task_name"] or not host_receipt:
                raise EnvironmentError("Invalid host binding or attempt state")
            role = attempt["context"]["agent_role"]
            self._remember_host(root_thread_id, canonical_task_name, role)
            existing = self.db.execute("SELECT * FROM role_agents WHERE role=?", (role,)).fetchone()
            if existing is not None and (existing["host_root_id"], existing["host_task_name"]) != (root_thread_id, canonical_task_name):
                raise EnvironmentError("A logical role must retain its independent host instance")
            try:
                self.db.execute("INSERT OR IGNORE INTO role_agents VALUES(?,?,?)", (role, root_thread_id, canonical_task_name))
                owner = self.db.execute("SELECT role FROM role_agents WHERE host_root_id=? AND host_task_name=?", (root_thread_id, canonical_task_name)).fetchone()
                if owner is None or owner[0] != role:
                    raise EnvironmentError("Host agent is already assigned to another role")
            except sqlite3.IntegrityError as exc:
                raise EnvironmentError("Host agent is already assigned") from exc
            context = attempt["context"]
            context["agent_instance_id"] = encoded([root_thread_id, canonical_task_name])
            self.db.execute("UPDATE attempts SET state='running',context=?,host_root_id=?,host_task_name=?,bind_receipt=? WHERE id=?",
                            (encoded(context), root_thread_id, canonical_task_name, encoded(host_receipt), attempt_id))
            return {"attempt_id": attempt_id, "context": context}

    @staticmethod
    def _require_v2(attempt: dict[str, Any]) -> None:
        if attempt["context"].get("schema_version") != "2" or attempt["context"].get("attempt_id") != attempt["id"]:
            raise ForeignAttemptError("Legacy unfinished attempt must stop before a new v2 claim")

    def _holds_lease(self, attempt_id: str) -> bool:
        return self.db.execute("SELECT 1 FROM workspace_state.writer_lease WHERE workspace=? AND run_id=? AND attempt_id=?", (str(self.workspace), self.run_id, attempt_id)).fetchone() is not None

    @staticmethod
    def _native_ids(receipt: Any) -> set[str]:
        """Recognize only explicit public IDs; never derive an ID from a message."""
        result = set()
        if isinstance(receipt, dict):
            for key in ("call_id", "receipt_id"):
                if isinstance(receipt.get(key), str) and receipt[key].strip():
                    result.add(receipt[key])
            item_id = receipt.get("id")
            if isinstance(item_id, str) and item_id.startswith("amsg_"):
                result.add(item_id)
            if isinstance(receipt.get("result"), dict):
                result.update(Environment._native_ids(receipt["result"]))
        return result

    def _ensure_dispatch_storage(self) -> None:
        """Add sidecars while keeping all legacy turn and context bytes intact."""
        self.db.execute("""CREATE TABLE IF NOT EXISTS dispatch_intents(
            id TEXT PRIMARY KEY, attempt_id TEXT NOT NULL REFERENCES attempts(id), ordinal INTEGER NOT NULL,
            root_thread_id TEXT NOT NULL, role TEXT NOT NULL, host_task_name TEXT NOT NULL,
            dispatch_tool TEXT NOT NULL, state TEXT NOT NULL, record_digest TEXT,
            UNIQUE(attempt_id,ordinal))""")
        self.db.execute("""CREATE UNIQUE INDEX IF NOT EXISTS one_open_dispatch
            ON dispatch_intents(attempt_id) WHERE state='open'""")
        self.db.execute("""CREATE TABLE IF NOT EXISTS turn_dispatches(
            attempt_id TEXT NOT NULL, ordinal INTEGER NOT NULL, dispatch_id TEXT UNIQUE NOT NULL REFERENCES dispatch_intents(id),
            record_body TEXT NOT NULL, PRIMARY KEY(attempt_id,ordinal))""")
        self.db.execute("""CREATE TABLE IF NOT EXISTS native_receipts(
            root_thread_id TEXT NOT NULL, native_receipt_id TEXT NOT NULL, attempt_id TEXT NOT NULL REFERENCES attempts(id),
            ordinal INTEGER NOT NULL, dispatch_id TEXT, record_digest TEXT NOT NULL,
            PRIMARY KEY(root_thread_id,native_receipt_id))""")
        for name in ("turn_dispatches", "native_receipts"):
            for action in ("UPDATE", "DELETE"):
                self.db.execute(f"CREATE TRIGGER IF NOT EXISTS immutable_{name}_{action.lower()} BEFORE {action} ON {name} BEGIN SELECT RAISE(ABORT, 'immutable dispatch receipt'); END")
        self.db.execute("""CREATE TRIGGER IF NOT EXISTS immutable_dispatch_binding BEFORE UPDATE OF
            id,attempt_id,ordinal,root_thread_id,role,host_task_name,dispatch_tool ON dispatch_intents
            BEGIN SELECT RAISE(ABORT, 'immutable dispatch binding'); END""")
        for row in self.db.execute("""SELECT t.*,a.host_root_id FROM attempt_turns t JOIN attempts a ON a.id=t.attempt_id
            LEFT JOIN turn_dispatches d ON d.attempt_id=t.attempt_id AND d.ordinal=t.ordinal WHERE d.dispatch_id IS NULL""").fetchall():
            root = row["host_root_id"] or self._run()["config"]["root_thread_id"]
            for native_id in self._native_ids(json.loads(row["host_receipt"])):
                old = self.db.execute("SELECT * FROM native_receipts WHERE root_thread_id=? AND native_receipt_id=?", (root, native_id)).fetchone()
                if old and (old["attempt_id"], old["ordinal"], old["record_digest"]) != (row["attempt_id"], row["ordinal"], row["receipt_digest"]):
                    raise ForeignAttemptError("Ambiguous historical native receipt identity")
                self.db.execute("INSERT OR IGNORE INTO native_receipts VALUES(?,?,?,?,?,?)", (root, native_id, row["attempt_id"], row["ordinal"], None, row["receipt_digest"]))

    def prepare_dispatch(self, attempt_id: str, tool: str) -> dict[str, Any]:
        with self.transaction():
            attempt = self._writable_attempt(attempt_id)
            if not isinstance(tool, str) or not tool.strip():
                raise EnvironmentError("Dispatch requires the actual native business-call tool")
            self._ensure_dispatch_storage()
            if self.db.execute("SELECT 1 FROM dispatch_intents WHERE attempt_id=? AND state='open'", (attempt_id,)).fetchone():
                raise ForeignAttemptError("An open dispatch must be collected or stopped before another call")
            ordinal = self.db.execute("SELECT COUNT(*)+1 FROM dispatch_intents WHERE attempt_id=?", (attempt_id,)).fetchone()[0]
            limit = 3 if attempt["context"]["agent_role"] == "QA" else 2
            if ordinal > limit:
                self.db.execute("UPDATE attempts SET state='stop_required',error_class='technical',error_message='Role turn limit exceeded' WHERE id=?", (attempt_id,))
                self.db.execute("UPDATE run SET status='recovery_required',reason='Role turn limit exceeded'")
                return {"status": "stop_required", "reason": "turn_limit", "limit": limit}
            dispatch_id = "dispatch-" + uuid.uuid4().hex
            self.db.execute("INSERT INTO dispatch_intents VALUES(?,?,?,?,?,?,?,'open',NULL)", (dispatch_id, attempt_id, ordinal, attempt["host_root_id"], attempt["context"]["agent_role"], attempt["host_task_name"], tool))
            return {"status": "prepared", "dispatch_intent_id": dispatch_id, "attempt_id": attempt_id,
                    "ordinal": ordinal, "limit": limit, "tool": tool}

    def record_turn(self, attempt_id: str, dispatch_intent_id: str, message: dict[str, Any],
                    tool: str, host_receipt: Any, collection_tool: str | None = None,
                    async_notification: Any = None, native_receipt_id: str | None = None) -> dict[str, Any]:
        with self.transaction():
            attempt = self._writable_attempt(attempt_id)
            if not isinstance(message, dict) or message.get("attempt_id") != attempt_id:
                raise ForeignAttemptError("Native message belongs to a different or missing attempt")
            if message.get("schema_version") != "2":
                raise ForeignAttemptError("New native turns require schema_version 2")
            if not host_receipt and not async_notification:
                raise EnvironmentError("Preserve the native result or visible async notification")
            if collection_tool is not None and (not isinstance(collection_tool, str) or not collection_tool.strip()):
                raise EnvironmentError("Invalid collection tool")
            self._ensure_dispatch_storage()
            intent = self.db.execute("SELECT * FROM dispatch_intents WHERE id=?", (dispatch_intent_id,)).fetchone()
            if intent is None or intent["attempt_id"] != attempt_id or intent["dispatch_tool"] != tool:
                raise ForeignAttemptError("Dispatch intent does not identify this attempt and business call")
            body = {"message": message, "tool": tool, "host_receipt": host_receipt,
                    "collection_tool": collection_tool, "async_notification": async_notification,
                    "native_receipt_id": native_receipt_id}
            fingerprint = digest(encoded(body).encode("utf-8"))
            if intent["state"] == "consumed":
                if intent["record_digest"] == fingerprint:
                    return {"status": "duplicate", "ordinal": intent["ordinal"], "dispatch_intent_id": dispatch_intent_id}
                raise ForeignAttemptError("Conflicting receipt for a consumed dispatch")
            native_ids = self._native_ids(host_receipt) | self._native_ids(async_notification)
            if native_receipt_id is not None:
                if not isinstance(native_receipt_id, str) or not native_receipt_id.strip():
                    raise EnvironmentError("A native receipt ID must be an actual nonempty host identity")
                native_ids.add(native_receipt_id)
            for native_id in native_ids:
                if self.db.execute("SELECT 1 FROM native_receipts WHERE root_thread_id=? AND native_receipt_id=?", (attempt["host_root_id"], native_id)).fetchone():
                    raise ForeignAttemptError("Native receipt is already assigned to another dispatch")
            phase = message.get("phase", "proposal")
            if phase not in {"outputs_ready", "source_ready", "tests_ready", "proposal"}:
                raise EnvironmentError("Unknown preparation phase")
            if phase == "tests_ready" and attempt["context"]["agent_role"] != "QA":
                raise EnvironmentError("Only QA prepares test execution artifacts")
            if phase == "source_ready" and attempt["context"]["agent_role"] != "Engineer":
                raise EnvironmentError("Only Engineer prepares a source checkpoint")
            ordinal = intent["ordinal"]
            self.db.execute("INSERT INTO attempt_turns VALUES(?,?,?,?,?,?,?)", (attempt_id, ordinal, phase, encoded(message), tool, encoded(host_receipt), fingerprint))
            self.db.execute("INSERT INTO turn_dispatches VALUES(?,?,?,?)", (attempt_id, ordinal, dispatch_intent_id, encoded(body)))
            for native_id in native_ids:
                self.db.execute("INSERT INTO native_receipts VALUES(?,?,?,?,?,?)", (attempt["host_root_id"], native_id, attempt_id, ordinal, dispatch_intent_id, fingerprint))
            self.db.execute("UPDATE dispatch_intents SET state='consumed',record_digest=? WHERE id=?", (fingerprint, dispatch_intent_id))
            return {"status": "recorded", "ordinal": ordinal, "phase": phase, "dispatch_intent_id": dispatch_intent_id}

    def _remember_host(self, root_thread_id: str, canonical_task_name: str, role: str) -> None:
        previous = self.db.execute("SELECT role,retired_evidence FROM host_history WHERE host_root_id=? AND host_task_name=?", (root_thread_id, canonical_task_name)).fetchone()
        if previous is not None and previous[0] != role:
            raise EnvironmentError("Historical host identity cannot be reassigned to another role")
        if previous is not None and previous["retired_evidence"] is not None:
            raise EnvironmentError("Retired host identity cannot be reused")
        self.db.execute("INSERT OR IGNORE INTO host_history(host_root_id,host_task_name,role) VALUES(?,?,?)", (root_thread_id, canonical_task_name, role))

    def retire_role(self, role: str, evidence: dict[str, Any]) -> dict[str, Any]:
        with self.transaction():
            active = self.db.execute("SELECT * FROM role_agents WHERE role=?", (role,)).fetchone()
            if active is None:
                raise EnvironmentError("Role has no active host handle")
            if any(json.loads(row[0])["agent_role"] == role for row in self.db.execute("SELECT context FROM attempts WHERE state IN ('claimed','running','stop_required')")):
                raise EnvironmentError("Cannot retire a role with an uncertain active attempt")
            required = {"tool", "result", "root_thread_id", "canonical_task_name", "outcome"}
            if set(evidence) != required or not evidence["tool"] or not evidence["result"] or evidence["root_thread_id"] != active["host_root_id"] or evidence["canonical_task_name"] != active["host_task_name"] or evidence["outcome"] not in {"stopped", "isolated", "unavailable"}:
                raise EnvironmentError("Retirement requires host terminal or unavailable-handle evidence")
            self.db.execute("UPDATE host_history SET retired_evidence=? WHERE host_root_id=? AND host_task_name=?", (encoded(evidence), active["host_root_id"], active["host_task_name"]))
            self.db.execute("DELETE FROM role_agents WHERE role=?", (role,))
            return {"role": role, "status": "retired"}

    def _writable_attempt(self, attempt_id: str) -> dict[str, Any]:
        attempt = self._attempt(attempt_id)
        if attempt["state"] != "running" or self._run()["status"] != "active" or not self._holds_lease(attempt_id):
            raise ForeignAttemptError("Attempt is not the active workspace lease holder")
        self._require_v2(attempt)
        return attempt

    def _store_artifact(self, artifact_id: str, owner: str, data: bytes, attempt_id: str | None,
                        inputs: list[dict[str, Any]], metadata: dict[str, Any]) -> dict[str, Any]:
        identifier(artifact_id)
        version = self.db.execute("SELECT COALESCE(MAX(version),0)+1 FROM artifact_versions WHERE artifact_id=?", (artifact_id,)).fetchone()[0]
        relative_path = f"artifacts/{quote(artifact_id, safe='')}/v{version}.bin"
        path = self.root / relative_path
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        self.db.execute("INSERT INTO artifact_versions(artifact_id,version,owner,path,sha256,attempt_id,inputs,metadata) VALUES(?,?,?,?,?,?,?,?)",
                        (artifact_id, version, owner, relative_path, digest(data), attempt_id, encoded(inputs), encoded(metadata)))
        return self._reference(self._artifact(artifact_id, version), True)

    def stage(self, attempt_id: str, artifact_id: str, source_path: str) -> dict[str, Any]:
        with self.transaction():
            attempt = self._writable_attempt(attempt_id)
            output = self.root / "attempts" / attempt_id / "output"
            source = Path(source_path).resolve()
            if not output.resolve().is_relative_to(self.root.resolve()) or not source.is_file() or not source.is_relative_to(output.resolve()):
                raise EnvironmentError("Role artifacts must come from this attempt output directory")
            if artifact_id == "code":
                raise EnvironmentError("Code must use stage_source for a complete snapshot")
            role = attempt["context"]["agent_role"]
            work = attempt["context"]["work_item_id"]
            allowed = {key for key, owner in PLANNING.items() if owner == role}
            if role == "QA": allowed = {f"tests:{work}", f"test-report:{work}", f"test-proposal:{work}"}
            if role == "Reviewer": allowed = {f"review:{work}"}
            if artifact_id not in allowed:
                raise EnvironmentError("Artifact is outside role ownership")
            upstream = {"ProductManager": set(), "Architect": {"prd"}, "ProjectManager": {"prd", "architecture", "original-plan"}}
            inputs = [ref for ref in attempt["context"]["input_versions"]
                      if ref["artifact_id"] in upstream[role]] if role in upstream else [
                          ref for ref in attempt["context"]["input_versions"] if ref["artifact_id"] != artifact_id]
            return self._store_artifact(artifact_id, role, source.read_bytes(), attempt_id, inputs, {})

    def _source_snapshot(self, attempt_id: str | None) -> dict[str, Any]:
        run = self._run()
        manifest = self._manifest()
        files = {}
        for name, sha in manifest.items():
            if not inside(name, run["config"]["source_scope"]):
                continue
            blob = self.root / "artifacts/blobs" / sha
            blob.parent.mkdir(parents=True, exist_ok=True)
            data = (self.workspace / name).read_bytes()
            if digest(data) != sha:
                raise EnvironmentError("Source changed while snapshotting")
            if not blob.exists():
                with blob.open("xb") as stream:
                    stream.write(data)
                    stream.flush()
                    os.fsync(stream.fileno())
            elif digest(blob.read_bytes()) != sha:
                raise EnvironmentError("Existing source blob is corrupt")
            files[name] = {"sha256": sha, "blob": blob.relative_to(self.root).as_posix()}
        last = self.db.execute("SELECT MAX(version) FROM artifact_versions WHERE artifact_id='code' AND committed=1").fetchone()[0]
        parent = self._artifact("code", last) if last else None
        metadata = {"files": files, "deleted": sorted(set(parent["metadata"]["files"] if parent else {}) - set(files)),
                    "parent_source": self._reference(parent) if parent else None}
        planning_inputs = [ref for ref in self._refs() if ref["artifact_id"] in PLANNING]
        return self._store_artifact("code", "Engineer", encoded(metadata).encode("utf-8"), attempt_id, planning_inputs, metadata)

    def stage_source(self, attempt_id: str) -> dict[str, Any]:
        with self.transaction():
            attempt = self._writable_attempt(attempt_id)
            if attempt["context"]["agent_role"] != "Engineer":
                raise EnvironmentError("Only Engineer creates code checkpoints")
            self._check_scope(attempt)
            return self._source_snapshot(attempt_id)

    def _task_scope(self, work_item_id: str) -> list[str]:
        if work_item_id == "run-final":
            return sorted({scope for row in self.db.execute("SELECT definition FROM work_items") for scope in json.loads(row[0])["scope"]})
        row = self.db.execute("SELECT definition FROM work_items WHERE id=?", (work_item_id,)).fetchone()
        if row is None:
            raise EnvironmentError("No authorized implementation task")
        return json.loads(row[0])["scope"]

    def _check_scope(self, attempt: dict[str, Any]) -> None:
        current = self._manifest()
        baseline = attempt["baseline"]
        changed = {name for name in set(current) | set(baseline) if current.get(name) != baseline.get(name)}
        role = attempt["context"]["agent_role"]
        if role != "Engineer" and changed:
            raise EnvironmentError("Readonly role changed the source collection")
        if role == "Engineer":
            task_scope = self._task_scope(attempt["context"]["work_item_id"])
            authorized = self._run()["config"]["source_scope"]
            if any(not inside(name, task_scope) or not inside(name, authorized) for name in changed):
                raise EnvironmentError("Engineer changed a path outside its task scope")

    def _verify_source(self, artifact: dict[str, Any]) -> None:
        current = {name: sha for name, sha in self._manifest().items() if inside(name, self._run()["config"]["source_scope"])}
        expected = {name: item["sha256"] for name, item in artifact["metadata"]["files"].items()}
        if current != expected:
            raise EnvironmentError("Current source collection differs from tested checkpoint")

    def _invalidate(self, artifact_id: str, version: int) -> None:
        queue = [(artifact_id, version)]
        seen = set()
        while queue:
            key = queue.pop()
            if key in seen:
                continue
            seen.add(key)
            self.db.execute("UPDATE artifact_versions SET valid=0 WHERE artifact_id=? AND version=?", key)
            for row in self.db.execute("SELECT artifact_id,version,inputs FROM artifact_versions WHERE committed=1 AND valid=1").fetchall():
                if any((ref["artifact_id"], ref["version"]) == key for ref in json.loads(row["inputs"])):
                    queue.append((row["artifact_id"], row["version"]))
        for row in self.db.execute("SELECT id,inputs FROM deliveries WHERE state='pending'").fetchall():
            if any((ref["artifact_id"], ref["version"]) in seen for ref in json.loads(row["inputs"])):
                self.db.execute("UPDATE deliveries SET state='cancelled' WHERE id=?", (row["id"],))
        if artifact_id in PLANNING:
            self.db.execute("UPDATE run SET plan_event=NULL")
            self.db.execute("UPDATE work_items SET state='pending',delivered_source=NULL")

    def _commit_artifacts(self, refs: list[dict[str, Any]], attempt: dict[str, Any]) -> None:
        for ref in refs:
            artifact = self._artifact(ref["artifact_id"], ref["version"])
            if artifact["attempt_id"] != attempt["id"] or artifact["committed"] or self._reference(artifact, True) != ref:
                raise EnvironmentError("Artifact was not staged by this attempt")
            self._check_file(artifact)
            old = self._latest(ref["artifact_id"])
            if old:
                self._invalidate(old["artifact_id"], old["version"])
            self.db.execute("UPDATE artifact_versions SET committed=1 WHERE artifact_id=? AND version=?", (ref["artifact_id"], ref["version"]))

    def _validate_tasks(self, tasks: list[dict[str, Any]], requirements: list[str]) -> None:
        protocol.validate_tasks(tasks)
        coverage = set()
        scope = self._run()["config"]["source_scope"]
        for task in tasks:
            if task["work_item_id"] in {"run-final", "plan-main"}:
                raise EnvironmentError("Reserved work item ID")
            coverage.update(task["requirement_ids"])
            for name in task["scope"] + task["expected_outputs"]:
                value = relative(name)
                if not inside(value, scope):
                    raise EnvironmentError("Task path is outside run source scope")
            if any(not inside(name, task["scope"]) for name in task["expected_outputs"]):
                raise EnvironmentError("Expected output is outside task scope")
        if coverage != set(requirements):
            raise EnvironmentError("Task requirements do not cover the complete PRD")

    def _rejection(self, event: dict[str, Any]) -> bool:
        owner = REJECTION_OWNER[event["publish_event"]]
        work = "plan-main" if owner in PLANNING.values() else event["work_item_id"]
        targets = set()
        for fix in event["payload"]["target_fix_instructions"]:
            ref = next(ref for ref in event["input_versions"] if ref["artifact_id"] == fix["artifact_id"])
            artifact = self._artifact(ref["artifact_id"], ref["version"])
            if artifact["owner"] != owner:
                raise EnvironmentError("Rejection event does not match target artifact ownership")
            issue_key = encoded([work, owner, artifact["artifact_id"]])
            for prior in self.db.execute("SELECT issue_key,aliases FROM issues WHERE owner=? AND artifact_id=?", (owner, artifact["artifact_id"])):
                if event["issue_id"] in json.loads(prior["aliases"]):
                    issue_key = prior["issue_key"]
                    break
            if issue_key in targets:
                continue
            targets.add(issue_key)
            row = self.db.execute("SELECT * FROM issues WHERE issue_key=?", (issue_key,)).fetchone()
            aliases = set(json.loads(row["aliases"])) if row else set()
            aliases.add(event["issue_id"])
            count = row["rejection_count"] + 1 if row else 1
            self.db.execute("INSERT INTO issues VALUES(?,?,?,?,?,?,?) ON CONFLICT(issue_key) DO UPDATE SET rejection_count=excluded.rejection_count,status='open',aliases=excluded.aliases",
                            (issue_key, work, owner, artifact["artifact_id"], count, "open", encoded(sorted(aliases))))
        self.db.execute("UPDATE deliveries SET state='cancelled' WHERE state='pending'")
        if owner in {"ProductManager", "Architect", "ProjectManager"}:
            self.db.execute("UPDATE run SET plan_event=NULL")
            self.db.execute("UPDATE work_items SET state='pending',delivered_source=NULL")
        if any(row[0] >= 3 for row in self.db.execute("SELECT rejection_count FROM issues WHERE status='open'")):
            self._append(event, route=False)
            self._pause("business_rejection_limit", "Third rejection requires human intervention", event)
            return True
        if self._run()["mode"] == "generate" and owner in {"ProductManager", "Architect"}:
            self._append(event, route=False)
            self._pause("scope_change", "Generate requires human authorization to change product or architecture", event)
            return True
        if owner == "Engineer":
            self.db.execute("UPDATE work_items SET state='pending',delivered_source=NULL WHERE id=?", (work,))
        return False

    def _pause(self, category: str, message: str, cause: dict[str, Any] | None = None) -> None:
        self.db.execute("UPDATE run SET status='paused',reason=?", (category + ": " + message,))
        self._control("HUMAN_INTERVENTION_NEEDED", cause["work_item_id"] if cause else "run-final", cause, message, route=False)

    def _release(self, attempt_id: str) -> None:
        self.db.execute("DELETE FROM workspace_state.writer_lease WHERE workspace=? AND run_id=? AND attempt_id=?", (str(self.workspace), self.run_id, attempt_id))

    def submit(self, attempt_id: str, proposal: dict[str, Any]) -> dict[str, Any]:
        try:
            with self.transaction():
                attempt = self._attempt(attempt_id)
                if attempt["state"] == "completed":
                    result_digest = digest(encoded(proposal).encode("utf-8"))
                    if attempt["result_digest"] != result_digest:
                        raise ForeignAttemptError("Conflicting result for completed attempt")
                    return {"status": "duplicate", "result": json.loads(attempt["result"])}
                attempt = self._writable_attempt(attempt_id)
                if not isinstance(proposal, dict) or proposal.get("attempt_id") != attempt_id:
                    raise ForeignAttemptError("Proposal belongs to a different or missing attempt")
                dispatch_storage = self.db.execute("SELECT 1 FROM sqlite_master WHERE name='dispatch_intents'").fetchone()
                if dispatch_storage and self.db.execute("SELECT 1 FROM dispatch_intents WHERE attempt_id=? AND state='open'", (attempt_id,)).fetchone():
                    raise ForeignAttemptError("Cannot submit while a native dispatch is uncollected")
                result_digest = digest(encoded(proposal).encode("utf-8"))
                turn = self.db.execute("SELECT phase,message FROM attempt_turns WHERE attempt_id=? ORDER BY ordinal DESC LIMIT 1", (attempt_id,)).fetchone()
                if turn is None or turn["phase"] != "proposal" or json.loads(turn["message"]) != proposal:
                    raise EnvironmentError("Submission must match the last recorded native role proposal")
                self._validate_inputs(attempt["context"]["input_versions"])
                self._check_scope(attempt)
                context = dict(attempt["context"])
                context["input_versions"] = tuple(context["input_versions"])
                context["requirement_ids"] = tuple(context["requirement_ids"])
                event = protocol.prepare_event(proposal, protocol.AttemptContext(**context), "evt-" + uuid.uuid4().hex)
                if event:
                    self._validate_role_result(event, attempt)
                    self._commit_artifacts(event["payload"]["artifact_refs"], attempt)
                    stopped_routing = self._rejection(event) if event["think_decision"] == "REJECT" else False
                    if not stopped_routing:
                        self._append(event)
                    self._advance(event)
                self.db.execute("UPDATE attempts SET state='completed',result_digest=?,result=? WHERE id=?", (result_digest, encoded(event), attempt_id))
                self.db.execute("UPDATE deliveries SET state='completed' WHERE id=?", (attempt["delivery_id"],))
                self._release(attempt_id)
                if self._run()["status"] == "active":
                    self._settle(event)
                return {"status": "submitted", "event": event, "run_status": self._run()["status"]}
        except ForeignAttemptError:
            raise
        except (protocol.ProtocolError, EnvironmentError, sqlite3.IntegrityError, ValueError, TypeError, KeyError, OSError) as exc:
            attempt = self._attempt(attempt_id)
            if attempt["state"] == "running" and self._run()["status"] == "active" and self._holds_lease(attempt_id):
                with self.transaction():
                    self.db.execute("UPDATE attempts SET state='stop_required',error_class='protocol',error_message=? WHERE id=?", (str(exc), attempt_id))
                    self.db.execute("UPDATE run SET status='failed',reason=?", ("protocol: " + str(exc),))
                    self._control("RUN_FAILED", attempt["context"]["work_item_id"], summary=str(exc), route=False)
            raise EnvironmentError(str(exc)) from exc

    def _validate_role_result(self, event: dict[str, Any], attempt: dict[str, Any]) -> None:
        name = event["publish_event"]
        refs = event["payload"]["artifact_refs"]
        ids = {ref["artifact_id"] for ref in refs}
        required = {"PRD_READY": {"prd"}, "ARCH_READY": {"architecture"}, "PLAN_READY": {"plan"},
                    "CODE_READY": {"code"}, "PLAN_VALIDATED": {"review:plan-main"},
                    "TEST_PASSED": {"tests:" + event["work_item_id"], "test-report:" + event["work_item_id"]},
                    "REVIEW_PASSED": {"review:" + event["work_item_id"]},
                    "REVIEW_FINDINGS_RECORDED": {"review:" + event["work_item_id"]}}
        if name in required and ids != required[name]:
            raise EnvironmentError("Event artifact collection does not match role output contract")
        if name == "PLAN_READY":
            requirements = event["payload"]["content"]["requirement_ids"] if attempt["context"]["import_only"] else self._run()["requirements"]
            self._validate_tasks(event["payload"]["content"]["tasks"], requirements)
        if name == "CODE_READY":
            code = self._artifact("code", refs[0]["version"])
            self._verify_source(code)
            work = event["work_item_id"]
            if work != "run-final":
                definition = json.loads(self.db.execute("SELECT definition FROM work_items WHERE id=?", (work,)).fetchone()[0])
                if any(not (self.workspace / path).exists() for path in definition["expected_outputs"]):
                    raise EnvironmentError("Required task output does not exist")
        if name in {"TEST_PASSED", "REVIEW_PASSED", "REVIEW_FINDINGS_RECORDED"}:
            code_ref = next((ref for ref in event["input_versions"] if ref["artifact_id"] == "code"), None)
            if code_ref is None:
                raise EnvironmentError("Test and review results require the code checkpoint")
            self._verify_source(self._artifact("code", code_ref["version"]))
        if name == "TEST_PASSED":
            report_ref = next(ref for ref in refs if ref["artifact_id"].startswith("test-report:"))
            report = json.loads((self.root / report_ref["path"]).read_text(encoding="utf-8"))
            acceptance = self._acceptance(event["work_item_id"])
            if not isinstance(report, dict) or set(report) != {"source", "tests", "acceptance", "passed", "skipped", "blocked", "executions"} or report["passed"] is not True or report["skipped"] or report["blocked"] or report["acceptance"] != acceptance:
                raise EnvironmentError("Test report is incomplete or contains skipped/blocked acceptance")
            executions = report["executions"]
            if not isinstance(executions, list) or not executions or any(not isinstance(item, dict) or set(item) != {"command", "exit_code", "output"} or not isinstance(item["command"], str) or not item["command"].strip() or type(item["exit_code"]) is not int or item["exit_code"] != 0 or not isinstance(item["output"], str) for item in executions):
                raise EnvironmentError("Test report requires successful execution evidence")
            code_ref = next(ref for ref in event["input_versions"] if ref["artifact_id"] == "code")
            tests_ref = next(ref for ref in refs if ref["artifact_id"].startswith("tests:"))
            if report["source"] != code_ref or report["tests"] != {key: tests_ref[key] for key in ("artifact_id", "version", "sha256")}:
                raise EnvironmentError("Test report is bound to different code or test artifacts")
        if name == "REVIEW_PASSED" and self._run()["mode"] != "review":
            cause = self._event(event["causation_id"])
            test = self._event(cause["causation_id"])
            if test["publish_event"] != "TEST_PASSED" or test["work_item_id"] != event["work_item_id"]:
                raise EnvironmentError("Review is missing matching test evidence")
        if name == "PLAN_VALIDATED":
            if set(PLANNING) - {ref["artifact_id"] for ref in event["input_versions"]}:
                raise EnvironmentError("Plan validation requires all three planning artifacts")
        if name in {"PLAN_VALIDATED", "REVIEW_PASSED", "REVIEW_FINDINGS_RECORDED"}:
            report = json.loads((self.root / refs[0]["path"]).read_text(encoding="utf-8"))
            expected_acceptance = [] if name == "PLAN_VALIDATED" else self._acceptance(event["work_item_id"])
            if not isinstance(report, dict) or set(report) != {"input_versions", "acceptance", "passed", "findings"} or report["input_versions"] != event["input_versions"] or report["acceptance"] != expected_acceptance or not isinstance(report["findings"], list) or type(report["passed"]) is not bool:
                raise EnvironmentError("Review report is not bound to the complete input and acceptance set")
            if name in {"PLAN_VALIDATED", "REVIEW_PASSED"} and (not report["passed"] or report["findings"]):
                raise EnvironmentError("Passing review cannot contain unresolved findings")
            if name == "REVIEW_FINDINGS_RECORDED" and (report["passed"] or not report["findings"]):
                raise EnvironmentError("Findings review must record its findings")
        if name in {"TEST_PASSED", "REVIEW_PASSED"} and event["work_item_id"] == "run-final" and self._run()["mode"] != "review":
            if not self._run()["plan_event"] or self.db.execute("SELECT 1 FROM work_items WHERE state!='delivered'").fetchone():
                raise EnvironmentError("Final gate requires all current-plan tasks delivered")
            if self.db.execute("SELECT 1 FROM issues WHERE status='open' AND owner!='Engineer'").fetchone():
                raise EnvironmentError("Final gate cannot override unresolved planning issues")

    def _acceptance(self, work: str) -> list[dict[str, str]]:
        rows = self.db.execute("SELECT id,definition FROM work_items ORDER BY id").fetchall()
        return [{"work_item_id": row["id"], "acceptance": criterion} for row in rows if work == "run-final" or row["id"] == work for criterion in json.loads(row["definition"])["acceptance"]]

    def _advance(self, event: dict[str, Any]) -> None:
        name = event["publish_event"]
        if name == "PRD_READY":
            self.db.execute("UPDATE run SET requirements=?", (encoded(event["payload"]["content"]["requirement_ids"]),))
            # The next delivery must receive the newly established requirement set.
        elif name == "PLAN_READY":
            self.db.execute("UPDATE run SET requirements=?", (encoded(event["payload"]["content"]["requirement_ids"]),))
            plan_ref = next(ref for ref in event["payload"]["artifact_refs"] if ref["artifact_id"] == "plan")
            self.db.execute("DELETE FROM work_items")
            for task in event["payload"]["content"]["tasks"]:
                self.db.execute("INSERT INTO work_items(id,definition,plan_version,state) VALUES(?,?,?,'pending')",
                                (task["work_item_id"], encoded(task), plan_ref["version"]))
        elif name == "PLAN_VALIDATED":
            self.db.execute("UPDATE run SET plan_event=?", (event["event_id"],))
            self.db.execute("UPDATE issues SET status='resolved' WHERE owner IN ('ProductManager','Architect','ProjectManager')")
        elif name == "CODE_READY":
            self.db.execute("UPDATE run SET code_event=?", (event["event_id"],))
        elif name == "TEST_PASSED":
            self._control("REVIEW_REQUESTED", event["work_item_id"], event)
        elif name in {"REVIEW_PASSED", "REVIEW_FINDINGS_RECORDED"}:
            if self._run()["mode"] == "review" or event["work_item_id"] == "run-final":
                self.db.execute("UPDATE issues SET status='resolved'")
                self.db.execute("UPDATE run SET status='completed',reason=NULL")
                self._control("RUN_COMPLETED", event["work_item_id"], event, route=False)
            else:
                code = self._latest("code")
                self.db.execute("UPDATE work_items SET state='delivered',delivered_source=? WHERE id=?", (encoded(self._reference(code)), event["work_item_id"]))
                self.db.execute("UPDATE issues SET status='resolved' WHERE work_item_id=? AND owner='Engineer'", (event["work_item_id"],))
        elif name == "HUMAN_INTERVENTION_NEEDED":
            self.db.execute("UPDATE run SET status='paused',reason=?", (event["payload"]["summary"],))

    def _settle(self, cause: dict[str, Any] | None) -> None:
        run = self._run()
        if self.pending() or self.db.execute("SELECT 1 FROM attempts WHERE state IN ('claimed','running','stop_required')").fetchone():
            return
        if run["mode"] == "plan" and run["plan_event"]:
            self.db.execute("UPDATE run SET status='completed',reason=NULL")
            self._control("RUN_COMPLETED", "plan-main", self._event(run["plan_event"]), route=False)
            return
        if run["mode"] in {"generate", "boss"} and run["plan_event"]:
            delivered = {row[0] for row in self.db.execute("SELECT id FROM work_items WHERE state='delivered'")}
            for row in self.db.execute("SELECT * FROM work_items ORDER BY rowid"):
                task = json.loads(row["definition"])
                if row["state"] == "pending" and set(task["dependencies"]) <= delivered:
                    self._control("IMPLEMENTATION_REQUESTED", row["id"], self._event(run["plan_event"]))
                    self.db.execute("UPDATE work_items SET state='in_progress' WHERE id=?", (row["id"],))
                    return
            count = self.db.execute("SELECT COUNT(*) FROM work_items").fetchone()[0]
            if count and len(delivered) == count and run["code_event"]:
                self._deliver(run["code_event"], "QA", "run-final")
                if self.pending():
                    return
        self.db.execute("UPDATE run SET status='stalled',reason='No pending work but required evidence is incomplete'")

    def fail(self, attempt_id: str, error_class: str, message: str) -> dict[str, Any]:
        if error_class not in TECHNICAL_ERRORS:
            raise EnvironmentError("Unknown error classification")
        with self.transaction():
            attempt = self._attempt(attempt_id)
            if self._run()["status"] in {"failed", "completed"} or attempt["error_class"] in {"protocol", "corruption"}:
                raise EnvironmentError("Terminal failure cannot be reclassified")
            if attempt["error_class"] and attempt["error_class"] != "technical" and attempt["error_class"] != error_class:
                raise EnvironmentError("Host refusal cannot be downgraded or reclassified")
            if attempt["state"] not in {"claimed", "running", "stop_required"}:
                raise EnvironmentError("Attempt is not active")
            self.db.execute("UPDATE attempts SET state='stop_required',error_class=?,error_message=? WHERE id=?", (error_class, message, attempt_id))
            self.db.execute("UPDATE run SET status='recovery_required',reason=?", (error_class + ": " + message,))
            return {"status": "stop_required", "attempt_id": attempt_id}

    def confirm_stopped(self, attempt_id: str, evidence: dict[str, Any]) -> dict[str, Any]:
        with self.transaction():
            attempt = self._attempt(attempt_id)
            terminal_failure = self._run()["status"] == "failed"
            if attempt["state"] not in {"claimed", "running", "stop_required"}:
                raise EnvironmentError("Attempt is not awaiting stop confirmation")
            if set(evidence) != {"tool", "result", "root_thread_id", "canonical_task_name", "outcome", "attempt_id"} or evidence["attempt_id"] != attempt_id or not evidence["tool"] or not evidence["result"] or evidence["root_thread_id"] != self._run()["config"]["root_thread_id"] or evidence["outcome"] not in {"stopped", "isolated", "not_started"}:
                raise EnvironmentError("Host stop/isolation evidence is required")
            if attempt["host_task_name"] and (evidence["canonical_task_name"] != attempt["host_task_name"] or evidence["outcome"] == "not_started"):
                raise EnvironmentError("Stop evidence does not identify the bound host")
            if not attempt["host_task_name"] and evidence["outcome"] != "not_started":
                if evidence["canonical_task_name"] != attempt["expected_task_name"]:
                    raise EnvironmentError("Unbound stop evidence does not match the recorded spawn intent")
                self._remember_host(evidence["root_thread_id"], evidence["canonical_task_name"], attempt["context"]["agent_role"])
            if evidence["outcome"] == "not_started" and evidence["canonical_task_name"] is not None:
                raise EnvironmentError("not_started evidence must prove no host was created")
            try:
                self._check_scope(attempt)
            except EnvironmentError:
                terminal_failure = True
                self.db.execute("UPDATE run SET status='failed',reason='Source scope violation during interrupted attempt'")
            error = attempt["error_class"] or "technical"
            self.db.execute("UPDATE attempts SET state='stopped',stopped_evidence=? WHERE id=?", (encoded(evidence), attempt_id))
            self._release(attempt_id)
            self.db.execute("UPDATE deliveries SET technical_failures=technical_failures+1 WHERE id=?", (attempt["delivery_id"],))
            count = self.db.execute("SELECT technical_failures FROM deliveries WHERE id=?", (attempt["delivery_id"],)).fetchone()[0]
            if terminal_failure or error in {"protocol", "corruption"}:
                if terminal_failure:
                    self.db.execute("UPDATE run SET status='failed'")
                else:
                    self.db.execute("UPDATE run SET status='failed',reason=?", (error,))
                self.db.execute("UPDATE deliveries SET state='failed' WHERE id=?", (attempt["delivery_id"],))
            elif error != "technical" or count >= 3:
                self.db.execute("UPDATE deliveries SET state='failed' WHERE id=?", (attempt["delivery_id"],))
                self._pause(error if error != "technical" else "technical_retry_limit", attempt["error_message"] or "Technical retry limit")
            else:
                self.db.execute("UPDATE deliveries SET state='pending' WHERE id=?", (attempt["delivery_id"],))
                self.db.execute("UPDATE run SET status='active',reason=NULL")
            return self.status()

    def _ensure_resume_audit(self) -> None:
        """Add recovery audit storage transactionally, including to existing runs."""
        self.db.execute("""CREATE TABLE IF NOT EXISTS host_pause_resumptions(
            request_id TEXT PRIMARY KEY, attempt_id TEXT UNIQUE NOT NULL REFERENCES attempts(id),
            delivery_id TEXT NOT NULL REFERENCES deliveries(id), event_id TEXT UNIQUE NOT NULL REFERENCES events(id),
            request_digest TEXT NOT NULL, request_body TEXT NOT NULL)""")
        self.db.execute("""CREATE TRIGGER IF NOT EXISTS immutable_resume_update
            BEFORE UPDATE ON host_pause_resumptions BEGIN SELECT RAISE(ABORT, 'immutable resume audit'); END""")
        self.db.execute("""CREATE TRIGGER IF NOT EXISTS immutable_resume_delete
            BEFORE DELETE ON host_pause_resumptions BEGIN SELECT RAISE(ABORT, 'immutable resume audit'); END""")

    def resume_host_pause(self, attempt_id: str, root_thread_id: str, request_id: str,
                          evidence: dict[str, Any]) -> dict[str, Any]:
        """Resume one confirmed host refusal without changing its history or caps."""
        identifier(request_id)
        request = {"attempt_id": attempt_id, "root_thread_id": root_thread_id,
                   "request_id": request_id, "evidence": evidence}
        request_digest = digest(encoded(request).encode("utf-8"))
        with self.transaction():
            run = self._run()
            if root_thread_id != run["config"]["root_thread_id"]:
                raise EnvironmentError("Host pause recovery must stay in the original root")
            self._ensure_resume_audit()
            prior = self.db.execute("SELECT * FROM host_pause_resumptions WHERE request_id=? OR attempt_id=?", (request_id, attempt_id)).fetchone()
            if prior:
                if prior["request_id"] != request_id or prior["request_digest"] != request_digest:
                    raise EnvironmentError("Conflicting host pause recovery request")
                return {"status": "duplicate", "request_id": request_id, "attempt_id": attempt_id,
                        "delivery_id": prior["delivery_id"], "event_id": prior["event_id"]}
            attempt = self._attempt(attempt_id)
            error = attempt["error_class"]
            latest = self.db.execute("SELECT id FROM attempts ORDER BY rowid DESC LIMIT 1").fetchone()
            if run["status"] != "paused" or attempt["state"] != "stopped" or error not in RESUMABLE_HOST_ERRORS or latest[0] != attempt_id:
                raise EnvironmentError("Only the latest confirmed host refusal may resume a paused run")
            message = attempt["error_message"] or "Technical retry limit"
            if run["reason"] != error + ": " + message:
                raise EnvironmentError("Current pause does not belong to the specified host error")
            pause_row = self.db.execute("SELECT id FROM events ORDER BY rowid DESC LIMIT 1").fetchone()
            pause = self._event(pause_row[0])
            if pause["publish_event"] != "HUMAN_INTERVENTION_NEEDED" or pause["agent_role"] != "Environment" or pause["causation_id"] is not None or pause["payload"]["summary"] != message:
                raise EnvironmentError("Missing current host-pause event")
            delivery = self.db.execute("SELECT * FROM deliveries WHERE id=?", (attempt["delivery_id"],)).fetchone()
            if delivery["state"] != "failed" or json.loads(delivery["inputs"]) != attempt["context"]["input_versions"]:
                raise EnvironmentError("Host recovery requires its unchanged failed delivery")
            if self.db.execute("SELECT 1 FROM attempts WHERE state IN ('claimed','running','stop_required')").fetchone() or self.db.execute("SELECT 1 FROM workspace_state.writer_lease WHERE workspace=?", (str(self.workspace),)).fetchone():
                raise EnvironmentError("An uncertain attempt or workspace writer prevents resumption")
            if delivery["technical_failures"] >= 3 or self.db.execute("SELECT COUNT(*) FROM attempts").fetchone()[0] >= run["config"]["max_attempts"] or self.db.execute("SELECT 1 FROM issues WHERE rejection_count>=3").fetchone():
                raise EnvironmentError("Recovery cannot bypass issue, retry, or attempt limits")
            try:
                stop = json.loads(attempt["stopped_evidence"])
            except (TypeError, ValueError) as exc:
                raise EnvironmentError("Valid stored host stop evidence is required") from exc
            stop_keys = {"attempt_id", "tool", "result", "root_thread_id", "canonical_task_name", "outcome"}
            if not isinstance(stop, dict) or set(stop) != stop_keys or stop["attempt_id"] != attempt_id or stop["root_thread_id"] != root_thread_id or not stop["tool"] or not stop["result"] or stop["outcome"] not in {"stopped", "isolated", "not_started"}:
                raise EnvironmentError("Stored host stop evidence is invalid")
            expected_host = attempt["host_task_name"] or attempt["expected_task_name"]
            if stop["outcome"] == "not_started":
                if attempt["host_task_name"] is not None or stop["canonical_task_name"] is not None:
                    raise EnvironmentError("Bound host cannot be treated as not started")
            elif stop["canonical_task_name"] != expected_host:
                raise EnvironmentError("Stored stop evidence identifies the wrong host")
            if not isinstance(evidence, dict) or set(evidence) != {"user_authorization", "host_authorization"}:
                raise EnvironmentError("User continuation and host retry evidence are required")
            user = evidence["user_authorization"]
            host = evidence["host_authorization"]
            if not isinstance(user, dict) or set(user) != {"source", "message"} or any(not isinstance(user[key], str) or not user[key].strip() for key in user):
                raise EnvironmentError("User continuation must retain its actual source and message")
            if not isinstance(host, dict) or set(host) != {"tool", "result", "outcome", "root_thread_id", "canonical_task_name"} or not isinstance(host["tool"], str) or not host["tool"].strip() or not isinstance(host["result"], (dict, str)) or not host["result"] or (isinstance(host["result"], str) and not host["result"].strip()) or host["outcome"] not in {"available", "retry_authorized"} or host["root_thread_id"] != root_thread_id:
                raise EnvironmentError("Host availability or retry authorization evidence is invalid")
            expected_receipt_host = None if stop["outcome"] == "not_started" else expected_host
            if host["canonical_task_name"] != expected_receipt_host:
                raise EnvironmentError("Host retry evidence does not identify the stopped execution")
            cause = self._event(delivery["event_id"])
            context = attempt["context"]
            if context["run_id"] != self.run_id or context["mode"] != run["mode"] or context["agent_role"] != delivery["subscriber"] or context["causation_id"] != delivery["event_id"] or context["triggered_by_event"] != cause["publish_event"]:
                raise EnvironmentError("Original delivery context has changed")
            self._validate_inputs(context["input_versions"])
            if self._manifest() != attempt["baseline"]:
                raise EnvironmentError("Source collection changed since the paused attempt")
            event = self._control("RUN_RESUMED", delivery["work_item_id"], pause, route=False,
                content={"requirement_ids": run["requirements"], "resume": {
                    "attempt_id": attempt_id, "delivery_id": delivery["id"],
                    "request_id": request_id, "evidence_sha256": request_digest}})
            self.db.execute("INSERT INTO host_pause_resumptions VALUES(?,?,?,?,?,?)",
                (request_id, attempt_id, delivery["id"], event["event_id"], request_digest, encoded(request)))
            self.db.execute("UPDATE deliveries SET state='pending' WHERE id=?", (delivery["id"],))
            self.db.execute("UPDATE run SET status='active',reason=NULL")
            return {"status": "resumed", "request_id": request_id, "attempt_id": attempt_id,
                    "delivery_id": delivery["id"], "event_id": event["event_id"]}

    def recover(self) -> dict[str, Any]:
        quarantined = []
        with self.transaction():
            try:
                for row in self.db.execute("SELECT artifact_id,version FROM artifact_versions WHERE committed=1"):
                    self._check_file(self._artifact(row[0], row[1]))
            except EnvironmentError as exc:
                self.db.execute("UPDATE run SET status='failed',reason=?", ("corruption: " + str(exc),))
                self.db.execute("UPDATE attempts SET state='stop_required',error_class='corruption',error_message=? WHERE state IN ('claimed','running','stop_required')", (str(exc),))
                self._control("RUN_FAILED", "run-final", summary=str(exc), route=False)
                return self.status()
            active = self.db.execute("SELECT id FROM attempts WHERE state IN ('claimed','running','stop_required')").fetchall()
            if active:
                self.db.execute("UPDATE attempts SET state='stop_required',error_class=COALESCE(error_class,'technical'),error_message=COALESCE(error_message,'Interrupted host attempt') WHERE state IN ('claimed','running','stop_required')")
                if self._run()["status"] not in {"failed", "completed"}:
                    self.db.execute("UPDATE run SET status='recovery_required',reason='Host stop or isolation confirmation required'")
            known = {row[0] for row in self.db.execute("SELECT path FROM artifact_versions")}
            known.update(item["blob"] for row in self.db.execute("SELECT metadata FROM artifact_versions WHERE artifact_id='code'") for item in json.loads(row[0]).get("files", {}).values())
            for path in (self.root / "artifacts").rglob("*"):
                if path.is_file() and path.relative_to(self.root).as_posix() not in known:
                    target = self.root / "quarantine" / uuid.uuid4().hex / path.name
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.move(str(path), str(target))
                    quarantined.append(str(target))
            if not active and self._run()["status"] == "active":
                self._settle(None)
        return {**self.status(), "quarantined": quarantined}

    def export(self, path: str) -> dict[str, Any]:
        target = Path(path).resolve()
        if not target.is_relative_to(self.root):
            raise EnvironmentError("Exports must stay in the run directory")
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("x", encoding="utf-8") as stream:
            for row in self.db.execute("SELECT body FROM events ORDER BY rowid"):
                stream.write(row[0] + "\n")
        return {"path": str(target), "events": self.db.execute("SELECT COUNT(*) FROM events").fetchone()[0]}

    def import_plan(self, paths: dict[str, str], requirement_ids: list[str] | None = None,
                    tasks: list[dict[str, Any]] | None = None) -> dict[str, Any]:
        with self.transaction():
            run = self._run()
            if run["mode"] != "generate" or run["status"] != "awaiting_plan":
                raise EnvironmentError("Only a new Generate run may import a plan")
            if set(paths) != set(PLANNING):
                self.db.execute("UPDATE run SET status='failed',reason='Missing planning documents'")
                self._control("RUN_FAILED", "plan-main", summary="Missing planning documents", route=False)
                return self.status()
            originals = {}
            for name, filename in paths.items():
                source = Path(filename).resolve()
                if not source.is_file() or not source.is_relative_to(self.workspace):
                    self.db.execute("UPDATE run SET status='failed',reason='Missing or out-of-workspace planning document'")
                    self._control("RUN_FAILED", "plan-main", summary="Missing or out-of-workspace planning document", route=False)
                    return self.status()
                originals[name] = source.read_bytes()
            if (tasks is None) != (requirement_ids is None):
                raise EnvironmentError("Import requires both tasks and requirement IDs, or neither")
            if requirement_ids is not None:
                if not requirement_ids:
                    raise EnvironmentError("Imported PRD requirement IDs must not be empty")
                protocol.validate_schema({"requirement_ids": requirement_ids}, {"type": "object", "required": ["requirement_ids"], "additionalProperties": False,
                    "properties": {"requirement_ids": protocol.SCHEMA["properties"]["payload"]["properties"]["content"]["properties"]["requirement_ids"]}})
                for item in tasks:
                    protocol.validate_schema(item, {**deepcopy(protocol.SCHEMA["$defs"]["task"]), "$defs": protocol.SCHEMA["$defs"]})
                self._validate_tasks(tasks, requirement_ids)
            refs = []
            for name in PLANNING:
                data = originals[name]
                artifact_id = "original-plan" if name == "plan" and tasks is None else name
                inputs = [ref for ref in self._refs() if ref["artifact_id"] in ("prd", "architecture")]
                ref = self._store_artifact(artifact_id, PLANNING[name], data, None, inputs, {"imported_original": True})
                self.db.execute("UPDATE artifact_versions SET committed=1 WHERE artifact_id=? AND version=?", (artifact_id, ref["version"]))
                refs.append(ref)
            config = run["config"]
            config["import_only"] = tasks is None
            self.db.execute("UPDATE run SET status='active',reason=NULL,config=?,requirements=?", (encoded(config), encoded(requirement_ids or [])))
            if tasks is None:
                self._control("PLAN_IMPORT_REQUESTED", "plan-main", summary="Extract manifest from immutable original planning documents", refs=refs)
            else:
                event = self._control("PLAN_READY", "plan-main", content={"requirement_ids": requirement_ids, "tasks": tasks}, refs=refs)
                self._advance(event)
            return self.status()

    def start_review(self, requirement_ids: list[str], scope_description: str) -> dict[str, Any]:
        with self.transaction():
            run = self._run()
            if run["mode"] != "review" or run["status"] != "awaiting_review" or not scope_description.strip() or not requirement_ids:
                raise EnvironmentError("Review requires an explicit scope and a new Review run")
            protocol.validate_schema({"requirement_ids": requirement_ids}, {"type": "object", "additionalProperties": False, "required": ["requirement_ids"],
                "properties": {"requirement_ids": protocol.SCHEMA["properties"]["payload"]["properties"]["content"]["properties"]["requirement_ids"]}})
            self.db.execute("UPDATE run SET requirements=?,status='active',reason=NULL", (encoded(requirement_ids),))
            ref = self._source_snapshot(None)
            self.db.execute("UPDATE artifact_versions SET committed=1 WHERE artifact_id='code' AND version=?", (ref["version"],))
            self._control("REVIEW_REQUESTED", "run-final", summary=scope_description)
            return self.status()


def dispatch(request: dict[str, Any]) -> dict[str, Any] | list[Any]:
    request = dict(request)
    operation = request.pop("operation")
    workspace = request.pop("workspace")
    run_id = request.pop("run_id")
    if operation == "init":
        env = Environment.create(workspace, run_id, **request)
        try:
            return env.status()
        finally:
            env.close()
    allowed = {"status", "pending", "claim", "bind", "stage", "stage_source", "submit", "fail", "confirm_stopped", "recover", "export", "import_plan", "start_review", "retire_role", "inspect_attempt", "prepare_dispatch", "record_turn", "resume_host_pause"}
    if operation not in allowed:
        raise EnvironmentError("Unknown environment operation")
    env = Environment(workspace, run_id)
    try:
        return getattr(env, operation)(**request)
    finally:
        env.close()


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser()
    parser.add_argument("--request", required=True)
    args = parser.parse_args()
    try:
        request = json.loads(Path(args.request).read_text(encoding="utf-8"))
        result = dispatch(request)
        print(encoded({"ok": True, "result": result}))
        return 0
    except (EnvironmentError, protocol.ProtocolError, sqlite3.Error, OSError, ValueError, TypeError, KeyError) as exc:
        print(encoded({"ok": False, "error": type(exc).__name__, "message": str(exc)}))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
