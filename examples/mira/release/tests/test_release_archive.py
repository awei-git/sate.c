"""Offline S3 archive acceptance: fake object store and fake aws CLI, no AWS calls."""
import base64
import hashlib
import json
from pathlib import Path
import subprocess
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_release_authority import keys
from test_release_versions import Host, release
from release_versions import S3Archive, VersionedBackend, sha
from release_receipts import ReceiptStore, ReconciliationRequired
from restricted_host import execute_once

POLICY = {'region':'us-east-1', 'archive_bucket':'example-release-archives', 'archive_bucket_owner':'123456789012'}


class Store:
    """Versioned in-memory bucket with the same contract as S3Archive."""
    def __init__(self, host):
        self.host, self.objects, self.deleted = host, {}, []
        self.bucket = POLICY['archive_bucket']
        self.fail_upload = self.fail_delete = self.corrupt = False

    def upload(self, path, workload, version, digest):
        if self.fail_upload: raise subprocess.TimeoutExpired('aws', 900)
        key = S3Archive.key(workload, version)
        assert key not in self.objects
        self.objects[key] = path.read_bytes()
        self.host.calls.append('upload')
        return {'bucket':POLICY['archive_bucket'], 'key':key, 'object_version':'ver-'+version[-4:], 'sha256':digest}

    def download(self, binding, destination):
        self.host.calls.append('download')
        raw = b'corruption' if self.corrupt else self.objects[binding['key']]
        if hashlib.sha256(raw).hexdigest() != binding['sha256']:
            raise ValueError('archive_download_corrupt')
        destination.write_bytes(raw)

    def delete(self, binding):
        if binding['bucket'] != self.bucket: raise ValueError('archive_bucket_changed')
        if self.fail_delete: raise subprocess.CalledProcessError(255, 'aws')
        self.deleted.append(binding['key'])
        del self.objects[binding['key']]


@pytest.fixture
def setup(tmp_path):
    host = Host()
    store = Store(host)
    backend = VersionedBackend(host, tmp_path/'versions', trigger='test-approval-key', archive=store)
    receipts = ReceiptStore(tmp_path/'receipts.sqlite')
    yield host, backend, receipts, store
    receipts.close()


def apply(setup, authorized):
    return execute_once(authorized, setup[2], setup[1], now=150)


def local_tars(backend):
    return {path.parent.name for path in backend.root.glob('v1-*/image.tar')}


def test_every_version_uploaded_and_only_current_and_rollback_stay_local(keys, setup):
    host, backend, _, store = setup
    versions = [apply(setup, release(keys, host, n))['version_id'] for n in range(1, 4)]
    assert local_tars(backend) == set(versions[1:])
    assert len(store.objects) == 3
    for version in versions:
        manifest = backend.read(version)
        assert manifest['archive']['key'] == f'versions/mira/{version}/image.tar'
        assert manifest['archive']['sha256'] == manifest['image_sha256']
    assert host.calls[:3] == ['save','upload','activate']


def test_rollback_to_s3_only_version_downloads_verifies_then_loads(keys, setup):
    host, backend, _, store = setup
    versions = [apply(setup, release(keys, host, n))['version_id'] for n in range(1, 4)]
    host.calls.clear()
    restored = apply(setup, release(keys, host, 4, operation='rollback', version=versions[0]))
    assert host.calls == ['download','load','rollback','healthcheck']
    assert restored['after_image'] == backend.read(versions[0])['image_id'] == host.image
    # New current (versions[0]) and new rollback (versions[2]) are local; versions[1] is S3-only.
    assert local_tars(backend) == {versions[0], versions[2]}


def test_corrupt_download_has_no_effect_and_leaves_no_pending(keys, setup):
    host, backend, _, store = setup
    versions = [apply(setup, release(keys, host, n))['version_id'] for n in range(1, 4)]
    store.corrupt = True
    calls = list(host.calls)
    with pytest.raises(ValueError, match='download_corrupt'):
        apply(setup, release(keys, host, 4, operation='rollback', version=versions[0]))
    assert host.calls == calls+['download']
    assert not (backend.root/versions[0]/'image.tar').exists()
    assert json.loads((backend.root/'state.json').read_bytes())['pending'] is None


