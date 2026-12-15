"""Offline acceptance: real detached signatures, durable receipts, fake host I/O."""
import hashlib
import json
from pathlib import Path
import sqlite3
import sys
import uuid

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_release_authority import keys, bundle, authorize
from release_versions import VersionedBackend, public_config, RetainedImageBackend
from release_receipts import ReceiptStore, ReconciliationRequired, RejectedBeforeSwitch
from restricted_host import ImageRejected, execute_once


class Host:
    def __init__(self):
        self.image = 'sha256:'+'0'*64
        self.calls = []
        self.healthy = True
        self.lost = False
        self.prechecks = []
        self.contract_ok = True
        self.snapshot_ok = True

    def configuration(self, candidate=None):
        return ('MIRA_CREATOR_IMAGE='+self.image+'\n').encode()

    def precheck(self, candidate):
        self.prechecks.append(candidate.fields['execution_id'])
        if not self.contract_ok: raise ImageRejected('workload_image_contract_mismatch')

    def snapshot(self, candidate, destination):
        if not (self.contract_ok and self.snapshot_ok): raise ImageRejected('workload_image_contract_mismatch')
        destination.write_bytes(('complete offline image '+candidate.fields['image_digest']).encode())
        self.calls.append('save')
        return 'sha256:'+hashlib.sha256(candidate.fields['image_digest'].encode()).hexdigest()

    def execute(self, candidate, journal):
        before = self.image
        self.image = 'sha256:'+hashlib.sha256(candidate.fields['image_digest'].encode()).hexdigest()
        self.calls.append(candidate.fields['operation'])
        journal({'phase':'switched','after_image':self.image})
        if self.lost: raise TimeoutError('lost result')
        return dict(after_image=self.image, before_image=before)

    def execute_retained(self, candidate, journal, archive, image_id):
        assert archive.read_bytes() == ('complete offline image '+candidate.fields['image_digest']).encode()
        self.calls.append('load')
        return self.execute(candidate, journal)

    def healthcheck(self, candidate, receipt):
        self.calls.append('healthcheck')
        return self.healthy and receipt['after_image'] == self.image


def release(keys, host, index=1, *, operation='activate', version=None, changes=None):
    execution = str(uuid.UUID(int=index))
    source = f'{index:040x}'
    image = 'sha256:'+f'{index:064x}'
    if version:
        source, original_execution = version[3:43], version[44:]
        image = 'sha256:'+f'{int(source,16):064x}'
    values = dict(schema=2, source_commit=source, image_digest=image,
        execution_id=execution, operation=operation,
        version_id=version or 'v1-'+source+'-'+execution,
        config_digest=hashlib.sha256(host.configuration()).hexdigest())
    values.update(changes or {})
    return authorize(bundle(keys, candidate_changes=values,
        approval_changes={'execution_id':execution},
        attestation_changes={'source_commit':values['source_commit'],'image_digest':values['image_digest']}))


@pytest.fixture
def setup(tmp_path):
    host = Host()
    backend = VersionedBackend(host, tmp_path/'versions', trigger='test-approval-key')
    store = ReceiptStore(tmp_path/'receipts.sqlite')
    yield host, backend, store
    store.close()


def apply(setup, authorized):
    return execute_once(authorized, setup[2], setup[1], now=150)


def test_deploy_new_then_rollback_with_fresh_signatures_and_receipts(keys, setup):
    first = apply(setup, release(keys, setup[0], 1))
    second = apply(setup, release(keys, setup[0], 2))
    restored = apply(setup, release(keys, setup[0], 3, operation='rollback', version=first['version_id']))
    assert setup[0].image == first['after_image'] != second['after_image']
    assert restored['healthcheck'] == 'structural_passed'
    assert restored['application_accepted'] is False
    assert setup[0].calls == ['save','activate','healthcheck','save','activate','healthcheck','load','rollback','healthcheck']
    # Only activations pull a new image; rollback loads an already verified archive.
    assert setup[0].prechecks == [str(uuid.UUID(int=1)), str(uuid.UUID(int=2))]
    assert setup[2].db.execute("SELECT count(*) FROM receipts WHERE state='COMPLETED'").fetchone()[0] == 3
    original = json.loads((setup[1].root/first['version_id']/'receipt.json').read_bytes())
    assert original == first


