import asyncio
import hashlib
import json
from pathlib import Path

import pytest

from app.errors import GatewayError
from app.skill_readiness import SkillReadiness, bundle_version

ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize(
    "payload",
    [
        [],
        None,
        3,
        "bad",
        {"owned-check": []},
        {"owned-check": {"state": "passed", "version": "a" * 64, "cases": "2"}},
    ],
)
async def test_malformed_receipts_do_not_block_startup_and_are_preserved(tmp_path, payload):
    readiness, bundle = laboratory(tmp_path)
    readiness.directory.mkdir()
    path = readiness.directory / "receipts.json"
    original = json.dumps(payload).encode()
    path.write_bytes(original)
    loaded = SkillReadiness(readiness.root, personal=[], directory=readiness.directory)
    assert loaded.receipt_warning and not loaded.running and loaded.receipts == {}
    assert path.read_bytes() == original
    await loaded.start("owned-check", bundle_version(bundle))
    await loaded.close()
    assert loaded.receipts["owned-check"]["state"] == "passed"
    backups = list(readiness.directory.glob("receipts.quarantine-*.json"))
    assert len(backups) == 1 and backups[0].read_bytes() == original


def laboratory(tmp_path):
    root = tmp_path / "source"
    bundle = root / "harness/skills/owned-check"
    (bundle / "scripts").mkdir(parents=True)
    (bundle / "SKILL.md").write_text(
        '---\nname: owned-check\ndescription: "A synthetic local evaluation"\n---\n'
        "Check owned fixtures.\n"
    )
    script = bundle / "scripts/local_lab.py"
    script.write_text(
        "import unittest\nclass Controls(unittest.TestCase):\n"
        " def test_positive(self): self.assertTrue(1 == 1)\n"
        " def test_negative(self): self.assertFalse(1 == 2)\n"
        "if __name__ == '__main__': unittest.main()\n"
    )
    (root / "harness/skill-labs.json").write_text(
        json.dumps(
            {
                "owned-check": {
                    "sha256": hashlib.sha256(script.read_bytes()).hexdigest(),
                    "minimum_cases": 2,
                    "dependencies": ["python"],
                }
            }
        )
    )
    return SkillReadiness(root, personal=[], directory=tmp_path / "receipts"), bundle


async def test_exact_version_requires_successful_positive_and_negative_labs(tmp_path):
    readiness, bundle = laboratory(tmp_path)
    version = bundle_version(bundle)
    with pytest.raises(GatewayError):
        readiness.approve("owned-check", version)
    readiness.receipts["owned-check"] = {"state": "passed", "version": version}
    with pytest.raises(GatewayError):
        readiness.approve("owned-check", version)
    await readiness.start("owned-check", version)
    await readiness.close()
    receipt = readiness.snapshot(refresh=True)["items"][0]["evaluation"]
    assert receipt["state"] == "passed" and receipt["cases"] == 2
    assert receipt["positive_negative_controls"]
    assert readiness.approve("owned-check", version)["state"] == "approved"
    (bundle / "SKILL.md").write_text((bundle / "SKILL.md").read_text() + "Changed instructions.")
    with pytest.raises(GatewayError):
        readiness.approve("owned-check", version)


def test_changed_lab_and_personal_scripts_cannot_bypass_promotion(tmp_path):
    readiness, bundle = laboratory(tmp_path)
    version = bundle_version(bundle)
    (bundle / "scripts/local_lab.py").write_text("raise RuntimeError('should not execute')")
    assert readiness.run_lab("owned-check", version)["reason"] == "lab_integrity_changed"
    with pytest.raises(GatewayError):
        readiness.approve("personal-check", "a" * 64)


async def test_discovery_never_executes_scripts_or_fabricates_readiness(tmp_path):
    readiness, bundle = laboratory(tmp_path)
    marker = tmp_path / "executed"
    (bundle / "scripts/local_lab.py").write_text(
        f"from pathlib import Path\nPath({str(marker)!r}).touch()"
    )
    value = readiness.snapshot()
    assert value["automatic_execution"] is False and not marker.exists()
    assert value["items"][0]["evaluation"]["state"] == "not_evaluated"
    with pytest.raises(GatewayError):
        await readiness.start("owned-check", "a" * 64)


@pytest.mark.parametrize(
    "name",
    [
        "hunt-api-contracts",
        "hunt-async-workflows",
        "hunt-authorization-lifecycle",
        "hunt-realtime-streams",
        "hunt-resource-consumption",
        "hunt-scim-provisioning",
        "hunt-xs-leaks",
    ],
)
async def test_all_new_bundled_labs_execute_their_real_controls(tmp_path, name):
    readiness = SkillReadiness(ROOT, personal=[], directory=tmp_path / "receipts")
    version = bundle_version(readiness.bundled / name)
    await readiness.start(name, version)
    await asyncio.wait_for(readiness.close(), 65)
    assert readiness.receipts[name]["state"] == "passed", readiness.receipts[name]
    assert readiness.approve(name, version)["state"] == "approved"
