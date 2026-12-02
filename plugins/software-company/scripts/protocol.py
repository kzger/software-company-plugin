"""Validate role proposals and route events without model or storage access."""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
import json
import math
from pathlib import Path
import re
from typing import Any


PACKAGE = Path(__file__).resolve().parents[1]
REGISTRY = json.loads((PACKAGE / "roles/registry.json").read_text(encoding="utf-8"))
SCHEMA = json.loads((PACKAGE / "schemas/protocol.schema.json").read_text(encoding="utf-8"))


class ProtocolError(ValueError):
    """Invalid schema, envelope, identity, or workflow transition."""


def _check_schema(schema: dict[str, Any]) -> None:
    supported = {
        "$schema", "$defs", "$ref", "title", "type", "const", "enum",
        "properties", "required", "additionalProperties", "items", "minItems",
        "minLength", "maxLength", "pattern", "minimum", "anyOf", "uniqueItems",
    }
    unknown = set(schema) - supported
    if unknown:
        raise ProtocolError(f"Unsupported schema keywords: {sorted(unknown)}")
    if schema.get("additionalProperties", False) is not False:
        raise ProtocolError("Only closed object schemas are supported")
    for key in ("properties", "$defs"):
        for child in schema.get(key, {}).values():
            _check_schema(child)
    for key in ("items",):
        if key in schema:
            _check_schema(schema[key])
    for child in schema.get("anyOf", []):
        _check_schema(child)


def validate_schema(value: Any, schema: dict[str, Any] | None = None) -> None:
    """Apply the complete, closed subset used by protocol.schema.json.

    Unsupported keywords fail before validation, including on unvisited branches.
    This is not a general JSON Schema implementation.
    """
    root = SCHEMA if schema is None else schema
    _check_schema(root)

    def visit(item: Any, rule: dict[str, Any], path: str) -> None:
        if "$ref" in rule:
            ref = rule["$ref"]
            if not ref.startswith("#/$defs/") or ref.count("/") != 2:
                raise ProtocolError(f"Unsupported schema reference: {ref}")
            try:
                visit(item, root["$defs"][ref.split("/")[-1]], path)
            except KeyError as exc:
                raise ProtocolError(f"Unknown schema reference: {ref}") from exc
        if "anyOf" in rule:
            for branch in rule["anyOf"]:
                try:
                    visit(item, branch, path)
                    break
                except ProtocolError:
                    continue
            else:
                raise ProtocolError(f"{path}: no anyOf branch matched")
        types = rule.get("type", [])
        if isinstance(types, str):
            types = [types]
        matches = {
            "object": isinstance(item, dict),
            "array": isinstance(item, list),
            "string": isinstance(item, str),
            "integer": (isinstance(item, int) and not isinstance(item, bool)) or
                       (isinstance(item, float) and math.isfinite(item) and item.is_integer()),
            "null": item is None,
            "boolean": isinstance(item, bool),
        }
        if set(types) - set(matches):
            raise ProtocolError(f"{path}: unsupported schema type")
        if types and not any(matches[t] for t in types):
            raise ProtocolError(f"{path}: expected {types}")
        if "const" in rule and (type(item) is not type(rule["const"]) or item != rule["const"]):
            raise ProtocolError(f"{path}: invalid constant")
        if "enum" in rule and not any(type(item) is type(v) and item == v for v in rule["enum"]):
            raise ProtocolError(f"{path}: invalid enum value")
        if isinstance(item, dict):
            properties = rule.get("properties", {})
            if "properties" in rule:
                missing = set(rule.get("required", [])) - set(item)
                extra = set(item) - set(properties)
                if missing or (rule.get("additionalProperties") is False and extra):
                    raise ProtocolError(f"{path}: missing {sorted(missing)}, extra {sorted(extra)}")
                for key, child in item.items():
                    if key in properties:
                        visit(child, properties[key], f"{path}.{key}")
        if isinstance(item, list):
            if len(item) < rule.get("minItems", 0):
                raise ProtocolError(f"{path}: too few items")
            if rule.get("uniqueItems") and any(child in item[:index] for index, child in enumerate(item)):
                raise ProtocolError(f"{path}: duplicate items")
            if "items" in rule:
                for index, child in enumerate(item):
                    visit(child, rule["items"], f"{path}[{index}]")
        if isinstance(item, str):
            if len(item) < rule.get("minLength", 0) or len(item) > rule.get("maxLength", len(item)):
                raise ProtocolError(f"{path}: invalid length")
            if "pattern" in rule and re.search(rule["pattern"], item) is None:
                raise ProtocolError(f"{path}: invalid pattern")
        if isinstance(item, (int, float)) and not isinstance(item, bool) and item < rule.get("minimum", item):
            raise ProtocolError(f"{path}: below minimum")

    visit(value, root, "$")