def test_unknown_upload_keeps_pending_and_local_archive_and_blocks_retry(keys, setup):
    host, backend, _, store = setup
    store.fail_upload = True
    authorized = release(keys, host)
    with pytest.raises(RuntimeError, match='archive_upload_outcome_unknown'): apply(setup, authorized)
    assert host.calls == ['save']  # never switched
    state = json.loads((backend.root/'state.json').read_bytes())
    assert state['pending']['version'] == authorized.candidate.fields['version_id']
    assert (backend.root/state['pending']['version']/'image.tar').exists()
    with pytest.raises(ReconciliationRequired): apply(setup, authorized)
    with pytest.raises(RuntimeError, match='outcome_unknown'):
        backend.execute(release(keys, host, 2).candidate, lambda _: None)
    assert host.calls == ['save']


def test_gc_deletes_exact_s3_object_versions_and_retries_failed_delete(keys, setup):
    host, backend, _, store = setup
    versions = [apply(setup, release(keys, host, n))['version_id'] for n in range(1, 6)]
    store.fail_delete = True
    sixth = apply(setup, release(keys, host, 6))['version_id']
    # Delete failed after a successful switch: the operation still completes and
    # the evicted metadata stays so the exact object can be deleted later.
    assert backend.read(versions[0])
    assert 'archive_delete_failed_retained' in (backend.root/'audit.log').read_text()
    store.fail_delete = False
    seventh = apply(setup, release(keys, host, 7))['version_id']
    assert sorted(store.deleted) == sorted(S3Archive.key('mira', v) for v in versions[:2])
    retained = {path.name for path in backend.root.glob('v1-*')}
    assert retained == {*versions[2:], sixth, seventh}
    assert set(store.objects) == {S3Archive.key('mira', v) for v in retained}
    with pytest.raises(ValueError, match='not_retained'):
        apply(setup, release(keys, host, 8, operation='rollback', version=versions[0]))


def test_gc_after_bucket_change_deletes_nothing_and_keeps_metadata(keys, setup, monkeypatch):
    host, backend, _, store = setup
    versions = [apply(setup, release(keys, host, n))['version_id'] for n in range(1, 6)]
    store.fail_delete = True
    apply(setup, release(keys, host, 6))  # versions[0] evicted but retained
    before = ({path.name for path in backend.root.glob('v1-*')}, local_tars(backend))
    assert versions[0] in before[0]
    # Policy now names another bucket: real S3Archive and real prune, fake CLI.
    backend.archive = S3Archive(dict(POLICY, archive_bucket='example-release-archives-new'))
    cli = FakeCli(monkeypatch, '')
    backend.prune('mira', json.loads((backend.root/'state.json').read_bytes()))
    assert cli.calls == []
    assert ({path.name for path in backend.root.glob('v1-*')}, local_tars(backend)) == before
    assert backend.read(versions[0])['archive']['bucket'] == POLICY['archive_bucket']
    assert 'archive_bucket_changed_retained' in (backend.root/'audit.log').read_text()


def test_tampered_manifest_archive_binding_rejected(keys, setup):
    host, backend, _, _ = setup
    versions = [apply(setup, release(keys, host, n))['version_id'] for n in range(1, 4)]
    path = backend.root/versions[0]/'manifest.json'
    manifest = json.loads(path.read_bytes())
    manifest['archive'] = None  # S3-only version without a binding is not retained
    path.write_text(json.dumps(manifest))
    with pytest.raises(ValueError, match='not_retained'): backend.read(versions[0])
    manifest['archive'] = {'bucket':POLICY['archive_bucket'], 'key':S3Archive.key('mira', versions[1]),
                           'object_version':'x', 'sha256':manifest['image_sha256']}
    path.write_text(json.dumps(manifest))  # points at another version's object
    with pytest.raises(ValueError, match='corrupt'): backend.read(versions[0])


def test_local_only_versions_unchanged_without_archive(keys, tmp_path):
    host = Host()
    backend = VersionedBackend(host, tmp_path/'versions', trigger='test-approval-key')
    receipts = ReceiptStore(tmp_path/'receipts.sqlite')
    try:
        versions = [execute_once(release(keys, host, n), receipts, backend, now=150)['version_id'] for n in range(1, 4)]
    finally: receipts.close()
    assert local_tars(backend) == set(versions)
    assert all(backend.read(v)['archive'] is None for v in versions)


class FakeCli:
    def __init__(self, monkeypatch, response):
        self.calls, self.response = [], response
        monkeypatch.setattr(subprocess, 'run', self)

    def __call__(self, argv, **kwargs):
        self.calls.append((argv, kwargs))
        if argv[2] == 'get-object': Path(argv[-1]).write_bytes(self.response)
        return subprocess.CompletedProcess(argv, 0, stdout=self.response if argv[2] == 'put-object' else '')


