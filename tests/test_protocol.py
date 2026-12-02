"""Exercise the public protocol against valid and adversarial workflow data."""

from copy import deepcopy
import importlib.util
from pathlib import Path
import sys
import unittest


PACKAGE = Path(__file__).resolve().parents[1] / "plugins/software-company"
SPEC = importlib.util.spec_from_file_location("company_protocol", PACKAGE / "scripts/protocol.py")
protocol = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = protocol
_bytecode_setting = sys.dont_write_bytecode
try:
    sys.dont_write_bytecode = True
    SPEC.loader.exec_module(protocol)
finally:
    sys.dont_write_bytecode = _bytecode_setting


def version(artifact_id="prd"):
    return {"artifact_id": artifact_id, "version": 1, "sha256": "a" * 64}


def task(work_item_id="task-1", dependencies=None):
    return {"work_item_id": work_item_id, "dependencies": dependencies or [],
            "requirement_ids": ["R1"], "scope": ["src/main.py"],
            "expected_outputs": ["src/main.py"], "acceptance": ["Expected behavior passes"]}


def proposal(role="Architect", trigger="PRD_READY", output="ARCH_READY", mode="boss"):
    context = protocol.AttemptContext(mode, "run-1", "work-1", "evt-1", trigger,
                                      role, "host-root/role-1", (version(),), ("R1",), "attempt-1")
    result = {
        "schema_version": "2", "attempt_id": context.attempt_id, "run_id": context.run_id, "event_id": None,
        "causation_id": context.causation_id, "work_item_id": context.work_item_id,
        "issue_id": None, "agent_role": role, "agent_instance_id": context.agent_instance_id,
        "triggered_by_event": trigger, "think_decision": "PROCEED", "reasoning": "Inputs are sufficient",
        "publish_event": output, "input_versions": [version()],
        "payload": {"summary": "Complete", "content": {"requirement_ids": ["R1"]},
                    "artifact_refs": [{**version("result"), "path": "artifacts/result/v1.md"}],
                    "target_fix_instructions": None},
    }
    if output == "PLAN_READY":
        result["payload"]["content"]["tasks"] = [task()]
    return result, context


def reject(result):
    result["think_decision"] = "REJECT"
    result["issue_id"] = "issue-1"
    result["payload"]["artifact_refs"] = []
    result["payload"]["target_fix_instructions"] = [
        {"artifact_id": "prd", "requirement_id": "R1", "problem": "Missing acceptance", "acceptance": "Add measurable criteria"}]


def environment_event(name, mode, trigger=None):
    result, _ = proposal()
    result.update(event_id="evt-2", attempt_id=None, agent_role="Environment", agent_instance_id=None,
                  publish_event=name, triggered_by_event=trigger,
                  causation_id="evt-1" if trigger else None)
    result["payload"]["artifact_refs"] = []
    if name == "HUMAN_INTERVENTION_NEEDED":
        result["think_decision"] = "PAUSE"
    if name == "PLAN_READY":
        result["payload"]["content"]["tasks"] = [task()]
        result["payload"]["artifact_refs"] = [{**version("plan"), "path": "artifacts/plan/v1.md"}]
    return result


