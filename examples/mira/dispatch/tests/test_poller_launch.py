"""The poller's launchd entry (dispatch/launch.sh): run.sh comes from the merged branch.

launch.sh is run against a local bare repo standing in for GitHub and temp dirs. Nothing touches a real
launchd job or ~/.claude.
"""
import os
from pathlib import Path
import shutil
import subprocess

import pytest

LAUNCH = Path(__file__).resolve().parents[1] / 'launch.sh'
BRANCH = 'main'
SRC = 'dispatch/poller.sh'
needs_tools = pytest.mark.skipif(not (shutil.which('git') and shutil.which('perl')), reason='needs git and perl')

# run.sh stand-in: records that it ran, as which file, and with DRY or not
RUN_V = '#!/bin/bash\necho "v{v} $0 dry=$DRY" >> "$OUT/ran"\n'


def git(*a, cwd=None):
    return subprocess.run(['git', *a], cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


@pytest.fixture
def env(tmp_path):
    """origin (bare) with poller.sh v1 on BRANCH; an empty POLLER_HOME; a state dir."""
    origin, work = tmp_path / 'origin.git', tmp_path / 'work'
    git('init', '-q', '--bare', str(origin))
    git('init', '-q', '-b', BRANCH, str(work))
    git('config', 'user.email', 'test', cwd=work); git('config', 'user.name', 'test', cwd=work)
    (work / 'dispatch').mkdir(parents=True)
    out, home, state = (tmp_path / n for n in ('out', 'home', 'state'))
    for d in (out, home, state):
        d.mkdir()
    e = dict(os.environ, OUT=str(out), POLLER_HOME=str(home), POLLER_DIR=str(state))
    for k in ('DRY', 'NO_EXEC', 'POLLER_BRANCH', 'POLLER_REPO', 'POLLER_SRC'):
        e.pop(k, None)

    class Env:
        pass
    x = Env()
    x.__dict__.update(tmp=tmp_path, origin=origin, work=work, out=out, home=home, state=state, env=e)

    def push(text, name=SRC):
        (work / name).write_text(text)
        git('add', '-A', cwd=work); git('commit', '-q', '-m', 'c', cwd=work)
        git('push', '-q', str(origin), BRANCH, cwd=work)
        return git('rev-parse', 'HEAD', cwd=work)
    x.push = push
    x.rev1 = push(RUN_V.format(v=1))
    return x


def clone(x):
    git('clone', '-q', '--no-checkout', '--branch', BRANCH, str(x.origin), str(x.home / 'repo'))


def launch(x, **extra):
    return subprocess.run(['/bin/bash', str(LAUNCH)], env=dict(x.env, **extra), capture_output=True, text=True,
                          timeout=60)


def ran(x):
    p = x.out / 'ran'
    return p.read_text().splitlines() if p.exists() else []


def log(x):
    p = x.state / 'run.log'
    return p.read_text() if p.exists() else ''


def test_script_parses():
    subprocess.run(['bash', '-n', str(LAUNCH)], check=True)


@needs_tools
def test_fetches_branch_and_runs_the_copy(env):
    clone(env)
    assert launch(env).returncode == 0
    assert ran(env) == [f'v1 {env.home}/run.sh dry=']
    assert (env.home / 'run.sh.rev').read_text().strip() == env.rev1
    rev2 = env.push(RUN_V.format(v=2))
    launch(env)
    assert ran(env)[-1].startswith('v2 ')
    assert (env.home / 'run.sh.rev').read_text().strip() == rev2
    assert f'{env.rev1[:7]} -> {rev2[:7]}' in log(env)


@needs_tools
def test_running_dispatcher_keeps_its_file(env):
    """The new copy is renamed over the old one: an open run.sh (a busy dispatcher) is a different inode."""
    clone(env)
    launch(env, NO_EXEC='1')
    before = (env.home / 'run.sh').stat().st_ino
    with open(env.home / 'run.sh') as held:
        env.push(RUN_V.format(v=2))
        launch(env, NO_EXEC='1')
        assert 'v1' in held.read()
    assert (env.home / 'run.sh').stat().st_ino != before
    assert ran(env) == []                                   # NO_EXEC refreshes the copy and stops


@needs_tools
def test_unparsable_or_missing_script_keeps_last_good(env):
    clone(env)
    launch(env)
    env.push('#!/bin/bash\nif then fi (\n')
    launch(env)
    assert ran(env)[-1].startswith('v1 ')
    assert 'does not parse, keeping ' + env.rev1[:7] in log(env)
    git('rm', '-q', SRC, cwd=env.work)
    git('commit', '-q', '-m', 'rm', cwd=env.work); git('push', '-q', str(env.origin), BRANCH, cwd=env.work)
    launch(env)
    assert ran(env)[-1].startswith('v1 ')
    assert (env.home / 'run.sh.rev').read_text().strip() == env.rev1


@needs_tools
def test_fetch_failure_and_hold_keep_the_copy(env):
    clone(env)
    launch(env)
    env.push(RUN_V.format(v=2))
    (env.home / 'hold').touch()
    launch(env)
    assert ran(env)[-1].startswith('v1 ')
    (env.home / 'hold').unlink()
    shutil.move(env.origin, env.tmp / 'gone.git')
    launch(env)
    assert ran(env)[-1].startswith('v1 ')
    assert f'git fetch {BRANCH} failed, keeping run.sh at ' + env.rev1[:7] in log(env)


@needs_tools
def test_no_copy_no_run(env):
    (env.home / 'repo').mkdir()  # not a repo: fetch fails and there is nothing to fall back to
    r = launch(env)
    assert r.returncode == 1 and ran(env) == [] and 'no run.sh in' in log(env)


@needs_tools
def test_branch_repo_and_source_path_are_configurable(env):
    git('checkout', '-q', '-b', 'release', cwd=env.work)
    (env.work / 'ops').mkdir()
    (env.work / 'ops/run.sh').write_text(RUN_V.format(v=7))
    git('add', '-A', cwd=env.work); git('commit', '-q', '-m', 'r', cwd=env.work)
    git('push', '-q', str(env.origin), 'release', cwd=env.work)
    git('clone', '-q', '--no-checkout', '--branch', 'release', str(env.origin), str(env.tmp / 'elsewhere'))
    r = launch(env, POLLER_BRANCH='release', POLLER_REPO=str(env.tmp / 'elsewhere'), POLLER_SRC='ops/run.sh')
    assert r.returncode == 0 and ran(env) == [f'v7 {env.home}/run.sh dry=']
    assert '(release)' in log(env)