def test_cli_put_is_create_once_with_s3_verified_checksum(monkeypatch, tmp_path):
    archive = tmp_path/'image.tar'
    archive.write_bytes(b'image')
    digest = sha(archive)
    checksum = base64.b64encode(bytes.fromhex(digest)).decode()
    cli = FakeCli(monkeypatch, json.dumps({'ChecksumSHA256':checksum, 'VersionId':'abc'}))
    binding = S3Archive(POLICY).upload(archive, 'mira', 'v1-x', digest)
    assert binding == {'bucket':POLICY['archive_bucket'], 'key':'versions/mira/v1-x/image.tar',
                       'object_version':'abc', 'sha256':digest}
    argv, kwargs = cli.calls[0]
    assert argv == ['/usr/local/bin/aws','s3api','put-object','--key','versions/mira/v1-x/image.tar',
        '--body',str(archive),'--if-none-match','*','--checksum-algorithm','SHA256','--checksum-sha256',checksum,
        '--region','us-east-1','--bucket',POLICY['archive_bucket'],'--expected-bucket-owner','123456789012']
    assert kwargs['env']['AWS_SHARED_CREDENTIALS_FILE'] == '/dev/null' and kwargs['check'] is True


@pytest.mark.parametrize('response', [{'ChecksumSHA256':'wrong','VersionId':'abc'},
                                      {'ChecksumSHA256':None,'VersionId':'null'}])
def test_cli_put_without_bound_version_or_checksum_fails(monkeypatch, tmp_path, response):
    archive = tmp_path/'image.tar'
    archive.write_bytes(b'image')
    digest = sha(archive)
    if response['ChecksumSHA256'] is None:
        response['ChecksumSHA256'] = base64.b64encode(bytes.fromhex(digest)).decode()
    FakeCli(monkeypatch, json.dumps(response))
    with pytest.raises(RuntimeError, match='archive_upload_unbound'):
        S3Archive(POLICY).upload(archive, 'mira', 'v1-x', digest)


def test_cli_get_pins_object_version_and_rejects_corruption(monkeypatch, tmp_path):
    destination = tmp_path/'image.tar'
    binding = {'bucket':POLICY['archive_bucket'], 'key':'versions/mira/v1-x/image.tar',
               'object_version':'abc', 'sha256':hashlib.sha256(b'image').hexdigest()}
    cli = FakeCli(monkeypatch, b'image')
    S3Archive(POLICY).download(binding, destination)
    assert destination.read_bytes() == b'image' and destination.stat().st_mode & 0o777 == 0o600
    argv = cli.calls[0][0]
    assert argv[2:9] == ['get-object','--key',binding['key'],'--version-id','abc','--checksum-mode','ENABLED']
    assert argv[-1] == str(tmp_path/'image.download')
    destination.unlink()
    cli.response = b'tampered'
    with pytest.raises(ValueError, match='download_corrupt'): S3Archive(POLICY).download(binding, destination)
    assert not destination.exists() and not (tmp_path/'image.download').exists()
    with pytest.raises(ValueError, match='bucket_changed'):
        S3Archive(POLICY).download(dict(binding, bucket='other-bucket'), destination)


def test_cli_delete_targets_exact_object_version(monkeypatch):
    cli = FakeCli(monkeypatch, '')
    binding = {'bucket':POLICY['archive_bucket'], 'key':'versions/mira/v1-x/image.tar', 'object_version':'abc'}
    S3Archive(POLICY).delete(binding)
    assert cli.calls[0][0][2:7] == ['delete-object','--key','versions/mira/v1-x/image.tar','--version-id','abc']
    with pytest.raises(ValueError, match='bucket_changed'):
        S3Archive(POLICY).delete(dict(binding, bucket='other-bucket'))
    assert len(cli.calls) == 1


def test_oversized_archive_fails_before_any_call(monkeypatch, tmp_path):
    import release_versions
    archive = tmp_path/'image.tar'
    archive.write_bytes(b'12345')
    monkeypatch.setattr(release_versions, 'SINGLE_PUT_LIMIT', 4)
    cli = FakeCli(monkeypatch, '')
    with pytest.raises(ValueError, match='single_put_limit'): S3Archive(POLICY).upload(archive, 'mira', 'v1-x', sha(archive))
    assert cli.calls == []


@pytest.mark.parametrize('change', [{'archive_bucket':'../x'}, {'archive_bucket_owner':'me'}, {'region':'us east'}])
def test_archive_policy_validated(change):
    with pytest.raises(ValueError, match='invalid_archive_policy'): S3Archive(dict(POLICY, **change))