def test_keep_five_complete_versions_protect_current_and_old_rollback(keys, setup):
    versions = [apply(setup, release(keys, setup[0], n))['version_id'] for n in range(1, 6)]
    apply(setup, release(keys, setup[0], 6, operation='rollback', version=versions[0]))
    sixth = apply(setup, release(keys, setup[0], 7))['version_id']
    retained = {path.name for path in setup[1].root.glob('v1-*')}
    assert len(retained) == 5
    assert versions[0] in retained and sixth in retained
    assert versions[1] not in retained
    for version in retained:
        setup[1].read(version)
        assert {p.name for p in (setup[1].root/version).iterdir()} == {'manifest.json','image.tar','config.json','receipt.json'}
    with pytest.raises(ValueError, match='not_retained'):
        apply(setup, release(keys, setup[0], 8, operation='rollback', version=versions[1]))


@pytest.mark.parametrize('failure', ['health','timeout'])
def test_unknown_switch_persists_and_cannot_retry_or_prune(keys, setup, failure):
    authorized = release(keys, setup[0])
    setup[0].healthy = failure != 'health'
    setup[0].lost = failure == 'timeout'
    with pytest.raises((RuntimeError, TimeoutError)): apply(setup, authorized)
    calls = list(setup[0].calls)
    with pytest.raises(ReconciliationRequired): apply(setup, authorized)
    assert setup[0].calls == calls
    state = json.loads((setup[1].root/'state.json').read_bytes())
    assert state['pending'] and not state['current']
    with pytest.raises(RuntimeError, match='cannot_prune'): setup[1].prune('mira', state)
    restarted = VersionedBackend(setup[0], setup[1].root, trigger='test-approval-key')
    with pytest.raises(RuntimeError, match='outcome_unknown'):
        restarted.execute(release(keys, setup[0], 2).candidate, lambda _: None)


def test_tampered_archive_blocks_rollback_before_effect(keys, setup):
    first = apply(setup, release(keys, setup[0]))
    (setup[1].root/first['version_id']/'image.tar').write_bytes(b'corruption')
    calls = list(setup[0].calls)
    with pytest.raises(ValueError, match='corrupt'):
        apply(setup, release(keys, setup[0], 2, operation='rollback', version=first['version_id']))
    assert setup[0].calls == calls


@pytest.mark.parametrize('value', ['../secret','v1-'+'a'*40+'-bad','$(id)'])
def test_invalid_signed_version_rejected(keys, setup, value):
    with pytest.raises(ValueError): release(keys, setup[0], changes={'version_id':value})


def test_configuration_never_archives_secrets(keys, setup):
    setup[0].configuration = lambda candidate=None: b'MIRA_CREATOR_IMAGE=sha256:'+b'0'*64+b'\nAPI_KEY=secret\n'
    with pytest.raises(ValueError, match='not_public'): apply(setup, release(keys, setup[0]))
    assert not list(setup[1].root.glob('v1-*'))
    for raw in [b'#secret', b'MIRA_CREATOR_IMAGE=secret', b'']:
        with pytest.raises(ValueError): public_config(raw)


def test_same_sha_distinct_execution_has_distinct_immutable_version(keys, setup):
    first = release(keys, setup[0], 1)
    apply(setup, first)
    second = release(keys, setup[0], 2, changes={'source_commit':first.candidate.fields['source_commit'],
        'version_id':'v1-'+first.candidate.fields['source_commit']+'-'+str(uuid.UUID(int=2))})
    apply(setup, second)
    assert len(list(setup[1].root.glob('v1-*'))) == 2
    calls = list(setup[0].calls)
    assert apply(setup, first)['version_id'] == first.candidate.fields['version_id']
    assert setup[0].calls == calls


def test_version_source_and_signed_target_must_match(keys, setup):
    first = apply(setup, release(keys, setup[0]))
    with pytest.raises(ValueError, match='binding_mismatch'):
        apply(setup, release(keys, setup[0], 2, operation='rollback', version=first['version_id'],
            changes={'image_digest':'sha256:'+'f'*64}))


def test_retained_transport_uses_fixed_load_without_pull(monkeypatch, tmp_path):
    import release_versions
    commands = []
    monkeypatch.setattr(release_versions, 'run', lambda argv: commands.append(argv))
    backend = RetainedImageBackend({})
    backend.archive = tmp_path/'image.tar'
    backend.pull('fixed-repo@sha256:abc')
    assert commands == [['/usr/bin/docker','image','load','--input',str(backend.archive)]]


def test_unversioned_switch_cannot_bypass_retention(keys, setup):
    old = authorize(bundle(keys))
    with pytest.raises(ValueError, match='version_contract_required'): apply(setup, old)
    assert setup[0].calls == []


def test_storage_symlink_rejected(keys, setup, tmp_path):
    setup[1].root.mkdir()
    (setup[1].root/'state.json').symlink_to(tmp_path/'other')
    with pytest.raises(ValueError, match='unsafe_version_storage'): apply(setup, release(keys, setup[0]))


