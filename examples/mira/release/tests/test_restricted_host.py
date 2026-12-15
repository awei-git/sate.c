"""Offline host simulation; never invokes Docker, systemd or AWS."""
import hashlib
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Event
from types import SimpleNamespace
import sys

import pytest
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import restricted_host as host


@pytest.fixture
def setup_host(tmp_path, monkeypatch):
    paths = {workload:tmp_path/str(path).lstrip('/')
             for workload,path in host.CONFIGURATION_PATHS.items()}
    for path in set(paths.values()):
        path.parent.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(host, 'CONFIGURATION_PATHS', paths)
    config = paths['mira']
    raw = ('MIRA_CREATOR_IMAGE=sha256:'+'a'*64+'\nANALYZER_IMAGE=sha256:'+'c'*64+'\n').encode()
    config.write_bytes(raw)
    paths['example-workload'].write_text('EXAMPLE_WORKLOAD_IMAGE=sha256:'+'f'*64+'\n')
    unit_bytes = b'reviewed unit'
    units = {f'{name}.{kind}':hashlib.sha256(unit_bytes).hexdigest()
             for names in host.WORKLOADS.values() for name in names[1] for kind in ('timer','service')}
    repositories = {workload:'123456789012.dkr.ecr.us-east-1.amazonaws.com/'+workload for workload in host.WORKLOADS}
    backend = host.ImageBackend({'repositories':repositories,'unit_sha256':units})
    calls=[]
    behavior={'user':'10001:10001','service':'inactive','override':'',
              'entrypoint':['python','-m','mira.cloud_cli']}
    def command(argv):
        calls.append(argv)
        if argv[1:3] == ['image','inspect']:
            return json.dumps([{'Id':'sha256:'+'b'*64,'Architecture':'arm64','Os':'linux',
                                'Config':{'User':behavior['user'],'Entrypoint':behavior['entrypoint']}}])
        if argv[1]=='show':
            if '--property=DropInPaths' in argv:return behavior['override']
            return 'active' if argv[2].endswith('.timer') else behavior['service']
        return ''
    monkeypatch.setattr(host,'run',command)
    monkeypatch.setattr(host,'root_file',lambda path: Path(path).read_bytes() if Path(path) in paths.values() else unit_bytes)
    candidate=SimpleNamespace(fields={'workload':'mira','operation':'activate','image_digest':'sha256:'+'d'*64,
                                      'source_commit':'e'*40,'config_digest':hashlib.sha256(raw).hexdigest()})
    return backend,candidate,config,raw,calls,behavior


def test_switch_updates_one_image_and_restores_only_existing_timer(setup_host):
    backend,candidate,config,raw,calls,behavior=setup_host
    checkpoints=[]
    receipt=backend.execute(candidate,checkpoints.append)
    assert config.read_bytes()==raw.replace(b'a'*64,b'b'*64)
    assert receipt['before_image']=='sha256:'+'a'*64 and receipt['after_image']=='sha256:'+'b'*64
    assert checkpoints[-1]['phase']=='switched_before_timer_restore'
    assert checkpoints[-2]['restore_timers']==['mira-creator.timer']
    assert ['/usr/bin/systemctl','stop','mira-creator.timer'] in calls
    assert calls[-1]==['/usr/bin/systemctl','start','mira-creator.timer']
    assert not any('enable' in command or (command[1]=='start' and command[-1].endswith('.service')) for command in calls)


@pytest.mark.parametrize('field,value,error',[('user','root','invalid_runtime_image'),('service','active','workload_busy'),('override','/etc/unsafe.conf','unreviewed_service_override')])
def test_unreviewed_boundary_or_running_job_blocks_switch(setup_host,field,value,error):
    backend,candidate,config,raw,calls,behavior=setup_host
    behavior[field]=value
    with pytest.raises(ValueError,match=error):backend.execute(candidate,lambda event:None)
    assert config.read_bytes()==raw
    assert not any(command[1] in {'stop','start'} for command in calls)


