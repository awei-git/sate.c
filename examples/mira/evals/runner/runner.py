"""Eval base v1 entry point: discover specs, run them, write content-addressed receipts.

    python3 evals/runner/runner.py list
    python3 evals/runner/runner.py run C1_draft_gate --out results/
    EVAL_PRODUCTION_ROOT=<checkout> python3 evals/runner/runner.py run --line content --out results/
    python3 evals/runner/runner.py run --line dispatch --out results/ --allow-network
    python3 evals/runner/runner.py compare <receipt_a.json> <receipt_b.json>
    python3 evals/runner/runner.py baseline C1_draft_gate <receipt.json>

Specs live in harnesses/<slug>/specs/<line>/<ID>.py (EVAL_HARNESSES_DIR overrides the harnesses
folder); a spec's dataset path and its baselines/ are relative to its harness directory. Content
specs that call production gates unchanged need EVAL_PRODUCTION_ROOT (a checkout of the production
code); without it they are recorded as not_evaluated, never as a quality result. The production
commit is recorded in scope.production_rev (EVAL_PRODUCTION_REPO names the repository).

A spec may define precondition(ctx) -> None | str for inputs the runner cannot see (private data
outside the repo, a missing owner setting): a returned reason records the eval as not_evaluated,
never as a quality result.

Exit codes: 0 pass (or track-mode eval), 1 a gate-mode eval missed a target,
2 an eval errored or was refused. Errors never count as quality results.
"""
import argparse
from datetime import datetime, timezone
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import subprocess
import sys

BASE = Path(__file__).resolve().parent
REPO = BASE.parent  # the evals/ directory
HARNESSES = Path(os.environ.get('EVAL_HARNESSES_DIR') or REPO / 'harnesses')
sys.path.insert(0, str(BASE))
import receipt  # noqa: E402

LINES = ('content', 'dispatch', 'report')
NEEDS_PRODUCTION = {'content'}  # lines whose specs call production code by default
KINDS = {'deterministic', 'llm_judge', 'outcome', 'human'}
SPEC_KEYS = {'id', 'version', 'line', 'kind', 'subject', 'question', 'dataset', 'metrics', 'mode',
             'needs_model', 'needs_network'}
# Optional: content specs that do not call production code say so explicitly.
OPTIONAL_SPEC_KEYS = {'needs_production'}
TARGET = re.compile(r'(>=|<=|==) (-?\d+(?:\.\d+)?)')


def check_spec(spec, path):
    if not isinstance(spec, dict) or not SPEC_KEYS <= set(spec) <= SPEC_KEYS | OPTIONAL_SPEC_KEYS:
        raise ValueError(f'spec_keys:{path}')
    if type(spec.get('needs_production', False)) is not bool:
        raise ValueError(f'spec_needs:{path}')
    if spec['id'] != path.stem or not re.fullmatch(r'[CDR]\d+[a-z]?_[a-z0-9_]+', spec['id']):
        raise ValueError(f'spec_id:{path}')
    if spec['line'] != path.parent.name or spec['line'] not in LINES or spec['kind'] not in KINDS:
        raise ValueError(f'spec_line:{path}')
    if type(spec['version']) is not int or spec['version'] < 1 or spec['mode'] not in {'gate', 'track'}:
        raise ValueError(f'spec_mode:{path}')
    if type(spec['needs_model']) is not bool or type(spec['needs_network']) is not bool:
        raise ValueError(f'spec_needs:{path}')
    if spec['kind'] == 'llm_judge' and (spec['mode'] == 'gate' or not spec['needs_model']):
        # Uncalibrated judges may only be tracked; calibration lands with C4.
        raise ValueError(f'spec_judge_uncalibrated:{path}')
    if not spec['metrics']:
        raise ValueError(f'spec_metrics:{path}')
    for name, metric in spec['metrics'].items():
        if set(metric) - {'direction', 'target'} or metric.get('direction') not in {'up', 'down', 'none'}:
            raise ValueError(f'spec_metric:{path}:{name}')
        if metric.get('target') is not None and not TARGET.fullmatch(metric['target']):
            raise ValueError(f'spec_target:{path}:{name}')
    if spec['mode'] == 'gate' and not any(m.get('target') for m in spec['metrics'].values()):
        raise ValueError(f'spec_gate_without_target:{path}')
    return spec