def test_snapshot_saves_inspected_local_id_not_registry_digest(monkeypatch, tmp_path):
    import release_versions
    from release_contract import Candidate
    from types import MappingProxyType
    backend = RetainedImageBackend({})
    local_id = 'sha256:'+'d'*64
    candidate = Candidate('e'*64, MappingProxyType({'operation':'activate','image_digest':'sha256:'+'f'*64}))
    def execute(prepared, journal):
        assert prepared.fields['operation'] == 'prepare'
        return {'prepared_image':local_id}
    monkeypatch.setattr(backend, 'execute', execute)
    commands = []
    def save(argv, **kwargs):
        commands.append(argv)
        Path(argv[4]).write_bytes(b'complete image archive')
    monkeypatch.setattr(release_versions.subprocess, 'run', save)
    destination = tmp_path/'image.tar'
    assert backend.snapshot(candidate, destination) == local_id
    assert commands == [['/usr/bin/docker','image','save','--output',str(destination),local_id]]


def test_archive_transport_inspects_bound_local_id_and_clears_state(monkeypatch, tmp_path):
    backend = RetainedImageBackend({})
    local_id = 'sha256:'+'d'*64
    def execute(candidate, journal):
        assert backend.inspect_reference('repo@sha256:manifest') == local_id
        raise TimeoutError('unknown load')
    monkeypatch.setattr(backend, 'execute', execute)
    with pytest.raises(TimeoutError):
        backend.execute_retained(None, lambda _: None, tmp_path/'image.tar', local_id)
    assert backend.archive is None
    assert backend.inspect_reference('repo@sha256:manifest') == 'repo@sha256:manifest'


def test_real_version_configuration_requires_workload_aware_host_interface(monkeypatch):
    from restricted_host import ImageBackend
    from types import SimpleNamespace
    # A host backend without the workload-aware configuration_path() must fail
    # closed instead of falling back to a shared configuration file.
    monkeypatch.delattr(ImageBackend, 'configuration_path', raising=False)
    backend = RetainedImageBackend({})
    candidate = SimpleNamespace(fields={'workload':'example-workload'})
    with pytest.raises(RuntimeError, match='configuration_path_upgrade_required'):
        backend.configuration(candidate)
    with pytest.raises(RuntimeError, match='configuration_path_upgrade_required'):
        backend.healthcheck(candidate, {'after_image':'sha256:'+'b'*64})


def test_real_healthcheck_reads_private_binding_not_shared(monkeypatch, tmp_path):
    import release_versions
    from restricted_host import ImageBackend
    from types import SimpleNamespace
    shared = tmp_path/'images.conf'
    private = tmp_path/'image.conf'
    old, new = 'sha256:'+'a'*64, 'sha256:'+'b'*64
    shared.write_text('EXAMPLE_WORKLOAD_IMAGE='+new+'\n')
    private.write_text('EXAMPLE_WORKLOAD_IMAGE='+old+'\n')
    selected = []
    def configuration_path(self, candidate):
        # Contract seam of the host backend; configuration and healthcheck under
        # test remain the real production methods, not the fake Host used above.
        selected.append(candidate.fields['workload'])
        return private if candidate.fields['workload'] == 'example-workload' else shared
    monkeypatch.setattr(ImageBackend, 'configuration_path', configuration_path, raising=False)
    monkeypatch.setattr(release_versions, 'root_file', lambda path: path.read_bytes())
    commands = []
    def inspect(argv):
        commands.append(argv)
        return json.dumps([{'Id':new}])
    monkeypatch.setattr(release_versions, 'run', inspect)
    backend = RetainedImageBackend({})
    candidate = SimpleNamespace(fields={'workload':'example-workload'})
    receipt = {'after_image':new}
    assert backend.configuration(candidate) == private.read_bytes()
    assert backend.healthcheck(candidate, receipt) is False
    private.write_text('EXAMPLE_WORKLOAD_IMAGE='+new+'\n')
    assert backend.healthcheck(candidate, receipt) is True
    private.unlink()
    with pytest.raises(FileNotFoundError): backend.healthcheck(candidate, receipt)
    assert selected == ['example-workload']*4
    assert commands == [['/usr/bin/docker','image','inspect',new]]*2


