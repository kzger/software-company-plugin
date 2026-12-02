"""Exercise persisted environment transactions and safety boundaries on disk."""

from copy import deepcopy
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch


SCRIPTS = Path(__file__).resolve().parents[1] / "plugins/software-company/scripts"
sys.path.insert(0, str(SCRIPTS))
_bytecode = sys.dont_write_bytecode
try:
    sys.dont_write_bytecode = True
    import environment
finally:
    sys.dont_write_bytecode = _bytecode
    sys.path.pop(0)


class EnvironmentCase(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="T3 繁體 中文 ")
        self.workspace = Path(self.temp.name)
        (self.workspace / "src").mkdir()
        (self.workspace / "src/main.py").write_text("value = 0\n", encoding="utf-8")
        self.envs = []
        self.env = self.create()

    def tearDown(self):
        for env in self.envs:
            env.close()
        self.temp.cleanup()

    def create(self, run_id="run-1", mode="boss", max_attempts=100):
        env = environment.Environment.create(self.workspace, run_id, mode, "host-root-1", ["src"],
                                               "Deliver value", max_attempts=max_attempts)
        self.envs.append(env)
        return env

    def claim(self, env=None):
        env = env or self.env
        result = env.claim(env.pending()[0]["id"])
        role = result["context"]["agent_role"]
        bound = env.bind(result["attempt_id"], "host-root-1", result["expected_task_name"], {"tool": "native_spawn", "result": "Standby acknowledged"})
        return {**result, **bound}

    def evidence(self, task=None, outcome="stopped"):
        attempt_id = next(row[0] for env in reversed(self.envs) for row in env.db.execute("SELECT id FROM attempts WHERE state IN ('claimed','running','stop_required') ORDER BY rowid DESC"))
        return {"tool": "native_host_stop", "result": "Host confirmed terminal state", "root_thread_id": "host-root-1",
                "canonical_task_name": task, "outcome": outcome, "attempt_id": attempt_id}

    def artifact(self, attempt, artifact_id, content="Artifact body"):
        output = Path(attempt["output_directory"]) / (artifact_id.replace(":", "-") + ".txt")
        output.write_text(content, encoding="utf-8")
        phase = "tests_ready" if artifact_id.startswith("tests:") else "outputs_ready"
        latest = self.env.db.execute("SELECT phase FROM attempt_turns WHERE attempt_id=? ORDER BY ordinal DESC LIMIT 1", (attempt["attempt_id"],)).fetchone()
        if latest is None or latest[0] != phase:
            message = {"schema_version": "2", "attempt_id": attempt["attempt_id"], "phase": phase, "outputs": [{"artifact_id": artifact_id, "source_path": str(output)}]}
            self.record(attempt["attempt_id"], message, "native_role_result", {"actual_host": attempt["context"]["agent_instance_id"], "message": message})
        return self.env.stage(attempt["attempt_id"], artifact_id, str(output))

    def source_ref(self, attempt):
        message = {"schema_version": "2", "attempt_id": attempt["attempt_id"], "phase": "source_ready"}
        self.record(attempt["attempt_id"], message, "native_role_result", {"actual_host": attempt["context"]["agent_instance_id"], "message": message})
        return self.env.stage_source(attempt["attempt_id"])

    def result(self, attempt, event, refs, requirements=None, tasks=None):
        context = attempt["context"]
        content = {"requirement_ids": requirements or context["requirement_ids"] or ["R1"]}
        if tasks is not None: content["tasks"] = tasks
        return {"schema_version": "2", "attempt_id": attempt["attempt_id"], "run_id": context["run_id"], "event_id": None,
                "causation_id": context["causation_id"], "work_item_id": context["work_item_id"],
                "issue_id": None, "agent_role": context["agent_role"], "agent_instance_id": context["agent_instance_id"],
                "triggered_by_event": context["triggered_by_event"], "think_decision": "PROCEED", "reasoning": "Verified assigned inputs",
                "publish_event": event, "input_versions": context["input_versions"],
                "payload": {"summary": "Completed", "content": content, "artifact_refs": refs, "target_fix_instructions": None}}

    def submit(self, attempt_id, proposal):
        attempt = self.env._attempt(attempt_id)
        if attempt["state"] == "running":
            self.record(attempt_id, proposal, "native_role_result", {"actual_host": attempt["host_task_name"], "message": proposal})
        return self.env.submit(attempt_id, proposal)

    def record(self, attempt_id, message, tool, host_receipt):
        dispatch = self.env.prepare_dispatch(attempt_id, tool)
        if dispatch["status"] != "prepared":
            return dispatch
        return self.env.record_turn(attempt_id, dispatch["dispatch_intent_id"], message, tool, host_receipt)

    def no_action(self, attempt):
        result = self.result(attempt, None, [])
        result["think_decision"] = "NO_ACTION"
        return self.submit(attempt["attempt_id"], result)

    def tasks(self, count=1):
        return [{"work_item_id": f"task-{i}", "dependencies": [f"task-{i-1}"] if i > 1 else [],
                 "requirement_ids": ["R1"], "scope": ["src"],
                 "expected_outputs": ["src/main.py"], "acceptance": [f"Task {i} behaves correctly"]}
                for i in range(1, count + 1)]

    def plan(self, count=1):
        for artifact_id, event in (("prd", "PRD_READY"), ("architecture", "ARCH_READY"), ("plan", "PLAN_READY")):
            attempt = self.claim()
            ref = self.artifact(attempt, artifact_id)
            result = self.result(attempt, event, [ref], tasks=self.tasks(count) if artifact_id == "plan" else None)
            self.submit(attempt["attempt_id"], result)
        attempt = self.claim()
        ref = self.artifact(attempt, "review:plan-main", self.review_report(attempt, "PLAN_VALIDATED"))
        return self.submit(attempt["attempt_id"], self.result(attempt, "PLAN_VALIDATED", [ref]))

    def implement(self, value=1):
        attempt = self.claim()
        self.assertEqual(attempt["context"]["agent_role"], "Engineer")
        (self.workspace / "src/main.py").write_text(f"value = {value}\n", encoding="utf-8")
        ref = self.source_ref(attempt)
        return self.submit(attempt["attempt_id"], self.result(attempt, "CODE_READY", [ref]))

    def qa(self):
        attempt = self.claim()
        self.assertEqual(attempt["context"]["agent_role"], "QA")
        work = attempt["context"]["work_item_id"]
        tests = self.artifact(attempt, "tests:" + work, "assert value >= 0")
        report = {"source": next(ref for ref in attempt["context"]["input_versions"] if ref["artifact_id"] == "code"),
                  "tests": {key: tests[key] for key in ("artifact_id", "version", "sha256")},
                  "acceptance": self.env._acceptance(work), "passed": True, "skipped": [], "blocked": [],
                  "executions": [{"command": "python attempt-test.py", "exit_code": 0, "output": "Passed"}]}
        report_ref = self.artifact(attempt, "test-report:" + work, json.dumps(report))
        return self.submit(attempt["attempt_id"], self.result(attempt, "TEST_PASSED", [tests, report_ref]))

    def review(self, findings=False):
        attempt = self.claim()
        self.assertEqual(attempt["context"]["agent_role"], "Reviewer")
        event = "REVIEW_FINDINGS_RECORDED" if findings else "REVIEW_PASSED"
        ref = self.artifact(attempt, "review:" + attempt["context"]["work_item_id"], self.review_report(attempt, event))
        return self.submit(attempt["attempt_id"], self.result(attempt, "REVIEW_FINDINGS_RECORDED" if findings else "REVIEW_PASSED", [ref]))

    def review_report(self, attempt, event):
        return json.dumps({"input_versions": attempt["context"]["input_versions"],
                           "acceptance": [] if event == "PLAN_VALIDATED" else self.env._acceptance(attempt["context"]["work_item_id"]),
                           "passed": event != "REVIEW_FINDINGS_RECORDED",
                           "findings": ["Observed defect"] if event == "REVIEW_FINDINGS_RECORDED" else []})

    def rejection(self, attempt, event, artifact_id, alias="issue-1", repeats=1):
        result = self.result(attempt, event, [])
        result.update(think_decision="REJECT", issue_id=alias)
        result["payload"]["target_fix_instructions"] = [
            {"artifact_id": artifact_id, "requirement_id": "R1", "problem": "Missing behavior",
             "acceptance": f"Repair criterion {index}"} for index in range(repeats)]
        return result


