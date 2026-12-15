"""Read-only GitHub REST client for dispatch evals. GET only; never mutates.

Token comes from GITHUB_TOKEN or GH_TOKEN. In Actions the workflow token sees
only its own repository; a scheduled job can pass a fine-grained, read-only token
over the owner's repositories instead. EVAL_GITHUB_TOKEN_SOURCE names which token
ran, and receipts record it together with the repositories that were visible.

With EVAL_GITHUB_READ_ONLY=1 (set in CI) the client refuses a classic token that
carries write scopes. Fine-grained and Actions tokens send no X-OAuth-Scopes
header; their permissions are fixed where the token is created.
"""
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request

API = 'https://api.github.com'
SEARCH_CAP = 1000
WRITE_SCOPES = re.compile(r'^(?:repo|public_repo|workflow|delete_repo|write:.*|admin:.*)$')


def write_scopes(header):
    """Write-capable classic OAuth scopes listed in an X-OAuth-Scopes header."""
    return sorted(s for s in (part.strip() for part in (header or '').split(',')) if WRITE_SCOPES.match(s))


def retryable(exc):
    """Rate limits and transient server errors. A 403 is a rate limit only when GitHub says so;
    otherwise it is a permission error and retrying it just sleeps."""
    if exc.code in (429, 502, 503, 504):
        return True
    headers = exc.headers or {}
    return exc.code == 403 and bool(headers.get('Retry-After') or headers.get('X-RateLimit-Remaining') == '0')


class Client:
    def __init__(self, ctx):
        self.ctx = ctx
        self.token = os.environ.get('GITHUB_TOKEN') or os.environ.get('GH_TOKEN')
        if not self.token:
            raise PermissionError('github_token_missing')
        self.read_only = os.environ.get('EVAL_GITHUB_READ_ONLY') == '1'
        self.bodies, self.checked = [], False
        ctx.scope['token_source'] = os.environ.get('EVAL_GITHUB_TOKEN_SOURCE') or 'unspecified'

    def _check_token(self, headers):
        """On the first response: refuse write scopes when read-only is required; note expiry."""
        self.checked = True
        scopes = write_scopes(headers.get('X-OAuth-Scopes'))
        if self.read_only and scopes:
            raise PermissionError('token_not_read_only: ' + ','.join(scopes))
        # Absent for tokens without an expiry and for the Actions token; say so instead of omitting it.
        self.ctx.scope['token_expires'] = headers.get('GitHub-Authentication-Token-Expiration') or 'not_reported'

    def _get(self, url):
        request = urllib.request.Request(url, headers={
            'Authorization': f'Bearer {self.token}', 'Accept': 'application/vnd.github+json',
            'X-GitHub-Api-Version': '2022-11-28', 'User-Agent': 'eval-runner'})
        for attempt in range(3):
            try:
                with urllib.request.urlopen(request, timeout=30) as response:
                    body = response.read()
                    links = response.headers.get('Link') or ''
                    if not self.checked:
                        self._check_token(response.headers)
                break
            except urllib.error.HTTPError as exc:
                if retryable(exc) and attempt < 2:
                    time.sleep(10 * (attempt + 1))
                    continue
                raise
        self.bodies.append(body)
        found = re.search(r'<([^>]+)>;\s*rel="next"', links)
        return json.loads(body), found.group(1) if found else None

    def get_all(self, path, **params):
        url = f'{API}{path}?' + urllib.parse.urlencode({'per_page': 100, **params})
        items = []
        while url:
            page, url = self._get(url)
            if isinstance(page, dict) and 'items' in page:
                self._check_search(params.get('q', path), page)
                items.extend(page['items'])
            else:
                items.extend(page)
        return items

    def _check_search(self, query, page):
        """Search serves at most 1000 results per query: refuse a count we cannot read in full,
        and record queries GitHub answered with incomplete_results (a search timeout)."""
        if page.get('total_count', 0) > SEARCH_CAP:
            raise RuntimeError(f'search_over_cap: {page["total_count"]} > {SEARCH_CAP} for {query}')
        if page.get('incomplete_results'):
            incomplete = self.ctx.scope.setdefault('search_incomplete', [])
            if query not in incomplete:
                incomplete.append(query)

    def search_issues(self, query):
        return self.get_all('/search/issues', q=query)

    def finish(self):
        """Record one digest over every response body, in request order."""
        self.ctx.record_input('github_responses', b'\n'.join(self.bodies))


AGENT_LABELS = ('agent/claude', 'agent/codex', 'agent/gpt', 'agent/orchestrator', 'agent/auto')


def agent_issues(client, owner):
    """Every issue (not PR) under owner carrying any agent/* label, keyed by repo#number."""
    if not owner:
        raise ValueError('github_owner_required')
    found = {}
    for label in AGENT_LABELS:
        for item in client.search_issues(f'user:{owner} is:issue label:"{label}"'):
            repo = item['repository_url'].rsplit('/', 2)
            found[f'{repo[-2]}/{repo[-1]}#{item["number"]}'] = item
    client.ctx.scope.update({'owner': owner, 'agent_labels': list(AGENT_LABELS),
                             'repositories_visible': sorted({k.split('#')[0] for k in found}),
                             'issues': len(found)})
    return found


def labels(item):
    return sorted(label['name'] for label in item['labels'])
