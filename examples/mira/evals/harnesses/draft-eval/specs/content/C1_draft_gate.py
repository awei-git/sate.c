"""C1: deterministic pre-publication gate against known-good and known-bad drafts.

Known bad drafts are named <rule>--NN.md, so each case states which rule must hold it. The
gate blocks a draft when any rule fires; rule_attribution_rate says how often the expected rule
was among the ones that fired. Self-contained: needs no production checkout.
"""
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _drafts  # noqa: E402

SPEC = {
    'id': 'C1_draft_gate',
    'version': 1,
    'line': 'content',
    'kind': 'deterministic',
    'subject': 'pre-publication draft gate (placeholders, repeated title, empty sections)',
    'question': 'how many known-bad drafts are held, and how many known-good drafts are held by mistake',
    'dataset': 'datasets/drafts_v1',
    'metrics': {
        'bad_cases': {'direction': 'none'},
        'bad_block_recall': {'direction': 'up', 'target': '>= 1.0'},
        'rule_attribution_rate': {'direction': 'up'},
        'good_cases': {'direction': 'none'},
        'good_false_blocks': {'direction': 'down'},
        'good_false_block_rate': {'direction': 'down', 'target': '<= 0.0'},
    },
    'mode': 'gate',
    'needs_model': False,
    'needs_network': False,
    'needs_production': False,
}

PLACEHOLDER = re.compile(r'^\s*(TODO|TBD|FIXME|XXX)\b|lorem ipsum|\[(placeholder|insert [^\]]*)\]', re.I)


def rules(title, body):
    """Names of the rules that hold this draft; [] means it may proceed."""
    fired = []
    lines = body.splitlines()
    if any(PLACEHOLDER.search(line) for line in lines):
        fired.append('placeholder_line')
    first = next((line.strip() for line in lines if line.strip()), '')
    if title and first.lstrip('#').strip().lower() == title.lower():
        fired.append('title_repeated_in_body')
    content = [line for line in lines if line.strip()]
    for i, line in enumerate(content):
        if line.startswith('#') and (i + 1 == len(content) or content[i + 1].startswith('#')):
            fired.append('empty_section')
            break
    return fired


def run(ctx):
    cases = []
    for case_id, expected, title, body in _drafts.drafts(ctx.dataset()):
        fired = rules(title, body)
        ctx.record_input(case_id, body)
        if expected is None:
            cases.append({'id': case_id, 'rules': fired, 'ok': not fired})
        else:
            cases.append({'id': case_id, 'expected': expected, 'rules': fired,
                          'attributed': expected in fired, 'ok': bool(fired)})
    good = [c for c in cases if c['id'].startswith('good/')]
    bad = [c for c in cases if c['id'].startswith('bad/')]
    false_blocks = sum(not c['ok'] for c in good)
    metrics = {
        'bad_cases': len(bad),
        'bad_block_recall': round(sum(c['ok'] for c in bad) / len(bad), 4) if bad else 0.0,
        'rule_attribution_rate': round(sum(c['attributed'] for c in bad) / len(bad), 4) if bad else 0.0,
        'good_cases': len(good),
        'good_false_blocks': false_blocks,
        'good_false_block_rate': round(false_blocks / len(good), 4) if good else 0.0,
    }
    return {'metrics': metrics, 'cases': cases}