def test_prune_skips_incomplete_debris_and_completes_release(keys, setup):
    # Regression for an incident: prune() crashed with
    # version_not_retained_or_incomplete on the empty debris directory left by
    # a failed execution AFTER a successful switch, so ReceiptStore
    # never finished and the successful execution stayed CLAIMED with the
    # workload lock held. Incomplete directories must be skipped (audited),
    # never allowed to block a successful release.
    host, backend, store = setup
    root = backend.root
    root.mkdir(mode=0o700, exist_ok=True)
    empty = root / ('v1-' + '0' * 40 + '-' + str(uuid.UUID(int=99)))
    empty.mkdir()
    corrupt = root / ('v1-' + '1' * 40 + '-' + str(uuid.UUID(int=100)))
    corrupt.mkdir()
    (corrupt / 'manifest.json').write_text('{broken')
    receipt = apply(setup, release(keys, host, 1))
    assert receipt['after_image'] == host.image
    assert store.db.execute(
        "SELECT count(*) FROM receipts WHERE state='COMPLETED'").fetchone()[0] == 1
    # Debris is left in place for operator reconciliation, never deleted here.
    assert empty.is_dir() and corrupt.is_dir()
    audit = (root / 'audit.log').read_text()
    assert 'incomplete_version_skipped_retained' in audit


def test_contract_mismatch_fails_before_pending_marker_without_debris(keys, setup):
    # The image contract used to be checked only in
    # snapshot(), after the pending marker and version directory existed, so a
    # wrong image left pending + CLAIMED + lock + debris for reconciliation.
    # Now no pending marker, version directory or version_pending checkpoint is
    # written, and the definite rejection is recorded as a terminal receipt
    # that releases the workload lock (never the execution itself).
    host, backend, store = setup
    host.contract_ok = False
    authorized = release(keys, host, 1)
    with pytest.raises(RejectedBeforeSwitch, match='workload_image_contract_mismatch'):
        apply(setup, authorized)
    assert host.prechecks == [authorized.candidate.fields['execution_id']]
    assert host.calls == []
    assert not list(backend.root.glob('v1-*'))
    assert not (backend.root/'state.json').exists()
    assert 'precheck_rejected_before_switch' in (backend.root/'audit.log').read_text()
    [(state, receipt)] = store.db.execute('SELECT state, receipt FROM receipts').fetchall()
    assert state == 'REJECTED_BEFORE_SWITCH'
    assert json.loads(receipt) == {'state':'REJECTED_BEFORE_SWITCH', 'reason':'workload_image_contract_mismatch',
        'phase':'precheck', 'version_id':authorized.candidate.fields['version_id']}
    assert store.db.execute('SELECT count(*) FROM workload_locks').fetchone()[0] == 0


def test_rejected_execution_replays_its_rejection_and_new_execution_reprechecks(keys, setup):
    host, backend, store = setup
    host.contract_ok = False
    rejected = release(keys, host, 1)
    with pytest.raises(RejectedBeforeSwitch): apply(setup, rejected)
    # Same execution and digest: the stored rejection, no new pull or precheck,
    # even after the image would now pass.
    host.contract_ok = True
    with pytest.raises(RejectedBeforeSwitch) as replay:
        apply(setup, rejected)
    assert replay.value.receipt['reason'] == 'workload_image_contract_mismatch'
    assert host.prechecks == [rejected.candidate.fields['execution_id']]
    # Same execution, different digest: conflict, never a fresh run.
    conflicting = release(keys, host, 1, changes={'image_digest':'sha256:'+'f'*64})
    assert conflicting.candidate.digest != rejected.candidate.digest
    with pytest.raises(ReconciliationRequired, match='execution_digest_conflict'):
        apply(setup, conflicting)
    # A new execution must still be unexpired and passes the precheck again.
    fresh = release(keys, host, 2)
    with pytest.raises(ValueError, match='approval_expired'):
        execute_once(fresh, store, backend, now=fresh.expires_at)
    receipt = apply(setup, fresh)
    assert receipt['after_image'] == host.image
    assert host.prechecks[-1] == fresh.candidate.fields['execution_id']
    assert dict(store.db.execute('SELECT execution, state FROM receipts').fetchall()) == {
        rejected.candidate.fields['execution_id']:'REJECTED_BEFORE_SWITCH',
        fresh.candidate.fields['execution_id']:'COMPLETED'}


def test_rejection_after_pending_marker_keeps_claim_and_lock(keys, setup):
    # The same image error from snapshot() comes after pending + version
    # directory: it is not a precheck rejection and must stay CLAIMED.
    host, backend, store = setup
    host.snapshot_ok = False
    authorized = release(keys, host, 1)
    with pytest.raises(ImageRejected): apply(setup, authorized)
    assert store.db.execute('SELECT state FROM receipts').fetchall() == [('CLAIMED',)]
    assert store.db.execute('SELECT count(*) FROM workload_locks').fetchone()[0] == 1
    assert json.loads((backend.root/'state.json').read_bytes())['pending']
    with pytest.raises(ReconciliationRequired, match='previous_outcome_unknown'):
        apply(setup, authorized)


