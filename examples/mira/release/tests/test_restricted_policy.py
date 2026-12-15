"""policy.json generator for the restricted release; offline, never touches a host."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys

import pytest
REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO/'release'))
import restricted_host as host
import restricted_policy as rp

ECR = '123456789012.dkr.ecr.us-east-1.amazonaws.com/'


@pytest.fixture
def source(tmp_path):
    """A minimal export of this commit: manifest.json plus every workload unit.

    The manifest maps repository paths to sha256, the way a release build records the
    reviewed tree; it is computed here from the unit files in release/units."""
    root = tmp_path/'export'
    digests = {}
    for unit in rp.units_for(host.WORKLOADS):
        relative = rp.UNIT_DIRECTORY+'/'+unit
        target = root/relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(REPO/relative, target)
        digests[relative] = hashlib.sha256(target.read_bytes()).hexdigest()
    (root/'manifest.json').write_text(json.dumps({'sha256': digests}, indent=1, sort_keys=True))
    return root


def args(source, *extra, workloads=('mira',)):
    argv = ['--source-root', str(source),
            '--expect-manifest-sha256', hashlib.sha256((source/'manifest.json').read_bytes()).hexdigest(),
            '--instance-id', 'i-0123456789abcdef0', '--region', 'us-east-1',
            '--approved-bucket', 'example-approved-bucket', '--audience', 'mira-restricted-release',
            '--repository', 'example-org/mira', '--builder-workflow-commit', 'a'*40]
    for workload in workloads:
        argv += ['--workload', workload, '--image-repository', f'{workload}={ECR}{workload}']
    return argv + list(extra)


def run(argv, capsys):
    code = rp.main(argv)
    out, err = capsys.readouterr()
    return code, out, err


def test_mira_policy_pins_repository_unit_bytes(source, capsys):
    code, out, _ = run(args(source), capsys)
    assert code == 0
    policy = json.loads(out)
    assert set(policy) == {'instance_id', 'region', 'approved_bucket', 'audience', 'repository',
                           'builder_workflow_commit', 'repositories', 'unit_sha256'}
    assert policy['repositories'] == {'mira': ECR+'mira'}
    service = (REPO/rp.UNIT_DIRECTORY/'mira-creator.service').read_bytes()
    assert policy['unit_sha256'] == {
        'mira-creator.service': hashlib.sha256(service).hexdigest(),
        'mira-creator.timer': hashlib.sha256((REPO/rp.UNIT_DIRECTORY/'mira-creator.timer').read_bytes()).hexdigest()}
    # The pinned unit carries both budget mounts, read-only.
    assert b'src=/var/lib/mira-budget,dst=/var/lib/mira-budget,readonly' in service
    assert b'src=/etc/mira-budget/approvals,dst=/etc/mira-budget/approvals,readonly' in service
    assert out.encode() == rp.encode(policy)


def test_generated_policy_satisfies_image_backend_check(source, capsys, tmp_path, monkeypatch):
    _, out, _ = run(args(source, workloads=tuple(host.WORKLOADS)), capsys)
    policy = json.loads(out)
    assert set(policy['unit_sha256']) == set(rp.units_for(host.WORKLOADS))
    seen = []
    monkeypatch.setattr(host, 'root_file', lambda path: seen.append(str(path)) or (
        (REPO/rp.UNIT_DIRECTORY/Path(path).name).read_bytes() if str(path).startswith('/etc/systemd/')
        else b'MIRA_CREATOR_IMAGE=sha256:'+b'a'*64+b'\n'))
    monkeypatch.setattr(host, 'run', lambda argv: 'inactive' if 'ActiveState' in argv[-2] else '')
    candidate = type('C', (), {'fields': {'workload': 'mira', 'config_digest': hashlib.sha256(
        b'MIRA_CREATOR_IMAGE=sha256:'+b'a'*64+b'\n').hexdigest()}})()
    host.ImageBackend(policy).check(candidate)
    assert '/etc/systemd/system/mira-creator.service' in seen


def test_archive_bucket_requires_owner(source, capsys):
    code, _, err = run(args(source, '--archive-bucket', 'example-release-archives'), capsys)
    assert code == 2 and 'archive_bucket_and_owner_go_together' in err
    code, out, _ = run(args(source, '--archive-bucket', 'example-release-archives', '--archive-bucket-owner', '123456789012'), capsys)
    assert code == 0 and json.loads(out)['archive_bucket_owner'] == '123456789012'


@pytest.mark.parametrize('extra,error', [
    (['--workload', 'worker'], 'unknown_workload:worker'),
    (['--workload', 'collector'], 'image_repository_missing:collector'),
    (['--image-repository', 'example-workload='+ECR+'example-workload'], 'image_repository_not_for_selected_workload:example-workload'),
    (['--image-repository', 'mira='+ECR+'again'], 'image_repository_not_for_selected_workload:mira'),
])
def test_workload_and_repository_mapping_is_closed(source, capsys, extra, error):
    code, out, err = run(args(source, *extra), capsys)
    assert code == 2 and out == '' and error in err


def test_invalid_repository_and_ids_are_refused(source, capsys):
    argv = args(source, workloads=())
    code, _, err = run(argv + ['--workload', 'mira', '--image-repository', 'mira=docker.io/mira'], capsys)
    assert code == 2 and 'invalid_image_repository:mira' in err
    bad = args(source)
    bad[bad.index('--instance-id')+1] = 'i-XYZ'
    code, _, err = run(bad, capsys)
    assert code == 2 and 'invalid_instance_id' in err


def test_manifest_hash_is_required_to_match(source, capsys):
    argv = args(source)
    argv[argv.index('--expect-manifest-sha256')+1] = '0'*64
    code, out, err = run(argv, capsys)
    assert code == 2 and out == '' and 'manifest_sha256_mismatch' in err


def test_unit_bytes_must_match_manifest(source, capsys):
    path = source/rp.UNIT_DIRECTORY/'mira-creator.service'
    path.write_bytes(path.read_bytes() + b'# drift\n')
    code, _, err = run(args(source), capsys)
    assert code == 2 and 'unit_differs_from_manifest:mira-creator.service' in err


def test_unit_absent_from_commit_is_not_guessed(source, capsys):
    (source/rp.UNIT_DIRECTORY/'mira-creator.timer').unlink()
    code, _, err = run(args(source), capsys)
    assert code == 2 and 'unreadable_or_linked:'+rp.UNIT_DIRECTORY+'/mira-creator.timer' in err


def test_linked_unit_or_directory_is_refused(source, tmp_path, capsys):
    path = source/rp.UNIT_DIRECTORY/'mira-creator.service'
    copy = tmp_path/'elsewhere.service'
    copy.write_bytes(path.read_bytes())
    path.unlink()
    os.symlink(copy, path)
    code, _, err = run(args(source), capsys)
    assert code == 2 and 'unreadable_or_linked' in err
    path.unlink()
    shutil.copyfile(copy, path)
    moved = tmp_path/'release'
    shutil.move(str(source/'release'), moved)
    os.symlink(moved, source/'release')
    code, _, err = run(args(source), capsys)
    assert code == 2 and 'unreadable_or_linked' in err


def test_verify_installed_reports_each_mismatch(source, tmp_path, capsys):
    installed = tmp_path/'host'
    units = installed/'etc/systemd/system'
    units.mkdir(parents=True)
    shutil.copyfile(REPO/rp.UNIT_DIRECTORY/'mira-creator.timer', units/'mira-creator.timer')
    # an installed unit that drifted from the reviewed bytes (a local edit on the host)
    (units/'mira-creator.service').write_bytes((REPO/rp.UNIT_DIRECTORY/'mira-creator.service').read_bytes()+b'# local edit\n')
    code, out, _ = run(args(source, '--verify-installed', str(installed)), capsys)
    report = json.loads(out)
    assert code == 1 and report['problems'] == ['installed_unit_differs:mira-creator.service']
    shutil.copyfile(REPO/rp.UNIT_DIRECTORY/'mira-creator.service', units/'mira-creator.service')
    code, out, _ = run(args(source, '--verify-installed', str(installed)), capsys)
    report = json.loads(out)
    assert code == 0 and report['ok'] and report['problems'] == []
    _, policy_out, _ = run(args(source), capsys)
    assert report['policy_sha256'] == hashlib.sha256(policy_out.encode()).hexdigest()