class RoutingTests(unittest.TestCase):
    def test_fixed_six_roles_and_declared_contracts(self):
        self.assertEqual(set(protocol.REGISTRY["roles"]),
                         {"ProductManager", "Architect", "ProjectManager", "Engineer", "QA", "Reviewer"})
        for name, role in protocol.REGISTRY["roles"].items():
            self.assertEqual(role["contract"], f"{name}.md")
            self.assertTrue((PACKAGE / "roles" / role["contract"]).is_file())

    def test_every_event_has_the_expected_producer_and_subscriber(self):
        expected = {
            "REQUIREMENT_SUBMITTED": ({"Environment"}, {"ProductManager"}),
            "PRD_READY": ({"ProductManager"}, {"Architect"}),
            "ARCH_READY": ({"Architect"}, {"ProjectManager"}),
            "PLAN_READY": ({"ProjectManager", "Environment"}, {"Reviewer"}),
            "PLAN_IMPORT_REQUESTED": ({"Environment"}, {"ProjectManager"}),
            "PLAN_VALIDATED": ({"Reviewer"}, {"Environment"}),
            "IMPLEMENTATION_REQUESTED": ({"Environment"}, {"Engineer"}),
            "CODE_READY": ({"Engineer"}, {"QA"}),
            "TEST_PASSED": ({"QA"}, {"Environment"}),
            "REVIEW_REQUESTED": ({"Environment"}, {"Reviewer"}),
            "REVIEW_PASSED": ({"Reviewer"}, {"Environment"}),
            "REVIEW_FINDINGS_RECORDED": ({"Reviewer"}, {"Environment"}),
            "PRD_REJECTED": ({"Architect", "ProjectManager", "Engineer", "QA", "Reviewer"}, {"ProductManager"}),
            "ARCH_REJECTED": ({"ProjectManager", "Engineer", "QA", "Reviewer"}, {"Architect"}),
            "PLAN_REJECTED": ({"Engineer", "QA", "Reviewer"}, {"ProjectManager"}),
            "CODE_REJECTED": ({"QA", "Reviewer"}, {"Engineer"}),
            "HUMAN_INTERVENTION_NEEDED": ({"ProductManager", "Architect", "ProjectManager", "Engineer", "QA", "Reviewer", "Environment"}, {"Environment"}),
            "RUN_COMPLETED": ({"Environment"}, {"Environment"}),
            "RUN_FAILED": ({"Environment"}, {"Environment"}),
            "RUN_RESUMED": ({"Environment"}, {"Environment"}),
        }
        self.assertEqual(set(protocol.REGISTRY["events"]), set(expected))
        for name, (producers, subscribers) in expected.items():
            event = protocol.REGISTRY["events"][name]
            self.assertEqual(set(event["producers"]), producers, name)
            self.assertEqual(set(event["subscribers"]), subscribers, name)
            for mode in event["modes"]:
                self.assertEqual(set(protocol.subscribers(name, mode)), subscribers, (name, mode))
                for producer in producers:
                    if producer == "Environment" or producer in protocol.REGISTRY["modes"][mode]["roles"]:
                        if name == "PLAN_READY" and producer == "Environment" and mode != "generate":
                            with self.assertRaises(protocol.ProtocolError):
                                protocol.validate_transition(name, producer, mode)
                        else:
                            protocol.validate_transition(name, producer, mode)
                for producer in {"Environment", *protocol.REGISTRY["roles"]} - producers:
                    with self.assertRaises(protocol.ProtocolError, msg=(name, producer, mode)):
                        protocol.validate_transition(name, producer, mode)

    def test_unknown_event_mode_and_no_subscriber_fail(self):
        for name, mode in [("UNKNOWN", "boss"), ("PRD_READY", "unknown")]:
            with self.assertRaises(protocol.ProtocolError):
                protocol.subscribers(name, mode)
        event = protocol.REGISTRY["events"]["PRD_READY"]
        original = event["subscribers"]
        try:
            event["subscribers"] = []
            with self.assertRaisesRegex(protocol.ProtocolError, "No legal subscriber"):
                protocol.subscribers("PRD_READY", "boss")
        finally:
            event["subscribers"] = original

    def test_plan_cannot_implement_or_test(self):
        for event in ("IMPLEMENTATION_REQUESTED", "CODE_READY", "CODE_REJECTED", "TEST_PASSED", "REVIEW_REQUESTED", "REVIEW_PASSED"):
            with self.assertRaises(protocol.ProtocolError):
                protocol.subscribers(event, "plan")

    def test_all_role_trigger_output_pairs(self):
        for role, config in protocol.REGISTRY["roles"].items():
            for trigger, outputs in config["transitions"].items():
                for output in outputs:
                    mode = "review" if output == "REVIEW_FINDINGS_RECORDED" else "generate" if trigger == "PLAN_IMPORT_REQUESTED" else "boss"
                    result, context = proposal(role, trigger, output, mode)
                    if output.endswith("_REJECTED"):
                        reject(result)
                    elif output == "HUMAN_INTERVENTION_NEEDED":
                        result["think_decision"] = "PAUSE"
                        result["payload"]["artifact_refs"] = []
                    with self.subTest(role=role, trigger=trigger, output=output):
                        protocol.validate_proposal(result, context)


