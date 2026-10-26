import json

import pytest

from app.errors import GatewayError
from app.web_audit.recipes import ROOT, catalog, compile_plan
from app.web_audit.runner import AuditRunner
from app.web_audit.surface import observe
from tests.unit.test_web_audit_runner import Browser


async def test_feature_selection_is_specific_and_all_native_skills_exist(tmp_path):
    for recipe in catalog().values():
        for skill in recipe["skills"]:
            assert (ROOT / "harness/skills" / skill / "SKILL.md").is_file(), skill
    browser = Browser(tmp_path)
    runner = AuditRunner(browser, "a")
    try:
        runner.queue.start()
        response = await browser.action("a", "get", "/api/items?id=1")
        observe(runner.queue, response["evidence_id"])
        first = compile_plan(runner.queue)
        assert "hunt-idor" in first["skills_to_load"]
        assert "hunt-graphql" not in first["skills_to_load"]
        assert compile_plan(runner.queue)["required_task_ids"] == first["required_task_ids"]
    finally:
        browser.audit.close()


def test_custom_recipe_cannot_add_a_shell_runner(tmp_path):
    recipe = next(iter(catalog().values())).copy()
    recipe.update(id="bad-runner", runner="bash")
    (tmp_path / "custom.json").write_text(json.dumps({"schema_version": 1, "recipes": [recipe]}))
    with pytest.raises(GatewayError):
        catalog(tmp_path)
