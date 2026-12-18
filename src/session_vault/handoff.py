"""Read one selected conversation locally without authentication or remote calls."""

import json
import re
from pathlib import Path

from session_vault.chatgpt import VaultError, conversation_id
from session_vault.conversation import parse_conversation


def target_id(value: str) -> str:
    match = re.fullmatch(r"https://chatgpt\.com/c/([a-fA-F0-9-]+)/?(?:[?#].*)?", value)
    return conversation_id(match[1] if match else value)


def select_chat(data: object, target: str | None) -> tuple[dict, str]:
    wanted = target_id(target) if target is not None else None
    chats = data if isinstance(data, list) else [data]
    if not wanted and len(chats) != 1:
        raise VaultError("Specify --id with a conversation UUID or ChatGPT link.")
    selected = []
    for chat in chats:
        if not isinstance(chat, dict):
            raise VaultError("Expected a conversation object.")
        ids = {conversation_id(chat[k]) for k in ("conversation_id", "id") if k in chat}
        if len(ids) != 1:
            raise VaultError("Missing or conflicting conversation identifiers.")
        cid = ids.pop()
        if wanted is None or cid == wanted:
            selected.append((chat, cid))
    if len(selected) != 1:
        raise VaultError("Expected exactly one matching conversation.")
    return selected[0]


def handoff(path: Path, target: str | None, limit: int, before: int | None) -> dict:
    if not 1 <= limit <= 500:
        raise VaultError("Use a message limit between 1 and 500.")
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        chat, cid = select_chat(data, target)
        conversation = parse_conversation(chat, cid)
    except (AttributeError, TypeError, ValueError, RecursionError, OverflowError):
        raise VaultError("Invalid conversation JSON or message structure.") from None

    messages = conversation.messages
    end = len(messages) if before is None else before - 1
    if not 1 <= end <= len(messages):
        raise VaultError("No such page. Use the first message number from the previous page.")
    start = max(0, end - limit)
    return {
        "conversation_id": cid,
        "total_messages": len(messages),
        "omitted_earlier": start,
        "omitted_later": len(messages) - end,
        "warnings": conversation.warnings,
        "messages": [
            {"number": i, "role": m.role, "text": m.text}
            for i, m in enumerate(messages[start:end], start + 1)
        ],
    }