def _mode(mode: str) -> dict[str, Any]:
    try:
        return REGISTRY["modes"][mode]
    except KeyError as exc:
        raise ProtocolError(f"Unknown mode: {mode}") from exc


def subscribers(event_type: str, mode: str) -> tuple[str, ...]:
    """Return legal recipients; control events explicitly go to Environment."""
    config = _mode(mode)
    try:
        event = REGISTRY["events"][event_type]
    except KeyError as exc:
        raise ProtocolError(f"Unknown event: {event_type}") from exc
    if mode not in event["modes"]:
        raise ProtocolError(f"Event {event_type} is outside mode {mode}")
    recipients = tuple(r for r in event["subscribers"] if r == "Environment" or r in config["roles"])
    if not recipients:
        raise ProtocolError(f"No legal subscriber for {event_type} in {mode}")
    return recipients


def validate_transition(event_type: str, producer: str, mode: str) -> tuple[str, ...]:
    recipients = subscribers(event_type, mode)
    event = REGISTRY["events"][event_type]
    if producer not in event["producers"]:
        raise ProtocolError(f"Illegal producer {producer} for {event_type}")
    if producer in event.get("producer_modes", {}) and mode not in event["producer_modes"][producer]:
        raise ProtocolError(f"Producer {producer} cannot publish {event_type} in {mode}")
    if producer != "Environment" and producer not in _mode(mode)["roles"]:
        raise ProtocolError(f"Role {producer} is outside mode {mode}")
    return recipients


@dataclass(frozen=True)
class AttemptContext:
    """Trusted host and claimed-delivery data; never construct from a proposal."""

    mode: str
    run_id: str
    work_item_id: str
    causation_id: str
    triggered_by_event: str
    agent_role: str
    agent_instance_id: str
    input_versions: tuple[dict[str, Any], ...]
    requirement_ids: tuple[str, ...]
    attempt_id: str
    schema_version: str = "2"
    import_only: bool = False


