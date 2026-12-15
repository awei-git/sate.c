"""Fixed infrastructure entrypoint; install only after independent review.

Inputs are execution UUID and manifest SHA256. AWS IAM grants only read access
to the fixed approved bundle prefix; signatures, not bucket contents, authorize.
"""
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import time
import subprocess
import tempfile

from release_authority import TrustPolicy, authorize_release
from release_contract import _unique_object
from release_receipts import ReceiptStore, RejectedBeforeSwitch
from restricted_host import execute_once, root_file
from release_versions import RetainedImageBackend, S3Archive, VersionedBackend

POLICY = Path('/etc/mira-deployment/policy.json')
STATE = Path('/var/lib/mira-deployment')


def bindings(execution, digest):
    if type(execution) is not str or not re.fullmatch(r'[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}', execution):
        raise ValueError('invalid_execution')
    if type(digest) is not str or not re.fullmatch(r'[0-9a-f]{64}', digest):
        raise ValueError('invalid_digest')


def secure_directory(path):
    for item in (path, *path.parents):
        stat = item.lstat()
        if item.is_symlink() or stat.st_uid != 0 or stat.st_mode & 0o022:
            raise ValueError('unsafe_state_directory')
    if not path.is_dir():
        raise ValueError('missing_state_directory')


def audit(execution, digest, phase):
    descriptor = os.open(STATE/'audit.log', os.O_APPEND|os.O_CREAT|os.O_WRONLY|os.O_NOFOLLOW, 0o600)
    with os.fdopen(descriptor,'a') as output:
        stat = os.fstat(output.fileno())
        if stat.st_uid != 0 or stat.st_mode & 0o077:
            raise ValueError('unsafe_audit_file')
        output.write(json.dumps(dict(timestamp=int(time.time()), agent='restricted-deployer',
            execution=execution, candidate_digest=digest, phase=phase,
            intention='Apply only independently approved immutable release',
            self_check='No candidate commands, mounts, paths or credentials accepted'))+'\n')
        output.flush()
        os.fsync(output.fileno())


def main():
    import sys
    if os.geteuid() != 0 or len(sys.argv) != 3:
        raise ValueError('root_fixed_arguments_required')
    execution, digest = sys.argv[1:]
    bindings(execution,digest)
    secure_directory(STATE)
    policy = json.loads(root_file(POLICY), object_pairs_hook=_unique_object)
    if root_file('/var/lib/cloud/data/instance-id').decode().strip() != policy['instance_id']:
        raise ValueError('wrong_target_host')
    database = STATE/'receipts.sqlite'
    if database.exists() or database.is_symlink():
        root_file(database)
    audit(execution,digest,'authorization_started')
    # Fixed CLI/region/bucket/key, bounded range, and only the instance profile.
    with tempfile.TemporaryDirectory(dir=STATE, prefix='bundle-') as directory:
        target = Path(directory)/'bundle.json'
        subprocess.run(['/usr/local/bin/aws','s3api','get-object','--region',policy['region'],
            '--bucket',policy['approved_bucket'],'--key',f'approved/{execution}/{digest}.json',
            '--range','bytes=0-65536',str(target)], check=True, capture_output=True, timeout=30,
            env={'PATH':'/usr/local/bin:/usr/bin:/bin','HOME':'/root','AWS_CONFIG_FILE':'/dev/null',
                 'AWS_SHARED_CREDENTIALS_FILE':'/dev/null','AWS_MAX_ATTEMPTS':'1'})
        raw = target.read_bytes()
    if len(raw)>65536:
        raise ValueError('bundle_too_large')
    bundle = json.loads(raw, object_pairs_hook=_unique_object)
    if type(bundle) is not dict or set(bundle) != {'candidate','approval','attestation'}:
        raise ValueError('invalid_bundle')
    decoded = [base64.b64decode(bundle[name],validate=True) for name in ('candidate','approval','attestation')]
    trust = TrustPolicy(root_file('/etc/mira-deployment/approval.pem'),root_file('/etc/mira-deployment/builder.pem'),
                        policy['audience'],policy['repository'],policy['builder_workflow_commit'])
    release = authorize_release(*decoded,execution_id=execution,expected_digest=digest,policy=trust,now=int(time.time()))
    store = ReceiptStore(database)
    os.chmod(database,0o600)
    try:
        audit(execution,digest,'authorized_before_claim')
        # Root-owned policy alone selects S3 archive storage; absent means local-only.
        archive = S3Archive(policy) if 'archive_bucket' in policy else None
        backend = VersionedBackend(RetainedImageBackend(policy), STATE/'versions',
            trigger='approval-key-sha256:'+hashlib.sha256(trust.approval_key).hexdigest(), archive=archive)
        receipt = execute_once(release,store,backend,now=int(time.time()))
        audit(execution,digest,'completed_with_receipt')
        print(json.dumps(receipt,sort_keys=True))
    except RejectedBeforeSwitch:
        audit(execution,digest,'rejected_before_switch_workload_lock_released')
        raise
    except Exception:
        audit(execution,digest,'failed_or_unknown_reconcile_before_retry')
        raise
    finally: store.close()


if __name__ == '__main__':
    main()
