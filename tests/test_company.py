"""Check the files and discovery contract of the local Codex App plugin."""

import ast
import json
from pathlib import Path
import re
import unittest


ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / "plugins/software-company"
SKILL = PACKAGE / "skills/software-company"
MODES = {"plan", "generate", "review", "boss"}


class PackageTests(unittest.TestCase):
    def test_marketplace_resolves_local_app_plugin(self):
        marketplace = json.loads((ROOT / ".agents/plugins/marketplace.json").read_text(encoding="utf-8"))
        manifest = json.loads((PACKAGE / "plugin.json").read_text(encoding="utf-8"))
        entry = next(item for item in marketplace["plugins"] if item["name"] == manifest["name"])
        self.assertEqual(entry["source"]["source"], "local")
        self.assertEqual((ROOT / entry["source"]["path"]).resolve(), PACKAGE)
        self.assertEqual(entry["policy"]["installation"], "AVAILABLE")
        self.assertIs(manifest["extensions"]["com.openai"]["requires_local_executor"], True)

    def test_skill_workflow_references_are_packaged(self):
        content = (SKILL / "SKILL.md").read_text(encoding="utf-8")
        metadata = content.split("---", 2)[1]
        self.assertIn(f"name: {SKILL.name}", metadata)
        references = set(re.findall(r"\]\((references/[^)]+\.md)(?:#[\w-]+)?\)", content))
        self.assertEqual(references, {"references/plan.md", "references/delivery.md", "references/boss.md", "references/dispatcher.md"})
        for target in references:
            self.assertTrue((SKILL / target).is_file(), target)

    def test_each_mode_is_a_discoverable_skill_linking_to_one_workflow(self):
        for mode in sorted(MODES):
            name = f"software-company-{mode}"
            path = SKILL.parent / name / "SKILL.md"
            with self.subTest(mode=mode):
                content = path.read_text(encoding="utf-8")
                metadata = content.split("---", 2)[1].splitlines()
                self.assertIn(f"name: {name}", metadata)
                self.assertTrue(any(line.startswith("description: ") for line in metadata))
                links = re.findall(r"\]\(([^)]+\.md)\)", content)
                self.assertEqual(len(links), 1)
                self.assertEqual((path.parent / links[0]).resolve(), (SKILL / "SKILL.md").resolve())

    def test_plugin_contains_exact_release_source_files(self):
        packaged_files = set()
        for file in PACKAGE.rglob("*"):
            if file.is_file():
                packaged_files.add(file.relative_to(PACKAGE).as_posix())
        self.assertEqual(packaged_files, {
            "plugin.json",
            "AGENTS.md",
            "skills/AGENTS.md",
            "skills/software-company/AGENTS.md",
            "skills/software-company/SKILL.md",
            "skills/software-company/references/plan.md",
            "skills/software-company/references/delivery.md",
            "skills/software-company/references/boss.md",
            "skills/software-company/references/dispatcher.md",
            "roles/AGENTS.md",
            "roles/registry.json",
            "roles/ProductManager.md",
            "roles/Architect.md",
            "roles/ProjectManager.md",
            "roles/Engineer.md",
            "roles/QA.md",
            "roles/Reviewer.md",
            "schemas/AGENTS.md",
            "schemas/protocol.schema.json",
            "scripts/AGENTS.md",
            "scripts/protocol.py",
            "scripts/environment.py",
            "scripts/README.md",
            *(f"skills/software-company-{mode}/SKILL.md" for mode in MODES),
        })

    def test_all_packaged_markdown_links_resolve_inside_package(self):
        for file in PACKAGE.rglob("*.md"):
            content = file.read_text(encoding="utf-8")
            for link in re.findall(r"\[[^\]]+\]\(([^)]+)\)", content):
                if link.startswith(("https://", "http://")):
                    continue
                target, _, fragment = link.partition("#")
                resolved = (file.parent / target).resolve() if target else file.resolve()
                with self.subTest(file=file.relative_to(PACKAGE), link=link):
                    self.assertTrue(resolved.is_relative_to(PACKAGE.resolve()))
                    self.assertTrue(resolved.is_file())
                    if fragment:
                        headings = re.findall(r"^#{1,6}\s+(.+)$", resolved.read_text(encoding="utf-8"), flags=re.MULTILINE)
                        anchors = {re.sub(r"[^\w\s-]", "", heading).lower().replace(" ", "-") for heading in headings}
                        self.assertIn(fragment, anchors)

    def test_documented_json_requests_match_real_public_api(self):
        dispatcher = (SKILL / "references/dispatcher.md").read_text(encoding="utf-8") + "\n" + (PACKAGE / "scripts/README.md").read_text(encoding="utf-8")
        module = ast.parse((PACKAGE / "scripts/environment.py").read_text(encoding="utf-8"))
        environment = next(item for item in module.body if isinstance(item, ast.ClassDef) and item.name == "Environment")
        methods = {item.name: item for item in environment.body if isinstance(item, ast.FunctionDef)}
        operations = set()
        for block in re.findall(r"```json\s*\n(.*?)\n```", dispatcher, flags=re.DOTALL):
            request = json.loads(block)
            if "operation" not in request:
                continue
            operation = request["operation"]
            operations.add(operation)
            method = methods["create" if operation == "init" else operation]
            parameters = [parameter.arg for parameter in method.args.args][1:]
            fields = set(request) - {"operation"}
            if operation != "init":
                fields -= {"workspace", "run_id"}
            required = set(parameters[:len(parameters) - len(method.args.defaults)])
            with self.subTest(operation=operation):
                self.assertTrue({"workspace", "run_id"} <= set(request))
                self.assertTrue(fields <= set(parameters), fields - set(parameters))
                self.assertTrue(required <= fields, required - fields)
        self.assertTrue({"init", "pending", "claim", "bind", "prepare_dispatch", "record_turn", "stage", "stage_source", "resume_host_pause"} <= operations)


if __name__ == "__main__":
    unittest.main()