class ProposalTests(unittest.TestCase):
    def test_valid_proposal_prepares_event_without_mutating_input(self):
        result, context = proposal()
        event = protocol.prepare_event(result, context, "evt-2")
        self.assertEqual(event["event_id"], "evt-2")
        self.assertIsNone(result["event_id"])

    def test_host_identity_and_claimed_inputs_are_not_model_assertions(self):
        for field in ("attempt_id", "run_id", "work_item_id", "causation_id", "triggered_by_event", "agent_role", "agent_instance_id"):
            result, context = proposal()
            result[field] = "forged"
            with self.assertRaises(protocol.ProtocolError, msg=field):
                protocol.validate_proposal(result, context)
        result, context = proposal()
        result["input_versions"][0]["version"] = 2
        with self.assertRaises(protocol.ProtocolError):
            protocol.validate_proposal(result, context)
        result, context = proposal()
        result["event_id"] = "model-assigned"
        with self.assertRaises(protocol.ProtocolError):
            protocol.validate_proposal(result, context)

    def test_role_must_subscribe_and_output_must_match_trigger(self):
        result, context = proposal("Architect", "CODE_READY")
        with self.assertRaises(protocol.ProtocolError):
            protocol.validate_proposal(result, context)
        result, context = proposal("Reviewer", "PLAN_READY", "REVIEW_PASSED")
        with self.assertRaises(protocol.ProtocolError):
            protocol.validate_proposal(result, context)

    def test_no_action_completes_delivery_without_broadcast(self):
        result, context = proposal()
        result.update(think_decision="NO_ACTION", publish_event=None)
        result["payload"]["artifact_refs"] = []
        self.assertIsNone(protocol.prepare_event(result, context, "unused"))
        result["publish_event"] = "ARCH_READY"
        with self.assertRaises(protocol.ProtocolError):
            protocol.validate_proposal(result, context)

    def test_reject_requires_issue_and_structured_affected_input(self):
        result, context = proposal(output="PRD_REJECTED")
        reject(result)
        protocol.validate_proposal(result, context)
        for field in ("issue_id", "target_fix_instructions", "artifact_id", "requirement_id", "problem", "acceptance"):
            broken = deepcopy(result)
            if field == "issue_id": broken[field] = None
            elif field == "target_fix_instructions": broken["payload"][field] = None
            elif field in ("artifact_id", "requirement_id"): broken["payload"]["target_fix_instructions"][0][field] = "unrelated"
            else: del broken["payload"]["target_fix_instructions"][0][field]
            with self.assertRaises(protocol.ProtocolError, msg=field):
                protocol.validate_proposal(broken, context)

    def test_pause_and_proceed_decisions_cannot_impersonate_each_other(self):
        result, context = proposal(output="HUMAN_INTERVENTION_NEEDED")
        result["think_decision"] = "PAUSE"
        result["payload"]["artifact_refs"] = []
        protocol.validate_proposal(result, context)
        result["publish_event"] = "ARCH_READY"
        with self.assertRaises(protocol.ProtocolError): protocol.validate_proposal(result, context)
        result["think_decision"] = "PROCEED"
        result["publish_event"] = "HUMAN_INTERVENTION_NEEDED"
        with self.assertRaises(protocol.ProtocolError): protocol.validate_proposal(result, context)

    def test_review_only_reports_findings_without_fix_routing(self):
        for output in ("REVIEW_PASSED", "REVIEW_FINDINGS_RECORDED"):
            result, context = proposal("Reviewer", "REVIEW_REQUESTED", output, "review")
            protocol.validate_proposal(result, context)
            self.assertEqual(protocol.subscribers(output, "review"), ("Environment",))
        for output in ("PRD_REJECTED", "ARCH_REJECTED", "PLAN_REJECTED", "CODE_REJECTED"):
            result, context = proposal("Reviewer", "REVIEW_REQUESTED", output, "review")
            reject(result)
            with self.assertRaises(protocol.ProtocolError): protocol.validate_proposal(result, context)
        result, context = proposal(mode="review")
        with self.assertRaises(protocol.ProtocolError): protocol.validate_proposal(result, context)

    def test_closed_payload_version_hash_and_path_validation(self):
        result, context = proposal()
        bad_values = [
            ("extra", lambda p: p.update(extra=True)),
            ("payload extra", lambda p: p["payload"].update(extra=True)),
            ("content extra", lambda p: p["payload"]["content"].update(extra=True)),
            ("empty requirements", lambda p: p["payload"]["content"].update(requirement_ids=[])),
            ("wrong content", lambda p: p["payload"].update(content=[])),
            ("invalid hash", lambda p: p["payload"]["artifact_refs"][0].update(sha256="incorrect")),
            ("bool version", lambda p: p["payload"]["artifact_refs"][0].update(version=True)),
            ("zero version", lambda p: p["payload"]["artifact_refs"][0].update(version=0)),
            ("long reasoning", lambda p: p.update(reasoning="x" * 51)),
            ("unknown event", lambda p: p.update(publish_event="UNKNOWN")),
            ("unknown decision", lambda p: p.update(think_decision="SUCCESS")),
            ("wrong schema", lambda p: p.update(schema_version="3")),
        ]
        for label, mutate in bad_values:
            broken = deepcopy(result)
            mutate(broken)
            with self.assertRaises(protocol.ProtocolError, msg=label): protocol.validate_proposal(broken, context)
        for path in ("../escape", "dir/../../escape", "C:/absolute", "/absolute", "\\absolute", "dir\\..\\escape"):
            broken = deepcopy(result)
            broken["payload"]["artifact_refs"][0]["path"] = path
            with self.assertRaises(protocol.ProtocolError, msg=path): protocol.validate_proposal(broken, context)
        result["payload"]["artifact_refs"][0]["path"] = "artifacts/繁體 中文/v1.md"
        protocol.validate_proposal(result, context)

    def test_unknown_schema_keywords_fail_even_in_unused_branch(self):
        with self.assertRaisesRegex(protocol.ProtocolError, "Unsupported schema keywords"):
            protocol.validate_schema("valid", {"anyOf": [{"type": "string"}, {"type": "integer", "maximum": 3}]})

    def test_duplicate_artifact_references_fail(self):
        result, context = proposal()
        result["payload"]["artifact_refs"] *= 2
        with self.assertRaises(protocol.ProtocolError): protocol.validate_proposal(result, context)

    def test_requirement_ids_are_unique_and_match_trusted_current_prd(self):
        result, context = proposal("ProductManager", "REQUIREMENT_SUBMITTED", "PRD_READY")
        result["payload"]["content"]["requirement_ids"] = ["R1", "R1"]
        with self.assertRaises(protocol.ProtocolError): protocol.validate_proposal(result, context)
        for role, trigger, output in [("Architect", "PRD_READY", "ARCH_READY"),
                                      ("ProjectManager", "ARCH_READY", "PLAN_READY")]:
            result, context = proposal(role, trigger, output)
            result["payload"]["content"]["requirement_ids"] = ["UNKNOWN"]
            with self.assertRaisesRegex(protocol.ProtocolError, "current PRD"):
                protocol.validate_proposal(result, context)

    def test_qa_rejection_can_only_attach_its_test_proposal(self):
        result, context = proposal("QA", "CODE_READY", "CODE_REJECTED")
        reject(result)
        result["payload"]["artifact_refs"] = [{**version("test-proposal:work-1"), "path": "artifacts/test-proposal/v1.py"}]
        protocol.validate_proposal(result, context)
        for artifact_id in ("code", "prd", "test-proposal:another-task"):
            broken = deepcopy(result)
            broken["payload"]["artifact_refs"][0]["artifact_id"] = artifact_id
            with self.assertRaises(protocol.ProtocolError, msg=artifact_id): protocol.validate_proposal(broken, context)
        broken, other = proposal("Reviewer", "REVIEW_REQUESTED", "CODE_REJECTED")
        reject(broken)
        broken["payload"]["artifact_refs"] = result["payload"]["artifact_refs"]
        with self.assertRaises(protocol.ProtocolError): protocol.validate_proposal(broken, other)
        result["publish_event"] = "PRD_REJECTED"
        with self.assertRaises(protocol.ProtocolError): protocol.validate_proposal(result, context)

    def test_json_schema_integer_uses_numeric_value_and_rejects_bool_or_fraction(self):
        result, context = proposal()
        result["payload"]["artifact_refs"][0]["version"] = 1.0
        protocol.validate_proposal(result, context)
        for value in (True, 0.0, 1.5, float("inf"), float("nan")):
            result["payload"]["artifact_refs"][0]["version"] = value
            with self.assertRaises(protocol.ProtocolError, msg=value): protocol.validate_proposal(result, context)