def discover():
    specs = {}
    for path in sorted(HARNESSES.glob('*/specs/*/*.py')):
        if path.name.startswith('_'):
            continue
        module_spec = importlib.util.spec_from_file_location(f'evalspec_{path.stem}', path)
        module = importlib.util.module_from_spec(module_spec)
        module_spec.loader.exec_module(module)
        spec = check_spec(module.SPEC, path)
        module.HARNESS_DIR = path.parents[2]
        if spec['id'] in specs:
            raise ValueError('spec_duplicate:' + spec['id'])
        specs[spec['id']] = (spec, module)
    return specs


def needs_production(spec):
    """Whether the spec calls production code; defaults to its line (content: yes)."""
    return spec.get('needs_production', spec['line'] in NEEDS_PRODUCTION)


def met(value, target):
    op, bound = TARGET.fullmatch(target).groups()
    bound = float(bound)
    return value >= bound if op == '>=' else value <= bound if op == '<=' else value == bound


def production_root():
    value = os.environ.get('EVAL_PRODUCTION_ROOT')
    return Path(value).resolve() if value else None


def git_state(root=REPO):
    try:
        rev = subprocess.run(['git', '-C', str(root), 'rev-parse', 'HEAD'], capture_output=True,
                             text=True, check=True).stdout.strip()
        dirty = subprocess.run(['git', '-C', str(root), 'status', '--porcelain'], capture_output=True,
                               text=True, check=True).stdout.strip()
        return rev, not dirty
    except (OSError, subprocess.CalledProcessError):
        return 'unknown', False


class Context:
    """What an eval may touch: its dataset, recorded inputs, and gated network access.

    root is the checkout whose production code the eval calls (EVAL_PRODUCTION_ROOT).
    """

    def __init__(self, spec, allow_network, harness_dir, root=None):
        self.spec, self.root, self.allow_network = spec, root, allow_network
        self.harness_dir = harness_dir
        self.inputs, self.scope = {}, {}

    def dataset(self):
        return self.harness_dir / self.spec['dataset']

    def record_input(self, name, body):
        if isinstance(body, str):
            body = body.encode()
        self.inputs[name] = {'sha256': hashlib.sha256(body).hexdigest(), 'bytes': len(body)}

    def github(self):
        if not self.allow_network:
            raise PermissionError('network_not_allowed')
        import github_read
        return github_read.Client(self)


def now():
    return datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def where_run():
    return 'github_actions' if os.environ.get('GITHUB_ACTIONS') == 'true' else 'local_dev'


def run_one(spec, module, args):
    rev, clean = git_state()
    document = {'schema': receipt.SCHEMA, 'eval_id': spec['id'], 'eval_version': spec['version'],
                'line': spec['line'], 'kind': spec['kind'], 'mode': spec['mode'], 'code_rev': rev,
                'tree_clean': clean, 'dataset_sha256': None, 'inputs': {},
                'judge': {'model': None, 'prompt_sha256': None}, 'scope': {}, 'started_at': now(),
                'finished_at': None, 'status': 'error', 'metrics': {}, 'targets': {}, 'cases': [],
                'error': None, 'where_run': where_run()}
    root = production_root()
    ctx = Context(spec, args.allow_network, module.HARNESS_DIR, root)
    if needs_production(spec) and (root is None or not root.is_dir()):
        document.update(status='not_evaluated', error='production_root_missing: set EVAL_PRODUCTION_ROOT')
    elif spec['needs_model'] and not args.allow_model:
        document.update(status='not_evaluated', error='model_not_allowed')
    elif spec['needs_network'] and not args.allow_network:
        document.update(status='not_evaluated', error='network_not_allowed')
    elif hasattr(module, 'precondition') and (missing := module.precondition(ctx)):
        document.update(status='not_evaluated', error=f'precondition: {missing}'[:500])
    else:
        try:
            if needs_production(spec):
                prod_rev, prod_clean = git_state(root)
                ctx.scope['production_rev'] = {'repo': os.environ.get('EVAL_PRODUCTION_REPO') or 'unspecified',
                                               'rev': prod_rev, 'tree_clean': prod_clean}
            if spec['dataset'].startswith('datasets/'):
                document['dataset_sha256'] = receipt.tree_sha256(ctx.dataset())
            result = module.run(ctx)
            document['metrics'], document['cases'] = result['metrics'], result['cases']
            document['judge'] = result.get('judge', document['judge'])
            targets = {name: {'target': m['target'], 'met': met(document['metrics'][name], m['target'])}
                       for name, m in spec['metrics'].items() if m.get('target')}
            document['targets'] = targets
            document['status'] = 'pass' if all(t['met'] for t in targets.values()) else 'fail'
        except Exception as exc:  # recorded, never mistaken for a quality result
            document.update(status='error', error=f'{type(exc).__name__}: {exc}'[:500])
    document['inputs'], document['scope'], document['finished_at'] = ctx.inputs, ctx.scope, now()
    return document


