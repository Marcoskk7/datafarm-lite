"""Whole-envelope node accounting; CPU fixtures, not real Q6 evidence."""
from copy import deepcopy
import json

import numpy as np
import pytest

from datafarm.kernel import measurement_geometry_codec as codec


def count_nodes(value):
    if type(value) is dict:
        return 1 + sum(count_nodes(child) for child in value.values())
    if type(value) is list:
        return 1 + sum(count_nodes(child) for child in value)
    return 1


def envelope(tmp_path, steps=2):
    from datafarm.kernel.store import ArtifactStore
    store = ArtifactStore(tmp_path / 'store')
    entry = codec.publish_analytic_plane(store, geometry_source='backend_source_geometry',
        source_identity={'shape_index': 0}, local_transform=np.eye(4))
    catalog = {'schema': codec.BINARY_GEOMETRY_SCHEMA, 'entries': {entry['geometry_id']: entry}}
    rows = [{'control_step': step, 'substep_index': sub,
             'time_s': (step + (sub + 1) / 4) * .1,
             'shapes': [{'geometry_id': entry['geometry_id'],
                        'body_pose': np.eye(4).tolist(), 'shape_transform': np.eye(4).tolist(),
                        'source_mapping': dict(entry['source_identity'])}]}
            for step in range(steps) for sub in range(4)]
    return catalog, rows


def test_exact_whole_envelope_node_boundary_and_repeated_calls(tmp_path):
    catalog, rows = envelope(tmp_path)
    value = {'catalog': catalog, 'transforms': rows}
    expected = count_nodes(value)
    before = deepcopy(value)
    for _ in range(2):
        receipt = codec.validate_binary_geometry_metadata(catalog, rows, action_count=2,
            substeps=4, control_dt_s=.1, limits={'max_nodes': expected})
        assert receipt['dynamic_samples'] == 8
    assert value == before
    with pytest.raises(codec.BinaryGeometryError) as error:
        codec.validate_binary_geometry_metadata(catalog, rows, action_count=2,
            substeps=4, control_dt_s=.1, limits={'max_nodes': expected - 1})
    diag = error.value.diagnostics
    assert diag['observed_nodes'] == expected
    assert diag['max_nodes'] == expected - 1
    assert diag['control_step'] == 1
    assert diag['substep'] == 3
    assert diag['geometry_source'] == 'backend_source_geometry'
    assert diag['geometry_id'] == next(iter(catalog['entries']))


def test_identical_dynamic_values_still_count_as_distinct_records(tmp_path):
    catalog, rows = envelope(tmp_path)
    value = {'catalog': catalog, 'transforms': rows}
    actual, wire = codec._binary_structure(value, codec.current_binary_geometry_limits())
    assert actual == count_nodes(value)
    assert wire == len(json.dumps(value, sort_keys=True, separators=(',', ':'),
                                 ensure_ascii=False, allow_nan=False).encode())
    # Shared objects must not be memoized out of the wire complexity budget.
    value['transforms'] = [rows[0]] * len(rows)
    actual, _ = codec._binary_structure(value, codec.current_binary_geometry_limits())
    assert actual == count_nodes(value)


def test_long_stream_exceeds_default_nodes_without_duplicate_traversal():
    matrix = np.eye(4).tolist()
    shape = {'geometry_id': 'a' * 64, 'body_pose': matrix,
             'shape_transform': matrix, 'source_mapping': {'shape_index': 0}}
    rows = [{'control_step': step, 'substep_index': sub,
             'time_s': (step + (sub + 1) / 4) / 120,
             'shapes': [shape] * 125} for step in range(72) for sub in range(4)]
    value = {'catalog': {}, 'transforms': rows}
    assert count_nodes(value) > codec.BINARY_GEOMETRY_LIMITS['max_nodes']
    with pytest.raises(codec.BinaryGeometryError) as error:
        codec._binary_structure(value, codec.current_binary_geometry_limits())
    diag = error.value.diagnostics
    assert diag['observed_nodes'] == 1_000_001
    assert diag['max_nodes'] == 1_000_000
    assert diag['control_step'] is not None and diag['substep'] is not None
    assert diag['geometry_id'] == 'a' * 64


def test_deep_source_mapping_remains_bounded_with_clock_diagnostics(tmp_path):
    catalog, rows = envelope(tmp_path)
    rows[0]['shapes'][0]['source_mapping'] = {'nested': [[[[[0]]]]]}
    with pytest.raises(codec.BinaryGeometryError) as error:
        codec._binary_structure({'catalog': catalog, 'transforms': rows},
                                {**codec.current_binary_geometry_limits(), 'max_depth': 9})
    assert error.value.diagnostics['control_step'] == 0
    assert error.value.diagnostics['substep'] == 0
