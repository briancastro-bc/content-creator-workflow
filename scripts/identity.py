"""Who is running the CLI, and the random identifiers of jobs and agents (pure, stdlib only).

Order: ``WF_AGENT_ID`` (``wf.py --agent ID`` sets it) → the session id of the provider → none.
Only a hash of the session id is ever kept. A provider marker without a session id names the
provider but identifies nobody. Sub-agents inherit the environment of their parent session, so
they share its identity unless each one gets its own ``--agent``.
"""

from __future__ import annotations

import hashlib
import re
import secrets
from dataclasses import dataclass
from typing import Mapping

# No vowels (no accidental words) and no look-alikes (0/o, 1/l/i, y/v).
LETTERS = "bcdfghjkmnpqrstvwxz"
UID_ALPHABET = LETTERS + "23456789"
UID_LENGTH = 6
AGENT_ID_MAX = 64

SESSION_VARS = (("CLAUDE_CODE_SESSION_ID", "claude-code"), ("CODEX_THREAD_ID", "codex"))
PROVIDER_VARS = (*SESSION_VARS, ("CLAUDECODE", "claude-code"), ("GEMINI_CLI", "gemini"), ("OPENCODE", "opencode"),
                 ("CURSOR_AGENT", "cursor"))


@dataclass(frozen=True)
class Agent:
    """The caller; ``id`` is None when nothing identifies it. ``source`` is the variable used."""

    id: str | None
    provider: str | None
    source: str | None


def new_uid() -> str:
    """Random job uid, e.g. ``k7m2xq``; the first character is always a letter."""
    return secrets.choice(LETTERS) + "".join(secrets.choice(UID_ALPHABET) for _ in range(UID_LENGTH - 1))


def mint_agent_id(provider: str | None) -> str:
    return f"{provider or 'agent'}-{new_uid()}"


def normalize_agent_id(raw: str) -> str:
    """Lowercase id of ``[a-z0-9._-]``; ValueError when nothing usable is left or it is too long."""
    value = re.sub(r"[^a-z0-9._-]+", "-", raw.strip().lower()).strip("-.")
    if not value:
        raise ValueError(f"invalid agent id '{raw}': use letters, digits, '-', '_' or '.'")
    if len(value) > AGENT_ID_MAX:
        raise ValueError(f"agent id too long ({len(value)} > {AGENT_ID_MAX} characters)")
    return value


def detect(env: Mapping[str, str]) -> Agent:
    """Identity of the caller from its environment."""
    provider = next((name for var, name in PROVIDER_VARS if env.get(var)), None)
    if env.get("WF_AGENT_ID"):
        return Agent(normalize_agent_id(env["WF_AGENT_ID"]), provider, "WF_AGENT_ID")
    for var, name in SESSION_VARS:
        if env.get(var):
            return Agent(f"{name}-{hashlib.sha256(env[var].encode()).hexdigest()[:8]}", name, var)
    return Agent(None, provider, None)
