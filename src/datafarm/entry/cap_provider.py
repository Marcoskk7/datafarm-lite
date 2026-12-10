"""CaP provider composition root: binds the CaP role contract to the Codex structured-call adapter.

Use as ``--provider-factory datafarm.entry.cap_provider:build_provider``. The main flow uses the
deployment's Codex login unless an explicit FYP gateway is configured.
"""
from __future__ import annotations

from typing import Any, Mapping
from datafarm.cap.context_projection import check_persistable_context

from datafarm.adapters.agent_harness.codex.structured import structured_call
from datafarm.entry.codex_gateway import bind_gateway
from datafarm.cap.codex_provider import CodexProvider


def build_provider(config: Mapping[str, Any], *, gateway: Any = None) -> CodexProvider:
    config, gateway = bind_gateway(config, gateway)
    def context_guard(request):
        check_persistable_context(request, credentials=(
            getattr(getattr(gateway, 'owner', gateway), '_key', ''),
            getattr(gateway, 'client_key', '')))
    return CodexProvider(config, structured_call, gateway=gateway, context_guard=context_guard)
