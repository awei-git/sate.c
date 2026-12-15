"""Shared reader for the drafts dataset (underscore: not a spec, skipped by discovery)."""
from pathlib import Path


def read(path):
    """-> (title, body) for a markdown draft whose first line is '# Title'."""
    lines = Path(path).read_text(encoding='utf-8').splitlines()
    title = lines[0][2:].strip() if lines and lines[0].startswith('# ') else ''
    return title, '\n'.join(lines[1:]).strip('\n')


def drafts(dataset):
    """[(case_id, expected_rule or None, title, body)], good first, sorted by name."""
    out = []
    for group in ('good', 'bad'):
        for path in sorted((Path(dataset) / group).glob('*.md')):
            expected = path.stem.split('--')[0] if group == 'bad' else None
            out.append((f'{group}/{path.stem}', expected, *read(path)))
    return out