class TransactionAndHostTests(EnvironmentCase):
    def test_initial_brief_does_not_require_or_invent_requirement_ids(self):
        event = self.env._event(self.env.pending()[0]["event_id"])
        self.assertEqual(event["payload"]["summary"], "Deliver value")
        self.assertEqual(event["payload"]["content"]["requirement_ids"], [])
        attempt = self.claim()
        self.assertEqual(attempt["context"]["requirement_ids"], [])
        ref = self.artifact(attempt, "prd")
        self.submit(attempt["attempt_id"], self.result(attempt, "PRD_READY", [ref], ["R1"]))
        self.assertEqual(self.env.status()["requirements"], ["R1"])

    def test_bootstrap_product_manager_can_pause_or_decline_without_inventing_ids(self):
        for index, decision in enumerate(("PAUSE", "NO_ACTION")):
            self.env = self.create("bootstrap-" + str(index))
            attempt = self.claim()
            proposal = self.result(attempt, "HUMAN_INTERVENTION_NEEDED" if decision == "PAUSE" else None, [])
            proposal["think_decision"] = decision
            proposal["payload"]["content"]["requirement_ids"] = []
            self.submit(attempt["attempt_id"], proposal)
            self.assertEqual(self.env.status()["requirements"], [])
            self.assertEqual(self.env.status()["status"], "paused" if decision == "PAUSE" else "stalled")

    def test_disk_databases_use_atomic_attach_prerequisites(self):
        for name in ("main", "workspace_state"):
            self.assertEqual(self.env.db.execute(f"PRAGMA {name}.journal_mode").fetchone()[0], "delete")
            self.assertEqual(self.env.db.execute(f"PRAGMA {name}.synchronous").fetchone()[0], 2)
        self.assertTrue((self.env.root / "state.sqlite").is_file())

    def test_event_update_delete_fail_and_delivery_resend_is_deduplicated(self):
        event_id = self.env.db.execute("SELECT id FROM events").fetchone()[0]
        for sql in ("UPDATE events SET body='{}'", "DELETE FROM events"):
            with self.assertRaises(sqlite3.IntegrityError): self.env.db.execute(sql)
        existing = self.env.pending()[0]["id"]
        with self.env.transaction():
            self.assertEqual(self.env._deliver(event_id, "ProductManager", "plan-main"), existing)
        self.assertEqual(len(self.env.pending()), 1)

    def test_claim_before_bind_and_cross_run_workspace_lock(self):
        claim = self.env.claim(self.env.pending()[0]["id"])
        self.assertIsNone(claim["context"]["agent_instance_id"])
        other = self.create("run-2")
        with self.assertRaisesRegex(environment.EnvironmentError, "active writer"):
            other.claim(other.pending()[0]["id"])
        self.env.confirm_stopped(claim["attempt_id"], self.evidence(outcome="not_started"))
        other.claim(other.pending()[0]["id"])

    def test_bind_checks_root_host_and_role_separation(self):
        first = self.claim()
        ref = self.artifact(first, "prd")
        self.submit(first["attempt_id"], self.result(first, "PRD_READY", [ref]))
        second = self.env.claim(self.env.pending()[0]["id"])
        with self.assertRaises(environment.EnvironmentError): self.env.bind(second["attempt_id"], "different-root", "/root/productmanager")
        with self.assertRaises(environment.EnvironmentError): self.env.bind(second["attempt_id"], "host-root-1", "/root")
        with self.assertRaises(environment.EnvironmentError): self.env.bind(second["attempt_id"], "host-root-1", "/root/productmanager")
        self.env.bind(second["attempt_id"], "host-root-1", "/root/architect", "Native standby receipt")

    def test_interrupted_unbound_attempt_never_requeues_without_evidence(self):
        claim = self.env.claim(self.env.pending()[0]["id"])
        result = self.env.recover()
        self.assertEqual(result["status"], "recovery_required")
        self.assertFalse(self.env.pending())
        with self.assertRaises(environment.EnvironmentError): self.env.confirm_stopped(claim["attempt_id"], {})
        self.env.confirm_stopped(claim["attempt_id"], self.evidence("/root/productmanager"))
        self.assertEqual(self.env.status()["status"], "active")
        self.assertEqual(len(self.env.pending()), 1)

    def test_unbound_stop_receipt_must_match_attempt_root_and_spawn_intent(self):
        claim = self.env.claim(self.env.pending()[0]["id"])
        for field, value in (("root_thread_id", "wrong-root"), ("canonical_task_name", "/root"),
                             ("canonical_task_name", "/root/architect"), ("attempt_id", "unrelated-attempt"),
                             ("outcome", "not_found")):
            evidence = self.evidence("/root/productmanager")
            evidence[field] = value
            with self.assertRaises(environment.EnvironmentError, msg=(field, value)):
                self.env.confirm_stopped(claim["attempt_id"], evidence)
        self.assertIsNotNone(self.env.db.execute("SELECT 1 FROM workspace_state.writer_lease").fetchone())

    def test_explicit_role_retirement_allows_replacement_but_preserves_historical_owner(self):
        attempt = self.claim()
        self.env.fail(attempt["attempt_id"], "technical", "Restart")
        evidence = self.evidence("/root/productmanager")
        with self.assertRaises(environment.EnvironmentError):
            self.env.retire_role("ProductManager", {key: value for key, value in evidence.items() if key != "attempt_id"})
        self.env.confirm_stopped(attempt["attempt_id"], evidence)
        self.env.retire_role("ProductManager", {key: value for key, value in evidence.items() if key != "attempt_id"})
        claim = self.env.claim(self.env.pending()[0]["id"], "/root/productmanager_replacement")
        bound = self.env.bind(claim["attempt_id"], "host-root-1", "/root/productmanager_replacement", "Native standby receipt")
        replacement = {**claim, **bound}
        ref = self.artifact(replacement, "prd")
        self.submit(replacement["attempt_id"], self.result(replacement, "PRD_READY", [ref]))
        with self.assertRaisesRegex(environment.EnvironmentError, "another role or retired"):
            self.env.claim(self.env.pending()[0]["id"], "/root/productmanager")

    def test_technical_retry_limit_is_three_attempts(self):
        for index in range(3):
            attempt = self.claim()
            self.env.fail(attempt["attempt_id"], "technical", "Transient tool failure")
            with self.assertRaises(environment.EnvironmentError): self.env.claim(attempt["context"]["causation_id"])
            result = self.env.confirm_stopped(attempt["attempt_id"], self.evidence("/root/productmanager"))
            self.assertEqual(result["status"], "active" if index < 2 else "paused")
        self.assertEqual(len(self.env.status()["attempts"]), 3)
        self.assertFalse(self.env.pending())

    def test_host_refusal_cannot_be_downgraded_to_a_transient_retry(self):
        attempt = self.claim()
        self.env.fail(attempt["attempt_id"], "usage_limit", "Host quota exhausted")
        with self.assertRaises(environment.EnvironmentError):
            self.env.fail(attempt["attempt_id"], "technical", "Try again")
        self.assertEqual(self.env.confirm_stopped(attempt["attempt_id"], self.evidence("/root/productmanager"))["status"], "paused")

    def test_native_receipts_bound_proposal_and_role_round_limit(self):
        attempt = self.claim()
        for phase in ("outputs_ready", "outputs_ready"):
            message = {"schema_version": "2", "attempt_id": attempt["attempt_id"], "phase": phase, "revision": self.env.db.execute("SELECT COUNT(*) FROM attempt_turns").fetchone()[0]}
            self.record(attempt["attempt_id"], message, "native", {"receipt": message})
        result = self.record(attempt["attempt_id"], {"phase": "outputs_ready", "revision": 3}, "native", "Third native result")
        self.assertEqual(result["status"], "stop_required")
        self.assertEqual(self.env.status()["status"], "recovery_required")
        self.assertIsNotNone(self.env.db.execute("SELECT 1 FROM workspace_state.writer_lease").fetchone())

    def test_dispatcher_cannot_replace_recorded_role_proposal(self):
        attempt = self.claim()
        ref = self.artifact(attempt, "prd")
        proposal = self.result(attempt, "PRD_READY", [ref])
        self.record(attempt["attempt_id"], proposal, "native", {"message": proposal})
        forged = deepcopy(proposal)
        forged["payload"]["summary"] = "Dispatcher changed business output"
        with self.assertRaisesRegex(environment.EnvironmentError, "recorded native"):
            self.env.submit(attempt["attempt_id"], forged)

    def test_failed_corruption_recovery_does_not_allow_bind(self):
        pm = self.claim()
        ref = self.artifact(pm, "prd")
        self.submit(pm["attempt_id"], self.result(pm, "PRD_READY", [ref]))
        architect = self.env.claim(self.env.pending()[0]["id"])
        (self.env.root / ref["path"]).write_bytes(b"corrupt")
        self.assertEqual(self.env.recover()["status"], "failed")
        self.assertEqual(self.env._attempt(architect["attempt_id"])["state"], "stop_required")
        with self.assertRaises(environment.EnvironmentError):
            self.env.bind(architect["attempt_id"], "host-root-1", "/root/architect", "Standby receipt")

    def test_permission_quota_and_tool_failures_have_separate_pause_reasons(self):
        for index, category in enumerate(("permission_denied", "usage_limit", "tool_unavailable")):
            env = self.create(f"classified-{index}")
            attempt = self.claim(env)
            env.fail(attempt["attempt_id"], category, "Host refusal")
            result = env.confirm_stopped(attempt["attempt_id"], self.evidence("/root/productmanager"))
            self.assertEqual(result["status"], "paused")
            self.assertIn(category, result["reason"])

    def test_attempt_budget_pauses_instead_of_success(self):
        env = self.create("limited", max_attempts=1)
        attempt = self.claim(env)
        env.fail(attempt["attempt_id"], "technical", "Retry")
        env.confirm_stopped(attempt["attempt_id"], self.evidence("/root/productmanager"))
        self.assertEqual(env.claim(env.pending()[0]["id"])["status"], "paused")

    def test_no_action_does_not_broadcast_or_succeed(self):
        before = self.env.db.execute("SELECT COUNT(*) FROM events").fetchone()[0]
        result = self.no_action(self.claim())
        self.assertIsNone(result["event"])
        self.assertEqual(self.env.db.execute("SELECT COUNT(*) FROM events").fetchone()[0], before)
        self.assertEqual(self.env.status()["status"], "stalled")

    def test_terminal_protocol_failure_cannot_be_reclassified_or_recovered(self):
        attempt = self.claim()
        result = self.result(attempt, None, [])
        result["publish_event"] = "UNKNOWN"
        with self.assertRaises(environment.EnvironmentError): self.submit(attempt["attempt_id"], result)
        with self.assertRaises(environment.EnvironmentError): self.env.fail(attempt["attempt_id"], "technical", "Reclassify")
        self.assertEqual(self.env.recover()["status"], "failed")
        self.assertEqual(self.env.confirm_stopped(attempt["attempt_id"], self.evidence("/root/productmanager"))["status"], "failed")
        self.assertFalse(self.env.pending())

    def test_cli_uses_request_file_and_unicode_workspace(self):
        request = self.workspace / "status request.json"
        request.write_text(json.dumps({"operation": "status", "workspace": str(self.workspace), "run_id": "run-1"}), encoding="utf-8")
        completed = subprocess.run([sys.executable, "-X", "utf8", str(SCRIPTS / "environment.py"), "--request", str(request)], capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertTrue(json.loads(completed.stdout)["ok"])

    def test_multiple_events_and_separate_subscribers_are_persisted_independently(self):
        with self.env.transaction():
            self.env._control("REQUIREMENT_SUBMITTED", "plan-main", summary="Another requirement event")
        self.assertEqual(len(self.env.pending()), 2)
        self.no_action(self.claim())
        self.assertEqual(len(self.env.pending()), 1)
        self.no_action(self.claim())
        self.assertEqual(self.env.db.execute("SELECT COUNT(*) FROM deliveries WHERE state='completed'").fetchone()[0], 2)

        env = self.create("fanout")
        self.env = env
        pm = self.claim()
        original = environment.protocol.REGISTRY["events"]["PRD_READY"]["subscribers"]
        try:
            # Exercise a second legal subscription without changing release routing.
            environment.protocol.REGISTRY["events"]["PRD_READY"]["subscribers"] = ["Architect", "Reviewer"]
            ref = self.artifact(pm, "prd")
            event = self.submit(pm["attempt_id"], self.result(pm, "PRD_READY", [ref]))["event"]
            self.assertEqual({row["subscriber"] for row in env.pending()}, {"Architect", "Reviewer"})
            architect = self.claim()
            ref = self.artifact(architect, "architecture")
            self.submit(architect["attempt_id"], self.result(architect, "ARCH_READY", [ref]))
            self.no_action(self.claim())
            self.assertEqual(env.db.execute("SELECT COUNT(*) FROM deliveries WHERE event_id=? AND state='completed'", (event["event_id"],)).fetchone()[0], 2)
            with env.transaction():
                env._deliver(event["event_id"], "Reviewer", "plan-main")
            self.assertEqual(env.db.execute("SELECT COUNT(*) FROM deliveries WHERE event_id=?", (event["event_id"],)).fetchone()[0], 2)
        finally:
            environment.protocol.REGISTRY["events"]["PRD_READY"]["subscribers"] = original


class WorkflowTests(EnvironmentCase):
    def test_plan_stops_without_engineer(self):
        self.env = self.create("plan-only", "plan")
        self.plan()
        self.assertEqual(self.env.status()["status"], "completed")
        self.assertFalse(self.env.pending())
        events = [json.loads(row[0])["publish_event"] for row in self.env.db.execute("SELECT body FROM events")]
        self.assertNotIn("IMPLEMENTATION_REQUESTED", events)

    def test_boss_two_tasks_keep_delivered_history_then_require_final_gate(self):
        self.plan(2)
        for value in (1, 2):
            self.assertEqual(self.env.pending()[0]["work_item_id"], f"task-{value}")
            self.implement(value)
            self.qa()
            self.review()
        self.assertEqual([row["state"] for row in self.env.status()["work_items"]], ["delivered", "delivered"])
        self.assertEqual(self.env.pending()[0]["work_item_id"], "run-final")
        self.assertEqual(self.env.status()["status"], "active")
        latest = self.env._latest("code")
        self.assertEqual(latest["metadata"]["parent_source"]["version"], 1)
        self.assertEqual(latest["version"], 2)
        self.qa()
        self.review()
        self.assertEqual(self.env.status()["status"], "completed")
        identities = list(self.env.db.execute("SELECT host_root_id,host_task_name FROM role_agents"))
        self.assertEqual(len(identities), 6)

    def test_generate_import_validates_before_implementation(self):
        self.env = self.create("generate", "generate")
        paths = {}
        for artifact_id in ("prd", "architecture", "plan"):
            path = self.workspace / (artifact_id + ".md")
            path.write_text("Existing planning document", encoding="utf-8")
            paths[artifact_id] = str(path)
        self.env.import_plan(paths, ["R1"], self.tasks())
        self.assertEqual(self.env.pending()[0]["subscriber"], "Reviewer")
        attempt = self.claim()
        ref = self.artifact(attempt, "review:plan-main", self.review_report(attempt, "PLAN_VALIDATED"))
        self.submit(attempt["attempt_id"], self.result(attempt, "PLAN_VALIDATED", [ref]))
        self.assertEqual(self.env.pending()[0]["subscriber"], "Engineer")

    def test_generate_legacy_import_uses_project_manager_without_modifying_originals(self):
        self.env = self.create("legacy", "generate")
        paths = {}
        for artifact_id in ("prd", "architecture", "plan"):
            path = self.workspace / (artifact_id + ".md")
            path.write_text("Original " + artifact_id, encoding="utf-8")
            paths[artifact_id] = str(path)
        original = {name: Path(path).read_bytes() for name, path in paths.items()}
        self.env.import_plan(paths)
        attempt = self.claim()
        self.assertEqual(attempt["context"]["triggered_by_event"], "PLAN_IMPORT_REQUESTED")
        self.assertTrue(attempt["context"]["import_only"])
        ref = self.artifact(attempt, "plan")
        self.submit(attempt["attempt_id"], self.result(attempt, "PLAN_READY", [ref], ["R1"], self.tasks()))
        self.assertEqual(self.env.pending()[0]["subscriber"], "Reviewer")
        for name, path in paths.items(): self.assertEqual(Path(path).read_bytes(), original[name])

    def test_generate_missing_plan_stops(self):
        self.env = self.create("missing", "generate")
        self.assertEqual(self.env.import_plan({})["status"], "failed")
        self.assertFalse(self.env.pending())

    def test_legacy_import_project_manager_can_pause_before_defining_ids(self):
        self.env = self.create("legacy-pause", "generate")
        paths = {}
        for artifact_id in ("prd", "architecture", "plan"):
            path = self.workspace / (artifact_id + ".md")
            path.write_text("Ambiguous original " + artifact_id, encoding="utf-8")
            paths[artifact_id] = str(path)
        self.env.import_plan(paths)
        attempt = self.claim()
        proposal = self.result(attempt, "HUMAN_INTERVENTION_NEEDED", [])
        proposal["think_decision"] = "PAUSE"
        proposal["payload"]["content"]["requirement_ids"] = []
        self.submit(attempt["attempt_id"], proposal)
        self.assertEqual(self.env.status()["status"], "paused")
        self.assertEqual(self.env.status()["requirements"], [])

    def test_import_only_context_cannot_authorize_product_or_architecture_changes(self):
        result, context = __import__("test_protocol").proposal("ProjectManager", "PLAN_IMPORT_REQUESTED", "PRD_REJECTED", "generate")
        context = __import__("dataclasses").replace(context, import_only=True)
        __import__("test_protocol").reject(result)
        with self.assertRaises(environment.protocol.ProtocolError): environment.protocol.validate_proposal(result, context)

    def test_review_only_completes_with_findings_and_never_routes_engineer(self):
        self.env = self.create("review-only", "review")
        self.env.start_review(["R1"], "Review src behavior")
        self.review(findings=True)
        self.assertEqual(self.env.status()["status"], "completed")
        self.assertEqual([row[0] for row in self.env.db.execute("SELECT role FROM role_agents")], ["Reviewer"])


class HostPauseRecoveryTests(EnvironmentCase):
    def pause_host(self, error="usage_limit"):
        attempt = self.claim()
        self.env.fail(attempt["attempt_id"], error, "Native host refusal")
        self.env.confirm_stopped(attempt["attempt_id"], self.evidence(attempt["expected_task_name"]))
        return attempt

    def authorization(self, attempt):
        return {"user_authorization": {"source": "current-chat/user-message", "message": "請繼續"},
                "host_authorization": {"tool": "native_followup", "result": {"phase": "standby"},
                    "outcome": "available", "root_thread_id": "host-root-1",
                    "canonical_task_name": attempt["expected_task_name"]}}

    def resume(self, attempt, request_id="resume-1", evidence=None, root="host-root-1"):
        return self.env.resume_host_pause(attempt["attempt_id"], root, request_id,
                                          self.authorization(attempt) if evidence is None else evidence)

    def test_resume_preserves_history_counters_and_claims_new_attempt(self):
        for index, error in enumerate(("usage_limit", "tool_unavailable", "permission_denied")):
            self.env = self.create("resume-category-" + str(index))
            attempt = self.pause_host(error)
            old = dict(self.env.db.execute("SELECT * FROM attempts WHERE id=?", (attempt["attempt_id"],)).fetchone())
            identity = [tuple(row) for row in self.env.db.execute("SELECT * FROM host_history")]
            failures = self.env.db.execute("SELECT technical_failures FROM deliveries").fetchone()[0]
            result = self.resume(attempt)
            self.assertEqual(result["status"], "resumed")
            self.assertEqual(dict(self.env.db.execute("SELECT * FROM attempts WHERE id=?", (attempt["attempt_id"],)).fetchone()), old)
            self.assertEqual([tuple(row) for row in self.env.db.execute("SELECT * FROM host_history")], identity)
            self.assertEqual(self.env.db.execute("SELECT technical_failures FROM deliveries").fetchone()[0], failures)
            self.assertEqual(len(self.env.status()["attempts"]), 1)
            self.assertEqual(self.env.status()["status"], "active")
            event = self.env._event(result["event_id"])
            self.assertEqual(event["publish_event"], "RUN_RESUMED")
            self.assertEqual(event["triggered_by_event"], "HUMAN_INTERVENTION_NEEDED")
            self.assertEqual(len(self.env.pending()), 1)
            self.assertEqual(self.env.pending()[0]["id"], self.env._attempt(attempt["attempt_id"])["delivery_id"])
            new = self.claim()
            self.assertNotEqual(new["attempt_id"], attempt["attempt_id"])
            self.env.fail(new["attempt_id"], "technical", "End fixture")
            self.env.confirm_stopped(new["attempt_id"], self.evidence(new["expected_task_name"]))

    def test_recovery_audit_is_lazy_append_only_and_idempotent(self):
        attempt = self.pause_host()
        self.assertIsNone(self.env.db.execute("SELECT name FROM sqlite_master WHERE name='host_pause_resumptions'").fetchone())
        initial = self.resume(attempt)
        count = self.env.db.execute("SELECT COUNT(*) FROM events").fetchone()[0]
        duplicate = self.resume(attempt)
        self.assertEqual(duplicate["status"], "duplicate")
        self.assertEqual(duplicate["event_id"], initial["event_id"])
        self.assertEqual(self.env.db.execute("SELECT COUNT(*) FROM events").fetchone()[0], count)
        altered = self.authorization(attempt)
        altered["user_authorization"]["message"] = "Different authorization"
        with self.assertRaisesRegex(environment.EnvironmentError, "Conflicting"):
            self.resume(attempt, evidence=altered)
        with self.assertRaisesRegex(environment.EnvironmentError, "Conflicting"):
            self.resume(attempt, request_id="another-request")
        for statement in ("UPDATE host_pause_resumptions SET request_digest='changed'", "DELETE FROM host_pause_resumptions"):
            with self.assertRaises(sqlite3.IntegrityError): self.env.db.execute(statement)

    def test_existing_database_migrates_without_rewriting_business_history(self):
        pm = self.claim()
        ref = self.artifact(pm, "prd")
        self.submit(pm["attempt_id"], self.result(pm, "PRD_READY", [ref]))
        attempt = self.pause_host()
        events_before = [tuple(row) for row in self.env.db.execute("SELECT * FROM events ORDER BY rowid")]
        artifacts_before = [tuple(row) for row in self.env.db.execute("SELECT * FROM artifact_versions")]
        self.env.close()
        self.envs.remove(self.env)
        self.env = environment.Environment(self.workspace, "run-1")
        self.envs.append(self.env)
        self.resume(attempt)
        self.assertEqual([tuple(row) for row in self.env.db.execute("SELECT * FROM events ORDER BY rowid LIMIT ?", (len(events_before),))], events_before)
        self.assertEqual([tuple(row) for row in self.env.db.execute("SELECT * FROM artifact_versions")], artifacts_before)
        self.assertEqual(self.env._latest("prd")["sha256"], ref["sha256"])

    def test_wrong_root_missing_authorization_or_bad_host_receipt_are_rejected(self):
        attempt = self.pause_host()
        with self.assertRaises(environment.EnvironmentError): self.resume(attempt, root="new-root")
        cases = [{}, {"user_authorization": {"source": "chat", "message": "continue"}}]
        for field, value in (("root_thread_id", "wrong-root"), ("canonical_task_name", "/root/another"), ("outcome", "not_found"), ("result", ""), ("result", "   ")):
            evidence = self.authorization(attempt)
            evidence["host_authorization"][field] = value
            cases.append(evidence)
        for evidence in cases:
            with self.assertRaises(environment.EnvironmentError): self.resume(attempt, evidence=evidence)
        self.assertEqual(self.env.status()["status"], "paused")
        self.assertFalse(self.env.pending())

    def test_explicit_not_started_host_refusal_can_retry_without_inventing_identity(self):
        attempt = self.env.claim(self.env.pending()[0]["id"])
        self.env.fail(attempt["attempt_id"], "tool_unavailable", "Native create unavailable")
        self.env.confirm_stopped(attempt["attempt_id"], self.evidence(outcome="not_started"))
        evidence = self.authorization(attempt)
        evidence["host_authorization"]["outcome"] = "retry_authorized"
        evidence["host_authorization"]["canonical_task_name"] = None
        self.assertEqual(self.resume(attempt, evidence=evidence)["status"], "resumed")
        self.assertEqual(self.env.db.execute("SELECT COUNT(*) FROM host_history").fetchone()[0], 0)

    def test_source_changes_and_corrupt_or_stale_inputs_cannot_resume(self):
        for index, failure in enumerate(("source", "corrupt", "stale")):
            self.env = self.create("changed-" + str(index))
            pm = self.claim()
            ref = self.artifact(pm, "prd")
            self.submit(pm["attempt_id"], self.result(pm, "PRD_READY", [ref]))
            attempt = self.pause_host()
            if failure == "source":
                (self.workspace / "src/main.py").write_text("changed", encoding="utf-8")
            elif failure == "corrupt":
                (self.env.root / ref["path"]).write_bytes(b"corrupt")
            else:
                with self.env.transaction(): self.env._invalidate("prd", ref["version"])
            with self.assertRaises(environment.EnvironmentError): self.resume(attempt)
            self.assertEqual(self.env.status()["status"], "paused")
            self.assertFalse(self.env.pending())

    def test_missing_stop_evidence_and_uncertain_or_cross_run_writer_are_rejected(self):
        attempt = self.pause_host()
        with self.env.transaction():
            self.env.db.execute("UPDATE attempts SET stopped_evidence='{}' WHERE id=?", (attempt["attempt_id"],))
        with self.assertRaises(environment.EnvironmentError): self.resume(attempt)
        # Restore a fixture receipt and show the cross-run lease independently blocks recovery.
        with self.env.transaction():
            stop = {"attempt_id": attempt["attempt_id"], "tool": "native_stop", "result": "Stopped",
                    "root_thread_id": "host-root-1", "canonical_task_name": attempt["expected_task_name"], "outcome": "stopped"}
            self.env.db.execute("UPDATE attempts SET stopped_evidence=? WHERE id=?", (json.dumps(stop), attempt["attempt_id"]))
        other = self.create("other-writer")
        active = self.claim(other)
        with self.assertRaisesRegex(environment.EnvironmentError, "writer"):
            self.resume(attempt)
        other.fail(active["attempt_id"], "technical", "Stop fixture")
        other.confirm_stopped(active["attempt_id"], self.evidence(active["expected_task_name"]))
        with self.env.transaction(): self.env.db.execute("UPDATE attempts SET state='stop_required' WHERE id=?", (attempt["attempt_id"],))
        with self.assertRaises(environment.EnvironmentError): self.resume(attempt)

    def test_resume_does_not_bypass_retry_budget_issue_or_terminal_limits(self):
        for index, limit in enumerate(("retry", "budget", "issue", "failed", "completed", "business")):
            self.env = self.create("limit-" + str(index), max_attempts=1 if limit == "budget" else 100)
            attempt = self.pause_host()
            with self.env.transaction():
                if limit == "retry": self.env.db.execute("UPDATE deliveries SET technical_failures=3")
                elif limit == "issue": self.env.db.execute("INSERT INTO issues VALUES('i','plan-main','ProductManager','prd',3,'open','[]')")
                elif limit in {"failed", "completed"}: self.env.db.execute("UPDATE run SET status=?", (limit,))
                elif limit == "business": self.env.db.execute("UPDATE run SET reason='business decision'")
            with self.assertRaises(environment.EnvironmentError): self.resume(attempt)
            self.assertFalse(self.env.pending())

    def test_repeated_host_pauses_preserve_three_attempt_limit(self):
        for index in range(3):
            attempt = self.pause_host()
            if index < 2:
                self.resume(attempt, "resume-" + str(index))
            else:
                with self.assertRaisesRegex(environment.EnvironmentError, "limits"):
                    self.resume(attempt, "resume-" + str(index))
        self.assertEqual(len(self.env.status()["attempts"]), 3)
        self.assertEqual(self.env.db.execute("SELECT technical_failures FROM deliveries").fetchone()[0], 3)

    def test_resume_event_audit_and_state_are_one_transaction(self):
        attempt = self.pause_host()
        before = self.env.db.execute("SELECT COUNT(*) FROM events").fetchone()[0]
        original = self.env._append
        def fail_after_append(event, route=True):
            original(event, route)
            if event["publish_event"] == "RUN_RESUMED":
                raise environment.EnvironmentError("Injected audit transaction failure")
        with patch.object(self.env, "_append", side_effect=fail_after_append):
            with self.assertRaises(environment.EnvironmentError): self.resume(attempt)
        self.assertEqual(self.env.status()["status"], "paused")
        self.assertFalse(self.env.pending())
        self.assertEqual(self.env.db.execute("SELECT COUNT(*) FROM events").fetchone()[0], before)
        self.assertIsNone(self.env.db.execute("SELECT name FROM sqlite_master WHERE name='host_pause_resumptions'").fetchone())
        self.assertEqual(self.resume(attempt)["status"], "resumed")


class DispatchIsolationTests(EnvironmentCase):
    def snapshot(self):
        names = [row[0] for row in self.env.db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
        return {**{name: [tuple(row) for row in self.env.db.execute(f'SELECT * FROM "{name}" ORDER BY rowid')] for name in names},
                "workspace_leases": [tuple(row) for row in self.env.db.execute("SELECT * FROM workspace_state.writer_lease")]}

    def message(self, attempt):
        result = self.result(attempt, None, [])
        result["think_decision"] = "NO_ACTION"
        return result

    def retry(self, old):
        self.env.fail(old["attempt_id"], "usage_limit", "Host usage limit")
        self.env.confirm_stopped(old["attempt_id"], self.evidence(old["expected_task_name"]))
        evidence = HostPauseRecoveryTests.authorization(self, old)
        self.env.resume_host_pause(old["attempt_id"], "host-root-1", "resume-late-test", evidence)
        return self.claim()

    def test_stopped_late_submit_and_record_do_not_touch_new_attempt_or_history(self):
        old = self.claim()
        original = self.message(old)
        intent = self.env.prepare_dispatch(old["attempt_id"], "native_followup")
        receipt = {"call_id": "original-native-business-call", "result": original}
        self.env.record_turn(old["attempt_id"], intent["dispatch_intent_id"], original, "native_followup", receipt)
        new = self.retry(old)
        before = self.snapshot()
        with self.assertRaises(environment.EnvironmentError): self.env.submit(old["attempt_id"], original)
        self.assertEqual(self.snapshot(), before)
        with self.assertRaises(environment.EnvironmentError):
            self.env.record_turn(old["attempt_id"], intent["dispatch_intent_id"], original, "native_followup", receipt)
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(self.env._attempt(old["attempt_id"])["error_class"], "usage_limit")
        self.assertEqual(self.env._attempt(new["attempt_id"])["state"], "running")

    def test_same_delivery_handle_retry_rejects_old_message_intent_and_receipt(self):
        old = self.claim()
        original = self.message(old)
        first = self.env.prepare_dispatch(old["attempt_id"], "native_followup")
        receipt = {"call_id": "same-original-host-call", "result": original}
        self.env.record_turn(old["attempt_id"], first["dispatch_intent_id"], original, "native_followup", receipt)
        new = self.retry(old)
        self.assertEqual(old["context"]["agent_instance_id"], new["context"]["agent_instance_id"])
        self.assertEqual(old["context"]["causation_id"], new["context"]["causation_id"])
        current = self.env.prepare_dispatch(new["attempt_id"], "native_followup")
        before = self.snapshot()
        for intent_id, message, raw in [
            (current["dispatch_intent_id"], original, receipt),
            (first["dispatch_intent_id"], self.message(new), {"call_id": "fresh-id"}),
            (current["dispatch_intent_id"], self.message(new), receipt),
        ]:
            with self.assertRaises(environment.EnvironmentError):
                self.env.record_turn(new["attempt_id"], intent_id, message, "native_followup", raw)
            self.assertEqual(self.snapshot(), before)
        with self.assertRaises(environment.EnvironmentError): self.env.submit(new["attempt_id"], original)
        self.assertEqual(self.snapshot(), before)

    def test_empty_native_followup_and_async_notification_use_prepared_intent(self):
        attempt = self.claim()
        intent = self.env.prepare_dispatch(attempt["attempt_id"], "native_followup")
        message = self.message(attempt)
        kwargs = {"attempt_id": attempt["attempt_id"], "dispatch_intent_id": intent["dispatch_intent_id"],
                  "message": message, "tool": "native_followup", "host_receipt": {},
                  "collection_tool": "async_final_answer", "async_notification": {"message": message}}
        self.assertEqual(self.env.record_turn(**kwargs)["status"], "recorded")
        before = self.snapshot()
        self.assertEqual(self.env.record_turn(**kwargs)["status"], "duplicate")
        self.assertEqual(self.snapshot(), before)
        changed = deepcopy(kwargs)
        changed["message"]["reasoning"] = "Altered collection"
        with self.assertRaises(environment.EnvironmentError): self.env.record_turn(**changed)
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(self.env.submit(attempt["attempt_id"], message)["status"], "submitted")
        saved = json.loads(self.env.inspect_attempt(attempt["attempt_id"])["dispatch_records"][0]["record_body"])
        self.assertEqual(saved["host_receipt"], {})
        self.assertEqual(saved["async_notification"], {"message": message})

    def test_missing_open_conflicting_dispatches_and_reservation_cap(self):
        attempt = self.claim()
        message = {"schema_version": "2", "attempt_id": attempt["attempt_id"], "phase": "outputs_ready"}
        with self.assertRaises(environment.EnvironmentError):
            self.env.record_turn(attempt["attempt_id"], "dispatch-missing", message, "native", "result")
        first = self.env.prepare_dispatch(attempt["attempt_id"], "native")
        before = self.snapshot()
        with self.assertRaises(environment.EnvironmentError): self.env.prepare_dispatch(attempt["attempt_id"], "native")
        self.assertEqual(self.snapshot(), before)
        with self.assertRaises(environment.EnvironmentError):
            self.env.record_turn(attempt["attempt_id"], first["dispatch_intent_id"], message, "different-tool", "result")
        self.assertEqual(self.snapshot(), before)
        self.env.record_turn(attempt["attempt_id"], first["dispatch_intent_id"], message, "native", "result")
        second = self.env.prepare_dispatch(attempt["attempt_id"], "native")
        self.env.record_turn(attempt["attempt_id"], second["dispatch_intent_id"], message, "native", "next result")
        self.assertEqual(self.env.prepare_dispatch(attempt["attempt_id"], "native")["status"], "stop_required")
        self.assertEqual(self.env.db.execute("SELECT COUNT(*) FROM dispatch_intents").fetchone()[0], 2)

    def test_uncollected_later_dispatch_cannot_release_lease_using_an_earlier_proposal(self):
        attempt = self.claim()
        message = self.message(attempt)
        first = self.env.prepare_dispatch(attempt["attempt_id"], "native")
        self.env.record_turn(attempt["attempt_id"], first["dispatch_intent_id"], message, "native", "first result")
        self.env.prepare_dispatch(attempt["attempt_id"], "native")
        before = self.snapshot()
        with self.assertRaisesRegex(environment.EnvironmentError, "uncollected"):
            self.env.submit(attempt["attempt_id"], message)
        self.assertEqual(self.snapshot(), before)

    def test_public_native_receipt_identity_is_independent_of_message_or_tool(self):
        attempt = self.claim()
        first = self.env.prepare_dispatch(attempt["attempt_id"], "native_one")
        message = {"schema_version": "2", "attempt_id": attempt["attempt_id"], "phase": "outputs_ready"}
        self.env.record_turn(attempt["attempt_id"], first["dispatch_intent_id"], message, "native_one", {},
                             async_notification={"message": message}, native_receipt_id="actual-public-message-1")
        second = self.env.prepare_dispatch(attempt["attempt_id"], "native_two")
        proposal = self.message(attempt)
        before = self.snapshot()
        with self.assertRaises(environment.EnvironmentError):
            self.env.record_turn(attempt["attempt_id"], second["dispatch_intent_id"], proposal, "native_two", "different raw receipt",
                                 native_receipt_id="actual-public-message-1")
        self.assertEqual(self.snapshot(), before)
        self.env.record_turn(attempt["attempt_id"], second["dispatch_intent_id"], proposal, "native_two", "different raw receipt",
                             native_receipt_id="actual-public-message-2")
        self.assertEqual(self.env.submit(attempt["attempt_id"], proposal)["status"], "submitted")

    def legacy_fact(self):
        attempt = self.claim()
        output = Path(attempt["output_directory"]) / "prd.md"
        output.write_text("Legacy PRD", encoding="utf-8")
        ref = self.env.stage(attempt["attempt_id"], "prd", str(output))
        proposal = self.result(attempt, "PRD_READY", [ref])
        proposal["schema_version"] = "1"
        proposal.pop("attempt_id")
        old_context = deepcopy(attempt["context"])
        old_context.pop("schema_version")
        old_context.pop("attempt_id")
        event = {**deepcopy(proposal), "event_id": "legacy-prd-event"}
        receipt = {"ordinal": 1, "timestamp": "legacy-time", "result": {"id": "amsg_legacy_business", "type": "agent_message", "text": json.dumps(proposal)}}
        fingerprint = environment.digest(environment.encoded([proposal, "native_collect", receipt]).encode())
        with self.env.transaction():
            self.env.db.execute("UPDATE artifact_versions SET committed=1 WHERE artifact_id='prd'")
            self.env.db.execute("UPDATE attempts SET context=?,state='completed',result_digest=?,result=? WHERE id=?", (
                environment.encoded(old_context), environment.digest(environment.encoded(proposal).encode()), environment.encoded(event), attempt["attempt_id"]))
            self.env.db.execute("INSERT INTO attempt_turns VALUES(?,1,'proposal',?,?,?,?)", (attempt["attempt_id"], environment.encoded(proposal), "native_collect", environment.encoded(receipt), fingerprint))
            self.env._append(event)
            self.env._advance(event)
            self.env.db.execute("UPDATE deliveries SET state='completed' WHERE id=?", (self.env._attempt(attempt["attempt_id"])["delivery_id"],))
            self.env._release(attempt["attempt_id"])
        return attempt, proposal, event, receipt

    def test_v1_facts_turns_context_and_completed_duplicates_remain_read_only(self):
        old, proposal, event, receipt = self.legacy_fact()
        historical = {"attempt": dict(self.env.db.execute("SELECT * FROM attempts WHERE id=?", (old["attempt_id"],)).fetchone()),
                      "turn": tuple(self.env.db.execute("SELECT * FROM attempt_turns WHERE attempt_id=?", (old["attempt_id"],)).fetchone()),
                      "event": self.env._event(event["event_id"])}
        new = self.claim()
        intent = self.env.prepare_dispatch(new["attempt_id"], "native_followup")
        self.assertEqual(self.env.submit(old["attempt_id"], proposal)["status"], "duplicate")
        before = self.snapshot()
        conflicting = deepcopy(proposal)
        conflicting["reasoning"] = "Late conflict"
        with self.assertRaises(environment.EnvironmentError): self.env.submit(old["attempt_id"], conflicting)
        with self.assertRaises(environment.EnvironmentError):
            self.env.record_turn(old["attempt_id"], "dispatch-missing", proposal, "native_collect", receipt)
        with self.assertRaises(environment.EnvironmentError):
            self.env.record_turn(new["attempt_id"], intent["dispatch_intent_id"], self.message(new), "native_followup", receipt)
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(dict(self.env.db.execute("SELECT * FROM attempts WHERE id=?", (old["attempt_id"],)).fetchone()), historical["attempt"])
        self.assertEqual(tuple(self.env.db.execute("SELECT * FROM attempt_turns WHERE attempt_id=?", (old["attempt_id"],)).fetchone()), historical["turn"])
        self.assertEqual(self.env._event(event["event_id"]), historical["event"])

    def test_unfinished_v1_context_cannot_dispatch_or_bind_until_stopped_and_reclaimed(self):
        old = self.claim()
        legacy = deepcopy(old["context"])
        legacy.pop("schema_version")
        legacy.pop("attempt_id")
        with self.env.transaction():
            self.env.db.execute("UPDATE attempts SET context=? WHERE id=?", (environment.encoded(legacy), old["attempt_id"]))
        before = self.snapshot()
        with self.assertRaises(environment.EnvironmentError): self.env.prepare_dispatch(old["attempt_id"], "native")
        with self.assertRaises(environment.EnvironmentError): self.env.submit(old["attempt_id"], self.message(old))
        self.assertEqual(self.snapshot(), before)
        new = self.retry(old)
        self.assertEqual(new["context"]["schema_version"], "2")
        self.assertEqual(new["context"]["attempt_id"], new["attempt_id"])
        self.assertEqual(self.env._attempt(old["attempt_id"])["context"], legacy)


class SnapshotAndRecoveryTests(EnvironmentCase):
    def test_reopen_preserves_committed_events_and_pending_deliveries(self):
        attempt = self.claim()
        ref = self.artifact(attempt, "prd")
        submitted = self.submit(attempt["attempt_id"], self.result(attempt, "PRD_READY", [ref]))
        self.env.close()
        self.envs.remove(self.env)
        self.env = environment.Environment(self.workspace, "run-1")
        self.envs.append(self.env)
        self.assertEqual(self.env.recover()["status"], "active")
        self.assertEqual(self.env.pending()[0]["subscriber"], "Architect")
        self.assertEqual(self.env._event(submitted["event"]["event_id"]), submitted["event"])

    def test_missing_source_blob_is_a_recovery_failure(self):
        self.plan()
        self.implement()
        blob = next(iter(self.env._latest("code")["metadata"]["files"].values()))["blob"]
        (self.env.root / blob).unlink()
        self.assertEqual(self.env.recover()["status"], "failed")

    def test_source_snapshot_includes_added_modified_deleted_files(self):
        (self.workspace / "src/old.py").write_text("old", encoding="utf-8")
        self.plan(2)
        self.implement()
        self.qa()
        self.review()
        attempt = self.claim()
        (self.workspace / "src/old.py").unlink()
        (self.workspace / "src/new.py").write_text("new", encoding="utf-8")
        (self.workspace / "src/main.py").write_text("value = 2\n", encoding="utf-8")
        ref = self.source_ref(attempt)
        self.submit(attempt["attempt_id"], self.result(attempt, "CODE_READY", [ref]))
        code = self.env._latest("code")
        self.assertEqual(set(code["metadata"]["files"]), {"src/main.py", "src/new.py"})
        self.assertEqual(code["metadata"]["deleted"], ["src/old.py"])
        self.assertEqual(code["metadata"]["parent_source"]["version"], 1)
        self.assertEqual(self.env.status()["work_items"][0]["state"], "delivered")

    def test_readonly_qa_source_mutation_is_rejected(self):
        self.plan()
        self.implement()
        attempt = self.claim()
        (self.workspace / "src/accidental.py").write_text("unexpected", encoding="utf-8")
        result = self.result(attempt, None, [])
        result["think_decision"] = "NO_ACTION"
        with self.assertRaisesRegex(environment.EnvironmentError, "Readonly"):
            self.submit(attempt["attempt_id"], result)
        self.assertEqual(self.env.status()["status"], "failed")

    def test_immutable_artifact_corruption_fails_recovery(self):
        attempt = self.claim()
        ref = self.artifact(attempt, "prd")
        self.submit(attempt["attempt_id"], self.result(attempt, "PRD_READY", [ref]))
        (self.env.root / ref["path"]).write_text("corrupt", encoding="utf-8")
        self.assertEqual(self.env.recover()["status"], "failed")

    def test_orphan_artifact_is_quarantined(self):
        orphan = self.env.root / "artifacts/orphan.bin"
        orphan.parent.mkdir(parents=True)
        orphan.write_bytes(b"uncommitted")
        result = self.env.recover()
        self.assertEqual(len(result["quarantined"]), 1)
        self.assertFalse(orphan.exists())

    def test_submit_same_attempt_is_idempotent_and_conflicting_result_rejected(self):
        attempt = self.claim()
        ref = self.artifact(attempt, "prd")
        result = self.result(attempt, "PRD_READY", [ref])
        self.submit(attempt["attempt_id"], result)
        before = self.env.db.execute("SELECT COUNT(*) FROM events").fetchone()[0]
        self.assertEqual(self.submit(attempt["attempt_id"], result)["status"], "duplicate")
        changed = deepcopy(result)
        changed["payload"]["summary"] = "Different"
        with self.assertRaises(environment.EnvironmentError): self.submit(attempt["attempt_id"], changed)
        self.assertEqual(self.env.db.execute("SELECT COUNT(*) FROM events").fetchone()[0], before)

    def test_third_business_rejection_pauses_despite_new_issue_aliases_and_multiple_fixes(self):
        for revision in range(1, 4):
            pm = self.claim()
            ref = self.artifact(pm, "prd", "PRD revision " + str(revision))
            self.submit(pm["attempt_id"], self.result(pm, "PRD_READY", [ref]))
            architect = self.claim()
            rejection = self.rejection(architect, "PRD_REJECTED", "prd", f"alias-{revision}", repeats=3)
            self.submit(architect["attempt_id"], rejection)
            issues = self.env.status()["issues"]
            self.assertEqual(len(issues), 1)
            self.assertEqual(issues[0]["rejection_count"], revision)
        self.assertEqual(self.env.status()["status"], "paused")
        self.assertFalse(self.env.pending())
        names = [json.loads(row[0])["publish_event"] for row in self.env.db.execute("SELECT body FROM events ORDER BY rowid")]
        self.assertEqual(names[-2:], ["PRD_REJECTED", "HUMAN_INTERVENTION_NEEDED"])
        self.assertEqual(len(json.loads(issues[0]["aliases"])), 3)

    def test_same_planning_issue_keeps_counter_across_task_and_planning_routes(self):
        self.plan()
        self.implement()
        qa = self.claim()
        self.submit(qa["attempt_id"], self.rejection(qa, "PRD_REJECTED", "prd", "same-issue"))
        for revision in (2, 3):
            pm = self.claim()
            ref = self.artifact(pm, "prd", f"Revision {revision}")
            self.submit(pm["attempt_id"], self.result(pm, "PRD_READY", [ref]))
            architect = self.claim()
            self.submit(architect["attempt_id"], self.rejection(architect, "PRD_REJECTED", "prd", "same-issue"))
        self.assertEqual(self.env.status()["status"], "paused")
        self.assertEqual(len(self.env.status()["issues"]), 1)
        self.assertEqual(self.env.status()["issues"][0]["rejection_count"], 3)
        self.assertFalse(self.env.pending())

    def test_rejection_event_must_match_target_ownership(self):
        self.plan()
        self.implement()
        qa = self.claim()
        with self.assertRaisesRegex(environment.EnvironmentError, "ownership"):
            self.submit(qa["attempt_id"], self.rejection(qa, "PRD_REJECTED", "code"))

    def test_engineer_outside_scope_change_cannot_be_hidden_by_technical_retry(self):
        self.plan()
        attempt = self.claim()
        (self.workspace / "outside.py").write_text("unauthorized", encoding="utf-8")
        self.env.fail(attempt["attempt_id"], "technical", "Interrupted")
        result = self.env.confirm_stopped(attempt["attempt_id"], self.evidence("/root/engineer"))
        self.assertEqual(result["status"], "failed")
        self.assertFalse(self.env.pending())

    def test_upstream_rejection_and_revision_invalidate_old_plan_and_checkpoints(self):
        self.plan()
        self.implement()
        qa = self.claim()
        self.submit(qa["attempt_id"], self.rejection(qa, "PRD_REJECTED", "prd"))
        pm = self.claim()
        ref = self.artifact(pm, "prd", "Updated requirements")
        self.submit(pm["attempt_id"], self.result(pm, "PRD_READY", [ref]))
        self.assertIsNone(self.env._run()["plan_event"])
        self.assertIsNone(self.env._latest("plan"))
        self.assertIsNone(self.env._latest("code"))
        self.assertEqual(self.env.status()["work_items"][0]["state"], "pending")
        self.assertEqual(self.env.pending()[0]["subscriber"], "Architect")

    def test_current_source_change_invalidates_a_previous_pass(self):
        self.plan()
        self.implement()
        self.qa()
        reviewer = self.claim()
        (self.workspace / "src/main.py").write_text("value = 999\n", encoding="utf-8")
        ref = self.artifact(reviewer, "review:task-1", self.review_report(reviewer, "REVIEW_PASSED"))
        with self.assertRaises(environment.EnvironmentError):
            self.submit(reviewer["attempt_id"], self.result(reviewer, "REVIEW_PASSED", [ref]))
        self.assertNotEqual(self.env.status()["status"], "completed")

    def test_run_final_rejection_requires_new_whole_source_qa_and_review(self):
        self.plan()
        self.implement()
        self.qa()
        self.review()
        qa = self.claim()
        self.submit(qa["attempt_id"], self.rejection(qa, "CODE_REJECTED", "code"))
        repair = self.claim()
        self.assertEqual(repair["context"]["work_item_id"], "run-final")
        (self.workspace / "src/main.py").write_text("value = 2\n", encoding="utf-8")
        ref = self.source_ref(repair)
        self.submit(repair["attempt_id"], self.result(repair, "CODE_READY", [ref]))
        self.assertEqual(self.env.pending()[0]["subscriber"], "QA")
        self.assertEqual(self.env.status()["status"], "active")
        self.qa()
        self.review()
        self.assertEqual(self.env.status()["status"], "completed")
        self.assertEqual(self.env._latest("code")["version"], 2)

    def test_artifact_commit_and_event_roll_back_together_and_orphan_is_quarantined(self):
        attempt = self.claim()
        ref = self.artifact(attempt, "prd")
        original_append = self.env._append
        def fail_business_append(event, route=True):
            if event["publish_event"] == "PRD_READY":
                raise environment.EnvironmentError("Injected commit failure")
            original_append(event, route)
        with patch.object(self.env, "_append", side_effect=fail_business_append):
            with self.assertRaises(environment.EnvironmentError):
                self.submit(attempt["attempt_id"], self.result(attempt, "PRD_READY", [ref]))
        self.assertEqual(self.env._artifact("prd", 1)["committed"], 0)
        self.assertIsNone(self.env._latest("prd"))
        names = [json.loads(row[0])["publish_event"] for row in self.env.db.execute("SELECT body FROM events")]
        self.assertNotIn("PRD_READY", names)
        self.assertIn("RUN_FAILED", names)

        orphan_path = None
        try:
            with self.env.transaction():
                orphan = self.env._store_artifact("orphan", "ProductManager", b"not committed", None, [], {})
                orphan_path = self.env.root / orphan["path"]
                raise RuntimeError("Crash before database commit")
        except RuntimeError:
            pass
        self.assertTrue(orphan_path.is_file())
        recovered = self.env.recover()
        self.assertFalse(orphan_path.exists())
        self.assertTrue(recovered["quarantined"])

    def test_committed_artifact_cannot_be_rewritten_or_deleted(self):
        attempt = self.claim()
        ref = self.artifact(attempt, "prd")
        self.submit(attempt["attempt_id"], self.result(attempt, "PRD_READY", [ref]))
        for statement in ("UPDATE artifact_versions SET sha256='forged' WHERE committed=1", "DELETE FROM artifact_versions WHERE committed=1"):
            with self.assertRaises(sqlite3.IntegrityError): self.env.db.execute(statement)

    def test_unknown_event_and_missing_subscriber_fail_without_business_broadcast(self):
        for index, name in enumerate(("UNKNOWN", "PRD_READY")):
            self.env = self.create("illegal-event-" + str(index))
            attempt = self.claim()
            ref = self.artifact(attempt, "prd")
            proposal = self.result(attempt, name, [ref])
            original = environment.protocol.REGISTRY["events"]["PRD_READY"]["subscribers"]
            try:
                if name == "PRD_READY": environment.protocol.REGISTRY["events"][name]["subscribers"] = []
                with self.assertRaises(environment.EnvironmentError): self.submit(attempt["attempt_id"], proposal)
                self.assertEqual(self.env.status()["status"], "failed")
                names = [json.loads(row[0])["publish_event"] for row in self.env.db.execute("SELECT body FROM events")]
                self.assertNotIn(name, names)
            finally:
                environment.protocol.REGISTRY["events"]["PRD_READY"]["subscribers"] = original
            self.env.confirm_stopped(attempt["attempt_id"], self.evidence("/root/productmanager"))

    def test_final_report_must_cover_all_acceptance_and_matching_source(self):
        self.plan()
        self.implement()
        self.qa()
        self.review()
        attempt = self.claim()
        tests = self.artifact(attempt, "tests:run-final", "Executed tests")
        report = {"source": next(ref for ref in attempt["context"]["input_versions"] if ref["artifact_id"] == "code"),
                  "tests": {key: tests[key] for key in ("artifact_id", "version", "sha256")},
                  "acceptance": [], "passed": True, "skipped": [], "blocked": [],
                  "executions": [{"command": "python tests.py", "exit_code": 0, "output": "Pass"}]}
        report_ref = self.artifact(attempt, "test-report:run-final", json.dumps(report))
        with self.assertRaisesRegex(environment.EnvironmentError, "incomplete"):
            self.submit(attempt["attempt_id"], self.result(attempt, "TEST_PASSED", [tests, report_ref]))
        self.assertNotEqual(self.env.status()["status"], "completed")


if __name__ == "__main__":
    unittest.main()
