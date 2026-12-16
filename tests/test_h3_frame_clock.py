"""Frame clocks and decoded terminal frames of the existing H3 CPU media path."""
import json
import shutil
import subprocess

import pytest
from test_h3_control_hybrid import import_hybrid, make_carrier


def decoded_count(path):
    """Count decoded frames, not packets (a terminal MP4 packet can be undecodable)."""
    out = subprocess.check_output([
        'ffprobe', '-v', 'error', '-count_frames', '-select_streams', 'v:0',
        '-show_entries', 'stream=nb_read_frames', '-of', 'json', str(path)], text=True)
    return int(json.loads(out)['streams'][0]['nb_read_frames'])


@pytest.mark.parametrize('start,total,frames,pad', [(0, 178, 192, 14), (10, 202, 192, 0)])
def test_chunk_frame_clock_follows_only_planned_padding(monkeypatch, tmp_path, start, total, frames, pad):
    package = import_hybrid('h3_package')
    calls = []
    monkeypatch.setattr(package, 'ffmpeg', lambda *args: calls.append(args))
    from h3_media import VideoInfo
    monkeypatch.setattr(package, 'probe', lambda path: VideoInfo(1024, 768, frames, '24/1'))
    monkeypatch.setattr(package, 'sha256', lambda path: 'fixture')
    chunk = {'index': 0, 'start': start, 'frames': frames,
             'keep_local': [0, frames], 'keep_global': [start, start + frames]}
    jobs = package.build_chunk_jobs(tmp_path, 'task', 'ep', {'intent': {'real_references': []}},
                                    tmp_path / 'canvas.mp4', [chunk], total, 1, 1, 'prompt')
    args = calls[0]
    expected = f'trim=start_frame={start}:end_frame={min(total, start + frames)}'
    if pad:
        expected += f',tpad=stop_mode=clone:stop={pad}'
    assert args[args.index('-vf') + 1] == expected + ',setpts=N/(24*TB)'
    assert args[args.index('-fps_mode') + 1] == 'cfr'
    assert args[args.index('-r') + 1] == '24'
    assert '-frames:v' not in args and '-t' not in args
    assert jobs[0]['generated_frames'] == frames


@pytest.mark.skipif(not (shutil.which('ffmpeg') and shutil.which('ffprobe')), reason='needs ffmpeg/ffprobe')
def test_padded_chunk_has_192_decoded_frames(tmp_path):
    package = import_hybrid('h3_package')
    canvas = tmp_path / 'canvas.mp4'
    make_carrier(canvas, 178)
    (tmp_path / 'inputs').mkdir()
    chunk = {'index': 0, 'start': 0, 'frames': 192,
             'keep_local': [0, 178], 'keep_global': [0, 178]}
    job = package.build_chunk_jobs(tmp_path, 'task', 'ep', {'intent': {'real_references': []}},
                                   canvas, [chunk], 178, 1, 1, 'prompt')[0]
    assert decoded_count(job['white']) == 192
    assert job['source_frame_range'] == [0, 192]


@pytest.mark.skipif(not (shutil.which('ffmpeg') and shutil.which('ffprobe')), reason='needs ffmpeg/ffprobe')
def test_assembled_carrier_retains_decoded_terminal_frame(monkeypatch, tmp_path):
    assembly = import_hybrid('h3_assemble')
    carrier = tmp_path / 'source.mp4'
    make_carrier(carrier, 220)
    # Exercise assemble's actual carrier encoder; the unrelated generated-canvas path is stubbed.
    monkeypatch.setattr(assembly, 'assemble_canvas', lambda *args: tmp_path / 'unused.mkv')
    original_run = assembly.run
    calls = []

    def run(args):
        calls.append(args)
        if args[-1].endswith('carrier-t3-24fps.mp4'):
            original_run(args)

    monkeypatch.setattr(assembly, 'run', run)
    original_nframes = assembly.nframes
    monkeypatch.setattr(assembly, 'nframes', lambda path: (
        original_nframes(path) if path.name.startswith('carrier-t3-') else 220))
    monkeypatch.setattr(assembly, 'sha256', lambda path: 'fixture')
    (tmp_path / 'package.json').write_text(json.dumps({
        'carrier_fps': 24, 'frames': 220, 'frame_range': [0, 220], 'carrier': str(carrier), 'recipe': {}}))
    record = assembly.assemble(tmp_path)
    args = calls[-1]
    assert args[args.index('-fps_mode') + 1] == 'cfr'
    assert args[args.index('-r') + 1] == '24'
    assert '-frames:v' not in args and '-t' not in args
    assert 'tpad' not in args[args.index('-vf') + 1]
    assert decoded_count(record['carrier_clip']) == 220
    cv2 = pytest.importorskip('cv2')
    cap = cv2.VideoCapture(record['carrier_clip'])
    try:
        count = 0
        while cap.read()[0]:
            count += 1
        assert count == 220
    finally:
        cap.release()
