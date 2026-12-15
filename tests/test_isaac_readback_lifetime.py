"""CPU source/readback lifecycle regressions, not simulator or memory-limit proof."""
from copy import deepcopy
import gc
import weakref

import h5py
import pytest

from datafarm.kernel.io import sha256_json
from test_isaac_qualification_contract import quality_readback_fixture, runner


class Payload(dict):
    """Track a complete parsed source without changing its contents."""


@pytest.mark.parametrize("caller_payload", [False, True])
def test_quality_source_released_before_readback_source(tmp_path, monkeypatch, caller_payload):
    path, episode, kwargs, _ = quality_readback_fixture(tmp_path)
    store = kwargs["store"]
    load, document = store.load, store.document
    events, review_refs, readback_refs = [], [], []
    reading = False

    def tracked_load(reference):
        value = load(reference)
        if reference.kind == "episode-ir":
            value["payload"] = Payload(value["payload"])
            if reading:
                events.append("readback_load")
                readback_refs.append(weakref.ref(value["payload"]))
            else:
                events.append("review_load")
                review_refs.append(weakref.ref(value["payload"]))
        return value

    def tracked_document(reference):
        nonlocal reading
        gc.collect()
        assert events == ["review_load"]
        assert all(ref() is None for ref in review_refs), "quality retained its complete Episode"
        events.append("document")
        reading = True
        try:
            return document(reference)
        finally:
            reading = False

    monkeypatch.setattr(store, "load", tracked_load)
    monkeypatch.setattr(store, "document", tracked_document)
    result = runner.readback(path, episode if caller_payload else None, **kwargs)
    gc.collect()
    assert result["status"] == "READ_BACK"
    assert result["rgb_frames_compared_pixel_exact"] == 3
    assert events == ["review_load", "document", "readback_load"]
    assert all(ref() is None for ref in review_refs + readback_refs)


@pytest.mark.parametrize("state_only,segment", [(False, None), (True, None), (False, [5, 7])])
def test_ref_only_preserves_complete_readback_results(tmp_path, state_only, segment):
    path, episode, kwargs, _ = quality_readback_fixture(tmp_path, strides=(1,) if segment else (4,),
                                                        state_only=state_only, segment=segment)
    assert runner.readback(path, None, **kwargs) == runner.readback(path, episode, **kwargs)


@pytest.mark.parametrize("field", ["action", "state", "metadata"])
def test_caller_payload_mismatch_still_rejected(tmp_path, field):
    path, episode, kwargs, _ = quality_readback_fixture(tmp_path)
    altered = deepcopy(episode)
    if field == "action":
        altered["actions"][0]["applied_joint_targets"]["changed"] = 1
    elif field == "state":
        altered["state_trace"][-1]["entities"]["object.a"]["position_m"][0] += .01
    else:
        altered["extra"] = {"numeric": -0.0}
    with pytest.raises(ValueError, match="HDF5 external Episode source mismatch"):
        runner.readback(path, altered, **kwargs)


def test_ref_only_does_not_trust_forged_receipt_or_load_readback_source(tmp_path, monkeypatch):
    from datafarm.kernel.artifacts import ArtifactRef
    path, _, kwargs, _ = quality_readback_fixture(tmp_path)
    store = kwargs["store"]
    receipt = store.load(ArtifactRef.from_dict(kwargs["receipt_ref"]))
    receipt["state_action_eligibility"]["eligible"] = False
    receipt["receipt_sha256"] = sha256_json({k: v for k, v in receipt.items() if k != "receipt_sha256"})
    kwargs["receipt_ref"] = store.put_json("observation-quality-receipt", receipt).to_dict()
    monkeypatch.setattr(store, "document", lambda *_: pytest.fail("readback loaded before rejected review returned"))
    with pytest.raises(ValueError, match="quality receipt re-evaluation mismatch: state_action_eligibility"):
        runner.readback(path, None, **kwargs)


@pytest.mark.parametrize("corruption", ["last_action", "last_pixel"])
def test_ref_only_rejects_tail_export_tampering(tmp_path, corruption):
    path, _, kwargs, _ = quality_readback_fixture(tmp_path)
    with h5py.File(path, "r+") as handle:
        if corruption == "last_action":
            handle["action/training_mask"][-1] = False
        else:
            datasets = []
            handle.visititems(lambda name, obj: datasets.append(name)
                              if isinstance(obj, h5py.Dataset) and name.endswith("/rgb") and "/terminal/" not in name else None)
            assert len(datasets) == 1
            handle[datasets[0]][-1, -1, -1, -1] ^= 1
    with pytest.raises(ValueError, match="HDF5 (source dataset mismatch|raw PNG pixel mismatch)"):
        runner.readback(path, None, **kwargs)