def validate_proposal(proposal: dict[str, Any], context: AttemptContext) -> None:
    """Validate syntax, host identity, subscriptions, decision, and outputs."""
    validate_schema(proposal)
    if context.schema_version != "2" or not context.attempt_id:
        raise ProtocolError("Role proposals require a nonempty trusted v2 attempt identity")
    if "resume" in proposal["payload"]["content"]:
        raise ProtocolError("Roles cannot author Environment recovery metadata")
    if proposal["event_id"] is not None:
        raise ProtocolError("Proposal event_id must be null; Environment assigns it")
    for field in ("schema_version", "attempt_id", "run_id", "work_item_id", "causation_id", "triggered_by_event", "agent_role", "agent_instance_id"):
        if proposal[field] != getattr(context, field):
            raise ProtocolError(f"Proposal does not match trusted attempt: {field}")
    if not context.agent_instance_id or context.agent_role not in REGISTRY["roles"]:
        raise ProtocolError("Missing host identity or unknown role")
    if proposal["input_versions"] != list(context.input_versions):
        raise ProtocolError("Input versions do not match claimed delivery")
    requirements = proposal["payload"]["content"]["requirement_ids"]
    bootstrap = not context.requirement_ids and (
        (context.agent_role == "ProductManager" and context.triggered_by_event == "REQUIREMENT_SUBMITTED")
        or context.import_only)
    if not requirements and not (bootstrap and proposal["think_decision"] in {"PAUSE", "NO_ACTION"}):
        raise ProtocolError("Only an undecided bootstrap may pause or decline with no requirement IDs")
    if context.import_only and (context.mode != "generate" or context.agent_role != "ProjectManager" or context.triggered_by_event not in {"PLAN_IMPORT_REQUESTED", "PLAN_REJECTED"}):
        raise ProtocolError("Import-only context is restricted to Generate plan conversion")
    if context.agent_role != "ProductManager" and not context.import_only and set(requirements) != set(context.requirement_ids):
        raise ProtocolError("Declared requirements do not match the current PRD")
    for field, versions in (("input_versions", proposal["input_versions"]), ("artifact_refs", proposal["payload"]["artifact_refs"])):
        ids = [version["artifact_id"] for version in versions]
        if len(ids) != len(set(ids)):
            raise ProtocolError(f"Duplicate artifact in {field}")
    if context.agent_role not in subscribers(context.triggered_by_event, context.mode):
        raise ProtocolError("Role is not subscribed to claimed trigger")
    event = proposal["publish_event"]
    decision = proposal["think_decision"]
    fixes = proposal["payload"]["target_fix_instructions"]
    refs = proposal["payload"]["artifact_refs"]
    if decision == "NO_ACTION":
        if event is not None or fixes is not None or refs or proposal["issue_id"] is not None or "tasks" in proposal["payload"]["content"]:
            raise ProtocolError("NO_ACTION must not publish, revise, or reject")
        return
    if event is None:
        raise ProtocolError("Active decisions require an event")
    if context.import_only and event not in {"PLAN_READY", "HUMAN_INTERVENTION_NEEDED"}:
        raise ProtocolError("Import-only conversion may not change product or architecture")
    validate_transition(event, context.agent_role, context.mode)
    outputs = REGISTRY["roles"][context.agent_role]["transitions"].get(context.triggered_by_event, [])
    if event not in outputs:
        raise ProtocolError("Output is illegal for the claimed trigger")
    if decision == "REJECT":
        if not event.endswith("_REJECTED") or not proposal["issue_id"] or not fixes:
            raise ProtocolError("REJECT requires issue and fixes")
        if refs:
            prefix = REGISTRY["roles"][context.agent_role].get("rejection_artifact_prefixes", {}).get(event)
            if prefix is None or len(refs) != 1 or refs[0]["artifact_id"] != prefix + context.work_item_id:
                raise ProtocolError("Only QA CODE_REJECTED may attach its task test proposal")
        inputs = {v["artifact_id"] for v in context.input_versions}
        requirements = proposal["payload"]["content"]["requirement_ids"]
        if any(fix["artifact_id"] not in inputs or fix["requirement_id"] not in requirements for fix in fixes):
            raise ProtocolError("Fix must identify an input artifact and declared requirement")
    elif decision == "PAUSE":
        if event != "HUMAN_INTERVENTION_NEEDED" or fixes is not None or refs:
            raise ProtocolError("PAUSE requires HUMAN_INTERVENTION_NEEDED only")
    elif event.endswith("_REJECTED") or event == "HUMAN_INTERVENTION_NEEDED" or fixes is not None:
        raise ProtocolError("PROCEED cannot reject or pause")
    if decision == "PROCEED" and not refs:
        raise ProtocolError("Completed role action must reference its artifact")
    tasks = proposal["payload"]["content"].get("tasks")
    if event == "PLAN_READY":
        if not tasks:
            raise ProtocolError("PLAN_READY requires a machine-readable task manifest")
        validate_tasks(tasks)
        requirements = set(proposal["payload"]["content"]["requirement_ids"])
        if any(set(task["requirement_ids"]) - requirements for task in tasks):
            raise ProtocolError("Task references an undeclared requirement")
    elif tasks is not None:
        raise ProtocolError("Only PLAN_READY may define tasks")


def validate_tasks(tasks: list[dict[str, Any]]) -> None:
    """Reject duplicate IDs, unknown dependencies, and dependency cycles."""
    if not tasks:
        raise ProtocolError("Task manifest must not be empty")
    by_id = {task["work_item_id"]: task for task in tasks}
    if len(by_id) != len(tasks):
        raise ProtocolError("Duplicate task ID")
    pending = set(by_id)
    completed: set[str] = set()
    for task in tasks:
        if len(task["dependencies"]) != len(set(task["dependencies"])):
            raise ProtocolError("Duplicate task dependency")
        if set(task["dependencies"]) - set(by_id):
            raise ProtocolError("Unknown task dependency")
    while pending:
        ready = {task_id for task_id in pending if set(by_id[task_id]["dependencies"]) <= completed}
        if not ready:
            raise ProtocolError("Cyclic task dependency")
        completed.update(ready)
        pending.difference_update(ready)


