"""Loopback Responses gateway for the lab30 Codex relay (no credentials)."""
import functools

from datafarm.adapters.agent_harness.codex import structured


class Gateway:
    base = "http://127.0.0.1:8897/v1"
    client_key = "loopback-placeholder"
    calls = 0
    upstream_model = None
    request_shape = "responses"


def call():
    return functools.partial(structured.structured_call, gateway=Gateway())