@pytest.mark.parametrize('entrypoint',[None,['python','-m','uvicorn','collector.api:app']])
def test_wrong_entrypoint_rejected_before_any_effect(setup_host,entrypoint):
    # Regression for an incident: the builder shipped another workload's
    # Dockerfile stage (Entrypoint=null) and the boundary check passed it;
    # the first post-switch tick then exited 127.
    backend,candidate,config,raw,calls,behavior=setup_host
    behavior['entrypoint']=entrypoint
    with pytest.raises(ValueError,match='workload_image_contract_mismatch'):backend.execute(candidate,lambda event:None)
    assert config.read_bytes()==raw
    assert not any(command[1] in {'stop','start'} for command in calls)


def test_config_compare_and_swap_rejects_changed_state(setup_host):
    backend,candidate,config,raw,calls,behavior=setup_host
    config.write_bytes(raw+b'\n')
    with pytest.raises(ValueError,match='configuration_changed'):backend.execute(candidate,lambda event:None)
    assert calls==[]


def test_prepare_never_changes_image_or_timers(setup_host):
    backend,candidate,config,raw,calls,behavior=setup_host
    candidate.fields['operation']='prepare'
    receipt=backend.execute(candidate,lambda event:None)
    assert 'prepared_image' in receipt and config.read_bytes()==raw
    assert not any(command[1] in {'stop','start'} for command in calls)


def test_cross_workload_lock_covers_replace_and_timer_restoration(setup_host, monkeypatch):
    backend,candidate,config,raw,calls,behavior=setup_host
    other = host.ImageBackend(backend.policy)
    other_candidate = SimpleNamespace(fields={**candidate.fields, 'workload':'analyzer'})
    before_replace, allow_replace, before_restore, allow_restore = (Event() for _ in range(4))
    replace, command = host.os.replace, host.run

    def paused_replace(source, target):
        if not before_replace.is_set():
            before_replace.set()
            assert allow_replace.wait(5), 'test did not release configuration replacement'
        return replace(source, target)

    def paused_command(argv):
        if argv[1:] == ['start','mira-creator.timer']:
            before_restore.set()
            assert allow_restore.wait(5), 'test did not release timer restoration'
        return command(argv)

    monkeypatch.setattr(host.os, 'replace', paused_replace)
    monkeypatch.setattr(host, 'run', paused_command)
    with ThreadPoolExecutor(max_workers=2) as workers:
        first = workers.submit(backend.execute, candidate, lambda event:None)
        try:
            # The first workload has passed its final check, but not replaced
            # the file. Separate backend instances must share the OS file lock.
            assert before_replace.wait(5)
            competing = workers.submit(other.execute, other_candidate, lambda event:None)
            with pytest.raises(RuntimeError, match='host_configuration_busy'):
                competing.result(timeout=5)
            assert config.read_bytes() == raw

            allow_replace.set()
            assert before_restore.wait(5)
            changed = raw.replace(b'a'*64, b'b'*64)
            assert config.read_bytes() == changed
            # Even a candidate for the new config cannot enter until the first
            # workload's previously active timers have finished restoration.
            current_candidate = SimpleNamespace(fields={**other_candidate.fields,
                'config_digest':hashlib.sha256(changed).hexdigest()})
            competing = workers.submit(other.execute, current_candidate, lambda event:None)
            with pytest.raises(RuntimeError, match='host_configuration_busy'):
                competing.result(timeout=5)
            assert not any(argv[1] in {'stop','start'} and argv[2].startswith('analyzer-') for argv in calls)
        finally:
            allow_replace.set()
            allow_restore.set()
        assert first.result(timeout=5)['after_image'] == 'sha256:'+'b'*64

    with pytest.raises(ValueError, match='host_configuration_changed'):
        other.execute(other_candidate, lambda event:None)
    # A separately approved current configuration may proceed after unlock;
    # it preserves the first workload's update rather than losing it.
    other.execute(current_candidate, lambda event:None)
    assert config.read_bytes() == raw.replace(b'a'*64,b'b'*64).replace(b'c'*64,b'b'*64)


