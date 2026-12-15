"""C2: replay the drafts through the production content gate, unchanged.

The gate is the module named by EVAL_PRODUCTION_GATE_MODULE (default content_gate) under
EVAL_PRODUCTION_ROOT, exposing check(title, body) -> list of rule names. The runner records
this spec as not_evaluated when EVAL_PRODUCTION_ROOT is unset, and pins the production commit
in scope.production_rev when it is set. Track mode: reports located hits, never gates.
"""
import importlib
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _drafts  # noqa: E402

SPEC = {
    'id': 'C2_production_gate_replay',
    'version': 1,
    'line': 'content',
    'kind': 'deterministic',
    'subject': 'production content gate replayed on the drafts dataset',
    'question': 'which drafts would the production gate hold today, and for which rule',
    'dataset': 'datasets/drafts_v1',
    'metrics': {
        'drafts': {'direction': 'none'},
        'drafts_with_hits': {'direction': 'none'},
        'bad_drafts_without_hits': {'direction': 'down'},
    },
    'mode': 'track',
    'needs_model': False,
    'needs_network': False,
}


def gate(ctx):
    if str(ctx.root) not in sys.path:
        sys.path.insert(0, str(ctx.root))
    return importlib.import_module(os.environ.get('EVAL_PRODUCTION_GATE_MODULE') or 'content_gate')


def run(ctx):
    check = gate(ctx).check
    cases = []
    for case_id, expected, title, body in _drafts.drafts(ctx.dataset()):
        hits = sorted(check(title, body))
        cases.append({'id': case_id, 'expected': expected, 'hits': hits})
    metrics = {'drafts': len(cases), 'drafts_with_hits': sum(bool(c['hits']) for c in cases),
               'bad_drafts_without_hits': sum(c['expected'] is not None and not c['hits'] for c in cases)}
    return {'metrics': metrics, 'cases': cases}