@pytest.mark.parametrize('error', [TimeoutError('lost'), RuntimeError('pull failed'),
                                   ValueError('host_configuration_changed')])
def test_other_precheck_failures_keep_claim_and_lock(keys, setup, error):
    host, backend, store = setup
    def fail(candidate):
        host.prechecks.append(candidate.fields['execution_id'])
        raise error
    host.precheck = fail
    with pytest.raises(type(error)): apply(setup, release(keys, host, 1))
    assert store.db.execute('SELECT state FROM receipts').fetchall() == [('CLAIMED',)]
    assert store.db.execute('SELECT count(*) FROM workload_locks').fetchone()[0] == 1
    # The held workload lock still refuses a new execution for this workload.
    with pytest.raises(sqlite3.IntegrityError, match='workload_locks'):
        apply(setup, release(keys, host, 2))


def test_reject_before_switch_requires_unjournaled_matching_claim(keys, setup):
    host, backend, store = setup
    authorized = release(keys, host, 1)
    receipt = {'state':'REJECTED_BEFORE_SWITCH', 'reason':'workload_image_contract_mismatch'}
    with pytest.raises(ReconciliationRequired, match='no_matching_unjournaled_claim'):
        store.reject_before_switch(authorized, receipt)  # no claim at all
    assert store.claim(authorized, now=150) is None
    with pytest.raises(ReconciliationRequired, match='not_a_definite_precheck_rejection'):
        store.reject_before_switch(authorized, dict(receipt, reason='timeout'))
    store.checkpoint(authorized, {'phase':'version_pending'})
    with pytest.raises(ReconciliationRequired, match='no_matching_unjournaled_claim'):
        store.reject_before_switch(authorized, receipt)
    # Failed attempts roll back: claim and lock are untouched.
    assert store.db.execute('SELECT state FROM receipts').fetchall() == [('CLAIMED',)]
    assert store.db.execute('SELECT count(*) FROM workload_locks').fetchone()[0] == 1


def test_real_precheck_runs_prepare_contract_check_without_effects(monkeypatch, tmp_path):
    import restricted_host
    from release_contract import Candidate
    from types import MappingProxyType
    paths = {workload: tmp_path/str(path).lstrip('/') for workload, path in restricted_host.CONFIGURATION_PATHS.items()}
    for path in set(paths.values()):
        path.parent.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(restricted_host, 'CONFIGURATION_PATHS', paths)
    raw = ('MIRA_CREATOR_IMAGE=sha256:'+'a'*64+'\n').encode()
    paths['mira'].write_bytes(raw)
    unit = b'reviewed unit'
    units = {f'{name}.{kind}': hashlib.sha256(unit).hexdigest()
             for names in restricted_host.WORKLOADS.values() for name in names[1] for kind in ('timer', 'service')}
    repositories = {w: '123456789012.dkr.ecr.us-east-1.amazonaws.com/'+w for w in restricted_host.WORKLOADS}
    backend = RetainedImageBackend({'repositories': repositories, 'unit_sha256': units})
    entrypoint = {'value': None}
    calls = []
    def command(argv):
        calls.append(argv)
        if argv[1:3] == ['image', 'inspect']:
            return json.dumps([{'Id': 'sha256:'+'b'*64, 'Architecture': 'arm64', 'Os': 'linux',
                                'Config': {'User': '10001:10001', 'Entrypoint': entrypoint['value']}}])
        if argv[1] == 'show':
            return '' if '--property=DropInPaths' in argv else 'inactive'
        return ''
    monkeypatch.setattr(restricted_host, 'run', command)
    monkeypatch.setattr(restricted_host, 'root_file',
                        lambda path: Path(path).read_bytes() if Path(path) in paths.values() else unit)
    candidate = Candidate('e'*64, MappingProxyType({'workload': 'mira', 'operation': 'activate',
        'image_digest': 'sha256:'+'d'*64, 'source_commit': 'e'*40,
        'config_digest': hashlib.sha256(raw).hexdigest()}))
    with pytest.raises(ValueError, match='workload_image_contract_mismatch'):
        backend.precheck(candidate)
    entrypoint['value'] = ['python', '-m', 'mira.cloud_cli']
    assert backend.precheck(candidate) == 'sha256:'+'b'*64
    # Read-only: only pull/inspect/systemctl show, never stop/start/save.
    assert {argv[1] for argv in calls} <= {'pull', 'image', 'show'}
    assert not any(argv[1:3] == ['image', 'save'] for argv in calls)
    assert paths['mira'].read_bytes() == raw