def test_lock_contention_retains_claim_without_timer_mutation(setup_host, tmp_path):
    from release_receipts import ReceiptStore, ReconciliationRequired
    backend,candidate,config,raw,calls,behavior=setup_host
    candidate.fields['execution_id'] = '11111111-1111-4111-8111-111111111111'
    candidate.digest = 'f'*64
    release = SimpleNamespace(candidate=candidate, expires_at=200)
    store = ReceiptStore(tmp_path/'receipts.sqlite')
    try:
        with host.config_lock(config):
            with pytest.raises(RuntimeError, match='host_configuration_busy'):
                host.execute_once(release, store, backend, now=150)
        with pytest.raises(ReconciliationRequired, match='previous_outcome_unknown'):
            host.execute_once(release, store, backend, now=151)
        assert config.read_bytes() == raw
        assert not any(argv[1] in {'stop','start'} for argv in calls)
    finally:
        store.close()


@pytest.mark.parametrize('kind', ['symlink','hardlink','public_mode'])
def test_unsafe_configuration_lock_blocks_before_timer_mutation(setup_host, kind):
    backend,candidate,config,raw,calls,behavior=setup_host
    lock = config.with_name('.images.lock')
    if kind == 'symlink':
        lock.symlink_to(config)
    elif kind == 'hardlink':
        config.chmod(0o600)
        lock.hardlink_to(config)
    else:
        lock.touch(mode=0o644)
        lock.chmod(0o644)
    with pytest.raises((OSError, ValueError)):
        backend.execute(candidate, lambda event:None)
    assert config.read_bytes() == raw
    assert not any(argv[1] in {'stop','start'} for argv in calls)


def test_fixed_configuration_paths_match_actual_unit_environment_files():
    # Do not use the filesystem fixture: it must not mask the production mapping.
    backend = host.ImageBackend({'configuration_paths': {'example-workload': '/tmp/untrusted'}})
    source = Path(host.__file__).parent/'units'
    for workload, (_, services) in host.WORKLOADS.items():
        candidate = SimpleNamespace(fields={'workload':workload, 'config_path':'/tmp/untrusted'})
        selected = backend.configuration_path(candidate)
        assert selected == Path('/etc/example-workload/image.conf' if workload == 'example-workload'
                                else '/etc/mira-content/images.conf')
        for service in services:
            files = [line.partition('=')[2] for line in (source/(service+'.service')).read_text().splitlines()
                     if line.startswith('EnvironmentFile=')]
            assert str(selected) in files
    with pytest.raises(KeyError):
        backend.configuration_path(SimpleNamespace(fields={'workload':'../../untrusted'}))


def private_candidate(backend, candidate, operation='activate'):
    selected = SimpleNamespace(fields={**candidate.fields, 'workload':'example-workload', 'operation':operation})
    path = backend.configuration_path(selected)
    selected.fields['config_digest'] = hashlib.sha256(path.read_bytes()).hexdigest()
    return selected, path


@pytest.mark.parametrize('operation', ['activate', 'rollback'])
def test_private_workload_switch_changes_only_actual_private_binding(setup_host, operation):
    backend,candidate,config,raw,calls,behavior = setup_host
    selected, private = private_candidate(backend,candidate,operation)
    before = private.read_bytes()
    receipt = backend.execute(selected,lambda event:None)
    assert private.read_bytes() == before.replace(b'f'*64,b'b'*64)
    assert private.stat().st_mode & 0o777 == 0o600
    assert config.read_bytes() == raw
    assert receipt['before_image'] == 'sha256:'+'f'*64
    assert receipt['after_image'] == 'sha256:'+'b'*64
    assert [argv[1:] for argv in calls if argv[1] in {'stop','start'}] == [
        ['stop','example-workload-daily.timer'], ['start','example-workload-daily.timer']]
    assert private.with_name('.images.lock').exists()
    assert not config.with_name('.images.lock').exists()