def prepare_event(proposal: dict[str, Any], context: AttemptContext, event_id: str) -> dict[str, Any] | None:
    """Create an uncommitted event; NO_ACTION produces no broadcast.

    The caller must verify hashes, versions, paths, and completion evidence and
    persist this event atomically with delivery completion (T3 responsibility).
    """
    validate_proposal(proposal, context)
    if proposal["think_decision"] == "NO_ACTION":
        return None
    if not isinstance(event_id, str) or not event_id.strip():
        raise ProtocolError("Environment must assign a nonempty event ID")
    event = deepcopy(proposal)
    event["event_id"] = event_id
    validate_schema(event)
    return event


def validate_environment_event(event: dict[str, Any], mode: str) -> None:
    """Validate a dispatcher event; persistence must enforce its evidence gate."""
    validate_schema(event)
    if event["agent_role"] != "Environment" or event["attempt_id"] is not None or event["agent_instance_id"] is not None or not event["event_id"]:
        raise ProtocolError("Environment event requires an assigned ID and no model identity")
    name = event["publish_event"]
    validate_transition(name, "Environment", mode)
    if event["payload"]["target_fix_instructions"] is not None:
        raise ProtocolError("Environment does not author role fixes")
    expected_decision = "PAUSE" if name == "HUMAN_INTERVENTION_NEEDED" else "PROCEED"
    if event["think_decision"] != expected_decision:
        raise ProtocolError("Invalid environment decision")
    trigger = event["triggered_by_event"]
    resume = event["payload"]["content"].get("resume")
    if name == "RUN_RESUMED":
        if resume is None or trigger != "HUMAN_INTERVENTION_NEEDED" or event["payload"]["artifact_refs"]:
            raise ProtocolError("RUN_RESUMED requires pause causation and recovery metadata only")
    elif resume is not None:
        raise ProtocolError("Only RUN_RESUMED may carry recovery metadata")
    if trigger is not None:
        subscribers(trigger, mode)
        if not event["causation_id"]:
            raise ProtocolError("Triggered events require causation_id")
    if name == "REQUIREMENT_SUBMITTED" and trigger is not None:
        raise ProtocolError("Requirement submission is an initial event")
    if name == "PLAN_IMPORT_REQUESTED" and (mode != "generate" or trigger is not None):
        raise ProtocolError("Plan import conversion is an initial Generate-only event")
    if name == "PLAN_READY":
        if mode != "generate" or trigger is not None:
            raise ProtocolError("Environment may only import a Generate plan")
        tasks = event["payload"]["content"].get("tasks")
        if not tasks or not event["payload"]["artifact_refs"]:
            raise ProtocolError("Imported plans require tasks and artifacts")
        validate_tasks(tasks)
        requirements = set(event["payload"]["content"]["requirement_ids"])
        if any(set(task["requirement_ids"]) - requirements for task in tasks):
            raise ProtocolError("Task references an undeclared requirement")
    elif "tasks" in event["payload"]["content"]:
        raise ProtocolError("Only PLAN_READY may define tasks")
    if name == "IMPLEMENTATION_REQUESTED" and trigger != "PLAN_VALIDATED":
        raise ProtocolError("Implementation requires a validated plan")
    if name == "REVIEW_REQUESTED" and trigger != (None if mode == "review" else "TEST_PASSED"):
        raise ProtocolError("Delivery review requires passed tests; Review starts directly")


def can_complete(
    mode: str, *, planning_validated: bool = False,
    implementation_complete: bool = False, tests_passed: bool = False,
    review_complete: bool = False, unresolved_issues: int = 0,
    active_attempts: int = 0,
) -> bool:
    """Evaluate trusted CURRENT-version evidence, not queue emptiness.

    Review findings count as review_complete only in review mode. For delivery
    modes the caller must supply a passing final review covering all artifacts.
    """
    _mode(mode)
    if active_attempts or (unresolved_issues and mode != "review"):
        return False
    if mode == "review":
        return review_complete
    if mode == "plan":
        return planning_validated
    return planning_validated and implementation_complete and tests_passed and review_complete