def summary(document, sha):
    line = f"{document['eval_id']} v{document['eval_version']} {document['status']} {sha[:12]}"
    for name, value in document['metrics'].items():
        target = document['targets'].get(name)
        mark = '' if not target else (' ok' if target['met'] else f" MISS {target['target']}")
        line += f'\n  {name} = {value}{mark}'
    if document['error']:
        line += f"\n  error: {document['error']}"
    return line


def comparable(a, b):
    return all(a[key] == b[key] for key in ('eval_id', 'eval_version', 'dataset_sha256'))


def compare(a, b):
    if not comparable(a, b):
        return {'comparable': False, 'reason': 'eval_id, eval_version or dataset_sha256 differ',
                'a': {k: a[k] for k in ('eval_id', 'eval_version', 'dataset_sha256', 'metrics')},
                'b': {k: b[k] for k in ('eval_id', 'eval_version', 'dataset_sha256', 'metrics')}}
    deltas = {name: round(b['metrics'][name] - a['metrics'][name], 6)
              for name in a['metrics'] if name in b['metrics']}
    before = {case['id']: case['ok'] for case in a['cases'] if 'ok' in case}
    after = {case['id']: case['ok'] for case in b['cases'] if 'ok' in case}
    flips = [{'id': key, 'from': before[key], 'to': after[key]}
             for key in sorted(before.keys() & after.keys()) if before[key] != after[key]]
    return {'comparable': True, 'deltas': deltas, 'flips': flips,
            'only_in_a': sorted(before.keys() - after.keys()), 'only_in_b': sorted(after.keys() - before.keys())}


def main(argv=None):
    parser = argparse.ArgumentParser(prog='evals/runner/runner.py')
    sub = parser.add_subparsers(dest='command', required=True)
    sub.add_parser('list')
    run = sub.add_parser('run')
    run.add_argument('ids', nargs='*')
    run.add_argument('--line', choices=LINES)
    run.add_argument('--out', required=True)
    run.add_argument('--allow-network', action='store_true')
    run.add_argument('--allow-model', action='store_true')
    cmp = sub.add_parser('compare')
    cmp.add_argument('a')
    cmp.add_argument('b')
    base = sub.add_parser('baseline')
    base.add_argument('eval_id')
    base.add_argument('receipt')
    args = parser.parse_args(argv)
    specs = discover()
    if args.command == 'list':
        for spec, _ in specs.values():
            print(f"{spec['id']}\tv{spec['version']}\t{spec['line']}\t{spec['kind']}\t{spec['mode']}\t{spec['subject']}")
        return 0
    if args.command == 'compare':
        print(json.dumps(compare(receipt.load(args.a), receipt.load(args.b)), ensure_ascii=False, indent=1))
        return 0
    if args.command == 'baseline':
        document = receipt.load(args.receipt)
        if document['eval_id'] != args.eval_id or document['status'] not in {'pass', 'fail'}:
            print('baseline_requires_evaluated_receipt_of_same_eval', file=sys.stderr)
            return 2
        pin = {'eval_id': document['eval_id'], 'eval_version': document['eval_version'],
               'dataset_sha256': document['dataset_sha256'], 'receipt_sha256': Path(args.receipt).stem,
               'metrics': document['metrics'], 'code_rev': document['code_rev'],
               'where_run': document['where_run'], 'tree_clean': document['tree_clean']}
        if args.eval_id not in specs:
            print('baseline_unknown_eval', file=sys.stderr)
            return 2
        folder = specs[args.eval_id][1].HARNESS_DIR / 'baselines'
        folder.mkdir(exist_ok=True)
        (folder / f'{args.eval_id}.json').write_text(json.dumps(pin, indent=1, sort_keys=True) + '\n')
        return 0
    chosen = [specs[i] for i in args.ids] if args.ids else [
        item for item in specs.values() if args.line in (None, item[0]['line'])]
    if not chosen:
        print('no_evals_selected', file=sys.stderr)
        return 2
    code = 0
    for spec, module in chosen:
        document = run_one(spec, module, args)
        sha, _ = receipt.write(args.out, document)
        print(summary(document, sha))
        if document['status'] in {'error', 'not_evaluated'}:
            code = 2
        elif document['status'] == 'fail' and spec['mode'] == 'gate':
            code = max(code, 1)
    return code


if __name__ == '__main__':
    sys.exit(main())