def test_private_workload_prepare_validates_private_config_without_changing_either_file(setup_host):
    backend,candidate,config,raw,calls,behavior = setup_host
    selected, private = private_candidate(backend,candidate,'prepare')
    before = private.read_bytes()
    receipt = backend.execute(selected,lambda event:None)
    assert receipt['prepared_image'] == 'sha256:'+'b'*64
    assert private.read_bytes() == before and config.read_bytes() == raw
    assert not any(argv[1] in {'stop','start'} for argv in calls)
    assert not private.with_name('.images.lock').exists()


def test_private_workload_never_falls_back_to_legacy_shared_key(setup_host):
    backend,candidate,config,raw,calls,behavior = setup_host
    selected, private = private_candidate(backend,candidate)
    shared = raw+b'EXAMPLE_WORKLOAD_IMAGE=sha256:'+b'f'*64+b'\n'
    config.write_bytes(shared)
    selected.fields['config_digest'] = hashlib.sha256(shared).hexdigest()
    private.unlink()
    with pytest.raises(FileNotFoundError):
        backend.execute(selected,lambda event:None)
    assert calls == [] and config.read_bytes() == shared and not private.exists()


def test_private_workload_rejects_digest_of_shared_config_before_any_effect(setup_host):
    backend,candidate,config,raw,calls,behavior = setup_host
    selected, private = private_candidate(backend,candidate)
    before = private.read_bytes()
    selected.fields['config_digest'] = hashlib.sha256(raw).hexdigest()
    with pytest.raises(ValueError,match='host_configuration_changed'):
        backend.execute(selected,lambda event:None)
    assert calls == [] and config.read_bytes() == raw and private.read_bytes() == before


def test_private_workload_rejects_private_change_during_pull_before_timers(setup_host, monkeypatch):
    backend,candidate,config,raw,calls,behavior = setup_host
    selected, private = private_candidate(backend,candidate)
    changed = private.read_bytes()+b'\n'
    command = host.run
    def change_during_pull(argv):
        if argv[1] == 'pull':
            private.write_bytes(changed)
        return command(argv)
    monkeypatch.setattr(host,'run',change_during_pull)
    with pytest.raises(ValueError,match='host_configuration_changed'):
        backend.execute(selected,lambda event:None)
    assert private.read_bytes() == changed and config.read_bytes() == raw
    assert not any(argv[1] in {'stop','start'} for argv in calls)


def test_private_workload_lock_survives_replace_through_restore_and_is_independent(setup_host, monkeypatch):
    backend,candidate,config,raw,calls,behavior = setup_host
    selected, private = private_candidate(backend,candidate)
    before_restore, allow_restore = Event(), Event()
    command = host.run
    def pause_restore(argv):
        if argv[1:] == ['start','example-workload-daily.timer'] and not before_restore.is_set():
            before_restore.set()
            assert allow_restore.wait(5), 'test did not release private-workload timer restoration'
        return command(argv)
    monkeypatch.setattr(host,'run',pause_restore)
    with ThreadPoolExecutor(max_workers=1) as workers:
        first = workers.submit(backend.execute,selected,lambda event:None)
        try:
            assert before_restore.wait(5)
            lock = private.with_name('.images.lock')
            inode = lock.stat().st_ino
            current, _ = private_candidate(backend,candidate)
            # Same backend instance can operate on the independent shared file;
            # a mutable per-execution self.config must not redirect either run.
            backend.execute(candidate,lambda event:None)
            shared_after = raw.replace(b'a'*64,b'b'*64)
            assert config.read_bytes() == shared_after
            other = host.ImageBackend(backend.policy)
            with pytest.raises(RuntimeError,match='host_configuration_busy'):
                other.execute(current,lambda event:None)
            assert lock.stat().st_ino == inode
        finally:
            allow_restore.set()
        assert first.result(timeout=5)['after_image'] == 'sha256:'+'b'*64
    assert lock.exists() and lock.stat().st_ino == inode
    assert private.read_text() == 'EXAMPLE_WORKLOAD_IMAGE=sha256:'+'b'*64+'\n'
    assert config.read_bytes() == shared_after
    with pytest.raises(ValueError,match='host_configuration_changed'):
        backend.execute(selected,lambda event:None)
