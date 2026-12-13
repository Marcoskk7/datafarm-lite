"""Trusted per-invocation resource policy; never inferred from Episode metadata."""
from contextlib import contextmanager
from contextvars import ContextVar
import json
from pathlib import Path
from datafarm.kernel.measurement_geometry_codec import validate_transport_limits, transport_limits_digest

_POLICY = ContextVar("measurement_transport_policy", default=None)
KEY = "measurement_transport_limits_sha256"

def current_limits():
    value = _POLICY.get()
    return None if value is None else value.copy()

@contextmanager
def transport_scope(limits=None):
    value = None if limits is None else validate_transport_limits(limits)
    token = _POLICY.set(value)
    try:
        yield
    finally:
        _POLICY.reset(token)

def read_policy(path):
    value = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    if type(value) is not dict or set(value) != {"schema", "limits"} or value["schema"] != "measurement-transport-limits/1":
        raise ValueError("explicit measurement transport policy /1 required")
    return validate_transport_limits(value["limits"])

def binding():
    value = current_limits()
    return {} if value is None else {KEY: transport_limits_digest(value)}

def require_binding(source):
    expected = binding()
    if (KEY in source) != (KEY in expected) or source.get(KEY) != expected.get(KEY):
        raise ValueError("measurement transport policy binding missing or mismatched")
    return current_limits()
