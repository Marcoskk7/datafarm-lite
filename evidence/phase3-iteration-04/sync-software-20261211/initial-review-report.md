# Bounded independent G2/G3 software review

Source: 19c2794191488414c83e5b26e7aa004a40afd098. Working tree unchanged/clean.

## P1 G2G3-SYNC-01 — online gate/export drops declared synchronization

Reproduced with the existing CPU fixture, two source-aligned visible streams. Same explicit `sync_group=rig.main`; camera.0 stride 1 (steps 0,1,2,3,4), camera.1 stride 2 (steps 0,2,4). Both independently align to the sealed Episode. Gate returns state/action PASS and RGB PASS. `write_training_sample(..., camera_ids=['camera.0','camera.1'])` succeeds and writes unequal frame clocks; neither stream has a sync_group HDF5 attribute. Null, empty and mismatched capture/spec group declarations also return PASS.

Locations: observation_quality.py:99-107,282-328,653-666 validate triple identities and individual strides, but do not validate/propagate groups. quality_hdf5.py:95-129 selects streams without group validation;163-188 writes no group metadata. Existing offline hdf5_frames.py:29-38 enforces an explicit common clock, but that helper is not used by online training export. The separately repaired qualification readback can reject unequal declared groups later; this review did not rerun it. That does not make prior Quality Receipt/export admission correct.

Impact: training consumers using the public gate/export path can receive a PASS receipt and lose the declared synchronization policy. Not evidence of raw timestamp corruption: each individual stream is source-aligned. Suggested repair: validate stable nonempty group IDs, authoritative capture/spec membership and group clocks at admission/export; propagate metadata; leave ungrouped independent cadences legal and state/action independent of RGB failures. Add positive ungrouped/different-group and negative same-group controls.

## Design/interface observations — not declared blockers

Same camera.0, distinct view.0 and view.1: gate PASS; explicit selection and auto export both reject CAMERA_SELECTION_AMBIGUOUS_OR_MISSING. This is an observed selector boundary, not proof that the objective mandates multiple views per physical camera. Offline one-selected-variant-per-camera is documented design, not a bug. Same view with two variants is rejected by quality spec view uniqueness. Resolve intended online selection scope before adding API functionality; do not infer required multi-view support from prose alone.

## Controls

12 completed probe cases; see probe-results.json. Normal distinct cameras PASS. One occluded/one visible: per-camera FAIL/PASS, pooled RGB PASS. All occluded: state/action PASS, RGB FAIL. Static middle: segments [0,2) PASS, [2,5) FAIL, [5,7) PASS. Short grasp occlusion with pre/post context PASS; missing event visual context FAIL. Nine focused existing CPU tests PASS, 0 skips, 3.33s. Event-view restriction, omitted role/view and absent-later-event segment controls included. No further concrete modality/segment/event defect reproduced in this bounded scope.

An initial probe exit 1 came from exporting a gate-only fixture with invalid export replay fields. A fresh probe used properly sealed exportable fixture metadata and succeeded; original failed artifacts retained. No production edit or bypass.

No SSH, Isaac, simulator, GPU, training, full CI, remote Git/PR changes, or repaired online readback tests. Fixtures are synthetic software evidence, not acceptance data or physical/visual qualification.
