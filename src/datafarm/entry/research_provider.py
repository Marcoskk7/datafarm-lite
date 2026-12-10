"""Phase3 opt-in composition roots for live Responses API (never Codex CLI).

No gateway creation, mutation, restart or model catalog lookup. Configuration
must explicitly provide a private work_root, endpoint, model and API-key env name.
Builders alone do not establish production readiness. JudgeCompiler also requires
source-bound call evidence and an explicit independently reviewed host trust policy.
"""
from __future__ import annotations

import os

from datafarm.adapters.llm import responses
from datafarm.cap.codex_provider import CodexProvider
from datafarm.judge.provider import JudgeCodexProvider
from datafarm.kernel.io import sha256_file, sha256_json


class ResearchCodexProvider(CodexProvider):
    kind = responses.KIND


class ResearchJudgeProvider(JudgeCodexProvider):
    kind = responses.KIND


def build_provider(config, *, gateway=None) -> ResearchCodexProvider:
    """CaP factory; output_tokens in config is required for its short decisions."""
    config = responses.validate_config(config)
    responses._tokens(config.get("output_tokens"))
    if gateway is not None:
        raise ValueError("Use explicit base_url, not a CLI gateway")
    def context_guard(request):
        if responses._safe(request, os.environ.get(config['api_key_env'], '')) != request:
            raise ValueError('Credential-bearing public context cannot be persisted')
    return ResearchCodexProvider(config, responses.structured_call, context_guard=context_guard)


def build_judge_provider(config, *, gateway=None) -> ResearchJudgeProvider:
    """Judge supplies its own 8000/12000 budgets through the unchanged signature."""
    config = responses.validate_config(config)
    if gateway is not None:
        raise ValueError("Use explicit base_url, not a CLI gateway")
    transport = sha256_json({"responses": sha256_file(responses.__file__), "entry": sha256_file(__file__)})
    return ResearchJudgeProvider(config, responses.structured_call, transport_fingerprint=transport)


def build_structured_llm(config) -> responses.ResponsesStructuredLLM:
    return responses.ResponsesStructuredLLM(config)

