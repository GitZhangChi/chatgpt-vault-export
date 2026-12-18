import json
import sys
from copy import deepcopy

import pytest
from conftest import CID

from session_vault.__main__ import main
from session_vault.chatgpt import VaultError
from session_vault.handoff import handoff

LINK = f"https://chatgpt.com/c/{CID}"
OTHER = "00000000-0000-4000-8000-000000000002"


def test_offline_selection(monkeypatch, capsys, conversation_data, tmp_path):
    other = deepcopy(conversation_data)
    other["id"] = OTHER
    other["mapping"]["m3"]["message"]["content"]["parts"] = ["unrelated chat"]
    path = tmp_path / "two chats.json"
    path.write_text(json.dumps([other, conversation_data]), encoding="utf-8-sig")
    monkeypatch.setattr("session_vault.__main__.ChatGPTClient", lambda *_: pytest.fail("network"))
    args = ["session-vault", "handoff", str(path), "--id", LINK + "?ref=test", "--limit", "2"]
    monkeypatch.setattr(sys, "argv", args)
    main()
    output = capsys.readouterr().out
    assert "unrelated chat" not in output
    page = json.loads(output)
    assert page["conversation_id"] == CID
    assert page["total_messages"] == 4
    assert page["omitted_earlier"] == 2 and page["omitted_later"] == 0
    assert [m["number"] for m in page["messages"]] == [3, 4]
    previous = handoff(path, CID, 2, page["messages"][0]["number"])
    assert previous["omitted_earlier"] == 0 and previous["omitted_later"] == 2
    assert [m["role"] for m in previous["messages"]] == ["user", "assistant"]
    assert "中文" in previous["messages"][0]["text"]
    assert "```python" in previous["messages"][1]["text"]


def test_selected_branch_only(conversation_data, tmp_path):
    path = tmp_path / "chat.json"
    conversation_data["current_node"] = "m2"
    conversation_data["mapping"]["m1"]["message"]["channel"] = "analysis"
    conversation_data["mapping"]["m2"]["message"]["metadata"]["attachments"] = [{}]
    path.write_text(json.dumps(conversation_data), encoding="utf-8")
    result = handoff(path, None, 20, None)
    assert result["warnings"]
    assert [m["role"] for m in result["messages"]] == ["user", "user"]
    assert "Pack light" not in str(result)


@pytest.mark.parametrize("target", [None, CID, OTHER, LINK.replace(".com", ".com.example")])
def test_refuse_ambiguous_or_wrong_chat(target, conversation_data, tmp_path):
    path = tmp_path / "data.json"
    path.write_text(json.dumps([conversation_data] * 2), encoding="utf-8")
    with pytest.raises(VaultError):
        handoff(path, target, 3, None)


@pytest.mark.parametrize("limit,before", [(0, None), (501, None), (2, 1), (3, 6)])
def test_bad_page(limit, before, conversation_data, tmp_path):
    path = tmp_path / "data.json"
    path.write_text(json.dumps(conversation_data), encoding="utf-8")
    with pytest.raises(VaultError):
        handoff(path, CID, limit, before)


@pytest.mark.parametrize("change", [{"conversation_id": OTHER}, {"current_node": ["private"]}])
def test_cli_safe_failure(change, monkeypatch, capsys, conversation_data, tmp_path):
    path = tmp_path / "chat.json"
    path.write_text(json.dumps(conversation_data | change), encoding="utf-8")
    monkeypatch.setattr(sys, "argv", ["session-vault", "handoff", str(path)])
    with pytest.raises(SystemExit) as exc:
        main()
    output = capsys.readouterr()
    assert exc.value.code == 1 and not output.out
    assert "Error" in output.err and "private" not in output.err and CID not in output.err
