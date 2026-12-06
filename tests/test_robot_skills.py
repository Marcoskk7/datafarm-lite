"""Robot skill docs stay consistent with the configs and URDF hashes they cite."""
import json
import re
from pathlib import Path

import pytest

from datafarm.instructions import build_context

ROOT = Path(__file__).resolve().parents[1]
SKILLS = ROOT / '.agents/skills'
SKILL_DIRS = sorted(p for p in SKILLS.iterdir() if (p / 'SKILL.md').is_file())


def frontmatter(path):
    text = path.read_text(encoding='utf-8')
    assert text.startswith('---\n'), f'{path}: missing frontmatter'
    end = text.index('\n---\n', 4)
    fields = {}
    key = None
    for line in text[4:end].splitlines():
        if line.startswith('  ') and key:
            fields[key] += ' ' + line.strip()
        elif ':' in line:
            key, value = line.split(':', 1)
            fields[key] = value.strip()
    return fields, text


@pytest.mark.parametrize('skill_dir', SKILL_DIRS, ids=lambda p: p.name)
def test_skill_frontmatter_names_directory(skill_dir):
    fields, _ = frontmatter(skill_dir / 'SKILL.md')
    assert fields.get('name') == skill_dir.name
    assert fields.get('description')


@pytest.mark.parametrize('skill_dir', SKILL_DIRS, ids=lambda p: p.name)
def test_repo_paths_cited_in_skill_exist(skill_dir):
    for path in sorted(skill_dir.rglob('*.md')):
        for rel in set(re.findall(r'\]\(([^)#]+)\)', path.read_text(encoding='utf-8'))):
            if rel.startswith('http'):
                continue
            assert (path.parent / rel).resolve().is_file(), f'{path.name}: broken link {rel}'


def test_airbot_index_links_references():
    skill_dir = SKILLS / 'robot-airbot-g2'
    index = (skill_dir / 'SKILL.md').read_text(encoding='utf-8')
    for heading in ('变体', '硬规则'):
        assert heading in index, f'missing section: {heading}'
    references = sorted(p.name for p in (skill_dir / 'references').glob('*.md'))
    assert references == ['execution-ladder.md', 'frames-and-mounting.md',
                          'gripper-and-tcp.md', 'known-failures.md']
    for name in references:
        assert f'references/{name}' in index, f'index does not link references/{name}'


def test_airbot_skill_urdf_hashes_match_profiles():
    skill_dir = SKILLS / 'robot-airbot-g2'
    text = '\n'.join(p.read_text(encoding='utf-8') for p in sorted(skill_dir.rglob('*.md')))
    cited = set(re.findall(r'`([0-9a-f]{12})`', text))
    profiles = sorted((ROOT / 'configs/robot-skills').glob('airbot-*.json'))
    assert profiles
    bound = {json.loads(path.read_text(encoding='utf-8'))['source_sha256'][:12] for path in profiles}
    assert cited == bound, f'skill cites {cited}, profiles bind {bound}'


def test_airbot_skill_mount_keys_exist():
    text = (SKILLS / 'robot-airbot-g2/references/frames-and-mounting.md').read_text(encoding='utf-8')
    mounts = json.loads((ROOT / 'configs/robot-mounts.json').read_text(encoding='utf-8'))['assets']
    keys = set(re.findall(r'`(airbot_[a-z_]+)`', text))
    assert keys == {'airbot_single', 'airbot_dual'}
    for key in keys:
        assert key in mounts, f'mount key {key} not in configs/robot-mounts.json'


def test_scene_author_context_includes_airbot_skill():
    catalog = json.loads((ROOT / 'configs/agent-instructions.json').read_text(encoding='utf-8'))
    assert 'robot-airbot-g2' in catalog['roles']['scene-author']['skills']
    context = build_context('scene-author', root=ROOT)
    paths = [entry['path'] for entry in context['receipt']['files']]
    assert '.agents/skills/robot-airbot-g2/SKILL.md' in paths