class TaskAndEnvironmentTests(unittest.TestCase):
    def test_recovery_control_event_requires_environment_pause_causation_and_metadata(self):
        event = environment_event("RUN_RESUMED", "boss", "HUMAN_INTERVENTION_NEEDED")
        event["payload"]["content"]["resume"] = {"attempt_id": "attempt-1", "delivery_id": "delivery-1", "request_id": "request-1", "evidence_sha256": "a" * 64}
        protocol.validate_environment_event(event, "boss")
        for key in ("attempt_id", "delivery_id", "request_id", "evidence_sha256"):
            broken = deepcopy(event)
            del broken["payload"]["content"]["resume"][key]
            with self.assertRaises(protocol.ProtocolError): protocol.validate_environment_event(broken, "boss")
        broken = deepcopy(event)
        broken["triggered_by_event"] = None
        with self.assertRaises(protocol.ProtocolError): protocol.validate_environment_event(broken, "boss")
        result, context = proposal()
        result["payload"]["content"]["resume"] = event["payload"]["content"]["resume"]
        with self.assertRaises(protocol.ProtocolError): protocol.validate_proposal(result, context)
        event["publish_event"] = "RUN_FAILED"
        with self.assertRaises(protocol.ProtocolError): protocol.validate_environment_event(event, "boss")

    def test_plan_requires_complete_machine_readable_tasks(self):
        result, context = proposal("ProjectManager", "ARCH_READY", "PLAN_READY")
        result["payload"]["content"]["tasks"].append(task("task-2", ["task-1"]))
        protocol.validate_proposal(result, context)
        for field in task():
            broken = deepcopy(result)
            del broken["payload"]["content"]["tasks"][0][field]
            with self.assertRaises(protocol.ProtocolError, msg=field): protocol.validate_proposal(broken, context)
        del result["payload"]["content"]["tasks"]
        with self.assertRaises(protocol.ProtocolError): protocol.validate_proposal(result, context)

    def test_task_dependency_errors(self):
        cases = [[task(), task()], [task("task-1", ["unknown"])],
                 [task("task-1", ["task-1"])],
                 [task("task-1", ["task-2"]), task("task-2", ["task-1"])],
                 [task(), task("task-2", ["task-1", "task-1"])]]
        for tasks in cases:
            result, context = proposal("ProjectManager", "ARCH_READY", "PLAN_READY")
            result["payload"]["content"]["tasks"] = tasks
            with self.assertRaises(protocol.ProtocolError, msg=tasks): protocol.validate_proposal(result, context)
        result, context = proposal("ProjectManager", "ARCH_READY", "PLAN_READY")
        result["payload"]["content"]["tasks"][0]["requirement_ids"] = ["UNKNOWN"]
        with self.assertRaises(protocol.ProtocolError): protocol.validate_proposal(result, context)

    def test_environment_initial_import_and_control_events(self):
        pairs = [("REQUIREMENT_SUBMITTED", "plan", None), ("REQUIREMENT_SUBMITTED", "boss", None),
                 ("PLAN_READY", "generate", None), ("REVIEW_REQUESTED", "review", None),
                 ("IMPLEMENTATION_REQUESTED", "boss", "PLAN_VALIDATED"),
                 ("IMPLEMENTATION_REQUESTED", "generate", "PLAN_VALIDATED"),
                 ("REVIEW_REQUESTED", "boss", "TEST_PASSED"),
                 ("HUMAN_INTERVENTION_NEEDED", "review", None),
                 ("RUN_FAILED", "plan", None), ("RUN_COMPLETED", "boss", "REVIEW_PASSED")]
        for name, mode, trigger in pairs:
            protocol.validate_environment_event(environment_event(name, mode, trigger), mode)

    def test_environment_cannot_skip_plan_or_test_gate_or_import_in_plan_mode(self):
        for name, mode, trigger in [("IMPLEMENTATION_REQUESTED", "boss", None),
                                    ("REVIEW_REQUESTED", "boss", "CODE_READY"),
                                    ("PLAN_READY", "plan", None),
                                    ("REQUIREMENT_SUBMITTED", "generate", None)]:
            with self.assertRaises(protocol.ProtocolError, msg=(name, mode, trigger)):
                protocol.validate_environment_event(environment_event(name, mode, trigger), mode)
        result = environment_event("PLAN_READY", "generate")
        result["payload"]["content"]["tasks"] = []
        with self.assertRaises(protocol.ProtocolError): protocol.validate_environment_event(result, "generate")

    def test_completion_requires_mode_specific_current_evidence(self):
        for mode in ("plan", "generate", "review", "boss"):
            self.assertFalse(protocol.can_complete(mode))
        self.assertTrue(protocol.can_complete("plan", planning_validated=True))
        self.assertTrue(protocol.can_complete("review", review_complete=True, unresolved_issues=2))
        for mode in ("generate", "boss"):
            full = dict(planning_validated=True, implementation_complete=True, tests_passed=True, review_complete=True)
            self.assertTrue(protocol.can_complete(mode, **full))
            for missing in full:
                self.assertFalse(protocol.can_complete(mode, **{**full, missing: False}))
            self.assertFalse(protocol.can_complete(mode, **full, unresolved_issues=1))
            self.assertFalse(protocol.can_complete(mode, **full, active_attempts=1))


if __name__ == "__main__":
    unittest.main()
