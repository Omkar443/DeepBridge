import json

from scripts.check_stability_soak import Fixture


def test_virtual_provider_keeps_full_history_but_serves_only_native_viewport():
    fixture = Fixture()
    rows = [
        {
            "role": "user" if i % 2 == 0 else "assistant",
            "text": f"PRIVATE_NATIVE_ROW_{i}_" + "Original fixture evidence. " * 30,
        }
        for i in range(1200)
    ]
    rows[-1]["text"] += "<private-marker>"
    fixture.chats["/a/virtual"] = rows
    handler = object.__new__(fixture.handler())
    handler.path = "/document?path=/a/virtual"
    replies = []
    handler.respond = lambda status, body, kind: replies.append((status, body, kind))
    handler.do_GET()
    status, body, kind = replies[0]
    assert status == 200 and "text/html" in kind
    assert "PRIVATE_NATIVE_ROW_0_" not in body
    assert "PRIVATE_NATIVE_ROW_1199_" in body
    assert "window.fixtureHistoryRows=1200" in body
    assert len(body) < len(json.dumps(rows)) // 4
    assert "<private-marker>" not in body and r"\u003cprivate-marker>" in body
    assert len(fixture.chats["/a/virtual"]) == 1200
    assert fixture.chats["/a/virtual"][0]["text"] == rows[0]["text"]
