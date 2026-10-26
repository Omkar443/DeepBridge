import pytest

from app.web_audit.benchmark import run_case

pytestmark = pytest.mark.browser


@pytest.mark.parametrize(
    "case", ["secure", "vulnerable", "public", "shell", "transient", "recovery"]
)
async def test_controlled_end_to_end_benchmark(tmp_path, case):
    result = await run_case(tmp_path, case)
    assert result["passed"], result
    assert result["queue_drained"]
    assert result["false_positives"] == 0
    assert result["provider_prompts"] == result["external_target_requests"] == 0
