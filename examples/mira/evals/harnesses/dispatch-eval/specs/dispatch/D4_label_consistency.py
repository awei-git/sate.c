"""D4: every agent/* issue carries exactly one in-vocabulary queue/ label consistent with open/closed.

Report only: the eval never edits labels. The vocabulary is the dispatcher's (dispatch/poller.sh);
queue/done and queue/in-progress are off-vocabulary aliases of queue/completed and queue/running.
Open + queue/completed is the normal "delivered, awaiting a human close" state, so it is counted
but is not a violation. The owner whose issues are read comes from EVAL_GITHUB_OWNER; without it
the eval is recorded as not_evaluated.
"""
import os

import github_read

SPEC = {
    'id': 'D4_label_consistency',
    'version': 1,
    'line': 'dispatch',
    'kind': 'deterministic',
    'subject': 'queue/ label vocabulary, uniqueness and open/closed consistency',
    'question': 'can a machine read the state of the dispatch board correctly',
    'dataset': 'github:owner:$EVAL_GITHUB_OWNER agent/* issues',
    'metrics': {
        'issues': {'direction': 'none'},
        'violations': {'direction': 'down', 'target': '== 0'},
        'open_violations': {'direction': 'down'},
        'no_queue_label': {'direction': 'down'},
        'multiple_queue_labels': {'direction': 'down'},
        'off_vocabulary': {'direction': 'down'},
        'closed_not_completed': {'direction': 'down'},
        'open_completed_awaiting_close': {'direction': 'none'},
    },
    'mode': 'track',
    'needs_model': False,
    'needs_network': True,
}

VOCABULARY = {'queue/ready', 'queue/running', 'queue/awaiting-approval', 'queue/awaiting-input',
              'queue/blocked', 'queue/completed'}


def precondition(ctx):
    if not os.environ.get('EVAL_GITHUB_OWNER'):
        return 'EVAL_GITHUB_OWNER not set'
    return None


def classify(state, names):
    queue = [n for n in names if n.startswith('queue/')]
    problems = []
    if not queue:
        problems.append('no_queue_label')
    if len(queue) > 1:
        problems.append('multiple_queue_labels')
    if any(n not in VOCABULARY for n in queue):
        problems.append('off_vocabulary')
    if state == 'closed' and queue and not set(queue) <= {'queue/completed', 'queue/done'}:
        problems.append('closed_not_completed')
    return queue, problems


def run(ctx):
    client = ctx.github()
    issues = github_read.agent_issues(client, os.environ.get('EVAL_GITHUB_OWNER'))
    client.finish()
    counts = {name: 0 for name in ('no_queue_label', 'multiple_queue_labels', 'off_vocabulary',
                                    'closed_not_completed')}
    cases, awaiting_close = [], 0
    for key in sorted(issues):
        item = issues[key]
        queue, problems = classify(item['state'], github_read.labels(item))
        for problem in problems:
            counts[problem] += 1
        awaiting_close += item['state'] == 'open' and queue == ['queue/completed']
        cases.append({'id': key, 'state': item['state'], 'queue': queue, 'problems': problems,
                      'ok': not problems})
    metrics = {'issues': len(cases), 'violations': sum(not c['ok'] for c in cases),
               'open_violations': sum(not c['ok'] and c['state'] == 'open' for c in cases), **counts,
               'open_completed_awaiting_close': awaiting_close}
    return {'metrics': metrics, 'cases': cases}
