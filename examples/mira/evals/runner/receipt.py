"""Eval receipts: schema 1, content-addressed, written once, never overwritten.

A receipt is a JSON document named by the sha256 of its canonical bytes, opened
with mode 'xb', plus an append-only index.jsonl per results directory.
"""
import hashlib
import json
from pathlib import Path
import re

SCHEMA = 1
STATUSES = {'pass', 'fail', 'error', 'not_evaluated'}
WHERE = {'github_actions', 'aws', 'local_dev'}
KEYS = {'schema', 'eval_id', 'eval_version', 'line', 'kind', 'mode', 'code_rev', 'tree_clean',
        'dataset_sha256', 'inputs', 'judge', 'scope', 'started_at', 'finished_at', 'status',
        'metrics', 'targets', 'cases', 'error', 'where_run'}
SHA = re.compile(r'[a-f0-9]{64}')


def canonical(document):
    return json.dumps(document, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode()


def tree_sha256(path):
    """Digest of every file under path (relative names and bytes), or of one file."""
    path = Path(path)
    files = sorted(p for p in path.rglob('*') if p.is_file()) if path.is_dir() else [path]
    digest = hashlib.sha256()
    for item in files:
        name = item.relative_to(path).as_posix() if path.is_dir() else item.name
        body = item.read_bytes()
        digest.update(f'{name}\0{len(body)}\0'.encode())
        digest.update(body)
    return digest.hexdigest()


def validate(document):
    if not isinstance(document, dict) or set(document) != KEYS or document['schema'] != SCHEMA:
        raise ValueError('receipt_keys')
    if document['status'] not in STATUSES or document['where_run'] not in WHERE:
        raise ValueError('receipt_status')
    if not isinstance(document['eval_version'], int) or document['eval_version'] < 1:
        raise ValueError('receipt_version')
    if document['dataset_sha256'] is not None and not SHA.fullmatch(document['dataset_sha256']):
        raise ValueError('receipt_dataset_digest')
    if not re.fullmatch(r'[a-f0-9]{40}|unknown', document['code_rev']):
        raise ValueError('receipt_code_rev')
    for name, item in document['inputs'].items():
        if set(item) != {'sha256', 'bytes'} or not SHA.fullmatch(item['sha256']):
            raise ValueError('receipt_input:' + name)
    if set(document['judge']) != {'model', 'prompt_sha256'}:
        raise ValueError('receipt_judge')
    if not all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in document['metrics'].values()):
        raise ValueError('receipt_metric_value')
    if document['status'] == 'error' and not document['error']:
        raise ValueError('receipt_error_missing')
    return document


def write(directory, document):
    """Write the receipt under <directory>/<eval_id>/<sha>.json; returns (sha, path)."""
    body = canonical(validate(document))
    sha = hashlib.sha256(body).hexdigest()
    folder = Path(directory) / document['eval_id']
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f'{sha}.json'
    try:
        with open(path, 'xb') as handle:
            handle.write(body + b'\n')
    except FileExistsError:
        if path.read_bytes().rstrip(b'\n') != body:
            raise ValueError('receipt_collision') from None
        return sha, path
    with open(Path(directory) / 'index.jsonl', 'a', encoding='utf-8') as index:
        index.write(json.dumps({'sha256': sha, 'eval_id': document['eval_id'],
                                'eval_version': document['eval_version'], 'status': document['status'],
                                'finished_at': document['finished_at'], 'where_run': document['where_run']},
                               sort_keys=True) + '\n')
    return sha, path


def load(path):
    raw = Path(path).read_bytes().rstrip(b'\n')
    document = validate(json.loads(raw))
    if Path(path).stem != hashlib.sha256(raw).hexdigest():
        raise ValueError('receipt_name_mismatch')
    return document
