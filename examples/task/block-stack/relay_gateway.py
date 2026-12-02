"""Loopback Responses gateway for the lab30 Codex relay; the relay holds the credential."""
from __future__ import annotations

import functools
import os

from datafarm.adapters.agent_harness.codex import structured


class Gateway:
    base = os.environ.get("DATAFARM_RELAY_BASE", "http://127.0.0.1:8897/v1")
    client_key = os.environ.get("DATAFARM_RELAY_KEY", "loopback-placeholder")
    calls = 0
    upstream_model = None
    request_shape = "responses"


def call():
    return functools.partial(structured.structured_call, gateway=Gateway())
