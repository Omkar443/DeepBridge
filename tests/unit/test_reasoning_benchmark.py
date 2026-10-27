from scripts.benchmark_reasoning_live import evaluate


def test_quality_probe_rejects_invented_evidence_and_unsupported_decisions():
    result = evaluate(
        '{"decision":"INCLUDE","evidence_ids":["invented"],"missing":[]}',
        "EXCLUDE",
        ["policy", "row"],
        [],
    )
    assert not result["decision_matched"] and not result["citations_matched"]
    missing = evaluate(
        '{"decision":"INSUFFICIENT_EVIDENCE","evidence_ids":[],"missing":["row_value"]}',
        "INSUFFICIENT_EVIDENCE",
        [],
        ["row_value"],
    )
    assert all(missing.values())
    for malformed in (None, "[]", '"invented"', "not JSON"):
        assert not all(evaluate(malformed, "INCLUDE", ["policy", "row"], []).values())
