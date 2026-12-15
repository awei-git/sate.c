"""Retained image versions for the reviewed restricted entrypoint.

The infrastructure owns this directory and adapter, never candidate code. There
is no command/URL/path input. A pending operation requires external reconciliation;
no timeout, GC or retry can turn an unknown operation into a new execution.
Optionally every archive is also stored once in an infrastructure-owned S3
bucket; then only current/rollback archives stay on local disk.
"""
import base64
from contextlib import contextmanager
from datetime import datetime, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
from types import MappingProxyType

from release_contract import Candidate
from release_receipts import RejectedBeforeSwitch
from restricted_host import ImageBackend, ImageRejected, WORKLOADS, root_file, run

KEEP = 5  # per workload: current and its previous rollback always count toward five
AWS = '/usr/local/bin/aws'
SINGLE_PUT_LIMIT = 5 * 1024**3  # S3 PutObject maximum; larger archives fail closed


def sha(path):
    result = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            result.update(chunk)
    return result.hexdigest()


def write(path, value):
    raw = json.dumps(value, sort_keys=True, separators=(',', ':')).encode()
    temp = path.with_suffix('.tmp')
    with temp.open('xb') as stream:
        stream.write(raw); stream.flush(); os.fsync(stream.fileno())
    temp.chmod(0o600)
    os.replace(temp, path)
    fd = os.open(path.parent, os.O_RDONLY)
    try: os.fsync(fd)
    finally: os.close(fd)


def public_config(raw):
    """Accept only image IDs. Never archive a general env/config/secrets file."""
    keys = {row[0] for row in WORKLOADS.values()}
    found = {}
    for line in raw.decode('ascii').splitlines():
        pair = line.split('=', 1)
        if len(pair) != 2 or pair[0] not in keys or pair[0] in found or not re.fullmatch(r'sha256:[0-9a-f]{64}', pair[1]):
            raise ValueError('configuration_not_public_image_map')
        found[pair[0]] = pair[1]
    if not found: raise ValueError('empty_configuration')
    return found


class RetainedImageBackend(ImageBackend):
    archive = None

    def pull(self, reference):
        if self.archive is None:
            return super().pull(reference)
        run(['/usr/bin/docker', 'image', 'load', '--input', str(self.archive)])

    def inspect_reference(self, reference):
        return self.archived_image if self.archive is not None else reference

    def execute_retained(self, candidate, journal, archive, image_id):
        self.archive, self.archived_image = archive, image_id
        try: return self.execute(candidate, journal)
        finally: self.archive = None

    def prepare(self, candidate):
        # Prepare enforces the same image/user/architecture/contract boundary as
        # a switch: pull + inspect only, no configuration or unit is touched.
        fields = dict(candidate.fields, operation='prepare')
        return self.execute(Candidate(candidate.digest, MappingProxyType(fields)), lambda _: None)['prepared_image']

    def precheck(self, candidate):
        # Gate run before the pending marker: a boundary or workload contract
        # mismatch fails with no pending marker or version directory.
        return self.prepare(candidate)

    def snapshot(self, candidate, destination):
        prepared = self.prepare(candidate)
        subprocess.run(['/usr/bin/docker', 'image', 'save', '--output', str(destination), prepared],
                       check=True, capture_output=True, timeout=600,
                       env={'PATH':'/usr/bin:/bin','HOME':'/root','LANG':'C.UTF-8'})
        destination.chmod(0o600)
        with destination.open('rb') as stream: os.fsync(stream.fileno())
        return prepared

    def configuration(self, candidate):
        # The host backend supplies this infrastructure-owned mapping to the switch
        # itself. Never fall back to a shared file: a workload with a private
        # configuration file consumes only that file.
        selector = getattr(self, 'configuration_path', None)
        if selector is None:
            raise RuntimeError('configuration_path_upgrade_required')
        return root_file(selector(candidate))

    def healthcheck(self, candidate, receipt):
        # Read-only structural health. Never start a business job or paid API call.
        config = public_config(self.configuration(candidate))
        key = WORKLOADS[candidate.fields['workload']][0]
        image = json.loads(run(['/usr/bin/docker','image','inspect',receipt['after_image']]))
        return (config.get(key) == receipt['after_image'] and len(image) == 1
                and image[0].get('Id') == receipt['after_image'])


class S3Archive:
    """Fixed S3 copy of retained image.tar files; no candidate-controlled input.

    Region, bucket and owner come only from root-owned policy. The key is derived
    from the already validated workload and version. Each object is created once
    (If-None-Match), S3 verifies its SHA256 on receipt, and the manifest binds the
    exact object VersionId, so later writes to the key cannot change a rollback.
    """
    def __init__(self, policy):
        self.region, self.bucket = policy['region'], policy['archive_bucket']
        self.owner = policy['archive_bucket_owner']
        if (not re.fullmatch(r'[a-z0-9-]{1,30}', self.region)
                or not re.fullmatch(r'[a-z0-9][a-z0-9-]{1,61}[a-z0-9]', self.bucket)
                or not re.fullmatch(r'[0-9]{12}', self.owner)):
            raise ValueError('invalid_archive_policy')

    @staticmethod
    def key(workload, version):
        return f'versions/{workload}/{version}/image.tar'

    def call(self, *arguments, output=None):
        argv = [AWS, 's3api', *arguments, '--region', self.region, '--bucket', self.bucket,
                '--expected-bucket-owner', self.owner, *([str(output)] if output else [])]
        return subprocess.run(argv, check=True, capture_output=True, text=True, timeout=900,
            env={'PATH':'/usr/local/bin:/usr/bin:/bin','HOME':'/root','AWS_CONFIG_FILE':'/dev/null',
                 'AWS_SHARED_CREDENTIALS_FILE':'/dev/null','AWS_MAX_ATTEMPTS':'1'}).stdout

    def upload(self, path, workload, version, digest):
        if path.stat().st_size > SINGLE_PUT_LIMIT:
            raise ValueError('archive_exceeds_single_put_limit')
        checksum = base64.b64encode(bytes.fromhex(digest)).decode()
        key = self.key(workload, version)
        result = json.loads(self.call('put-object', '--key', key, '--body', str(path),
            '--if-none-match', '*', '--checksum-algorithm', 'SHA256', '--checksum-sha256', checksum))
        object_version = result.get('VersionId')
        if result.get('ChecksumSHA256') != checksum or not object_version or object_version == 'null':
            # Versioning disabled or checksum not confirmed: the object exists but
            # is not a bound immutable copy. Reconcile; never overwrite or retry.
            raise RuntimeError('archive_upload_unbound')
        return {'bucket':self.bucket, 'key':key, 'object_version':object_version, 'sha256':digest}

    def download(self, binding, destination):
        if binding['bucket'] != self.bucket:
            raise ValueError('archive_bucket_changed')
        temporary = destination.with_suffix('.download')
        try:
            self.call('get-object', '--key', binding['key'], '--version-id', binding['object_version'],
                      '--checksum-mode', 'ENABLED', output=temporary)
            temporary.chmod(0o600)
            if sha(temporary) != binding['sha256']:
                raise ValueError('archive_download_corrupt')
            os.replace(temporary, destination)
        finally:
            temporary.unlink(missing_ok=True)

    def delete(self, binding):
        # Deleting one exact VersionId is permanent and idempotent, so a binding
        # from another bucket would "succeed" against the wrong bucket.
        if binding['bucket'] != self.bucket:
            raise ValueError('archive_bucket_changed')
        self.call('delete-object', '--key', binding['key'], '--version-id', binding['object_version'])


class VersionedBackend:
    def __init__(self, backend, root, *, trigger, archive=None):
        self.backend, self.root, self.trigger, self.archive = backend, Path(root), trigger, archive

    @contextmanager
    def locked(self):
        # Parent is preprovisioned infrastructure state, checked by entrypoint.
        self.root.mkdir(mode=0o700, exist_ok=True)
        for path in (self.root, *self.root.rglob('*')):
            info = path.lstat()
            if path.is_symlink() or info.st_uid != os.geteuid() or info.st_mode & 0o022:
                raise ValueError('unsafe_version_storage')
        descriptor = os.open(self.root/'.lock', os.O_WRONLY|os.O_CREAT|os.O_NOFOLLOW, 0o600)
        try:
            info = os.fstat(descriptor)
            if info.st_nlink != 1 or info.st_mode & 0o077:
                raise ValueError('unsafe_version_lock')
            fcntl.flock(descriptor, fcntl.LOCK_EX|fcntl.LOCK_NB)
            yield
        finally: os.close(descriptor)

    def audit(self, candidate, phase):
        with (self.root/'audit.log').open('a') as output:
            output.write(json.dumps({'time':datetime.now(timezone.utc).isoformat(),
                'agent':'restricted-versions', 'execution':candidate.fields['execution_id'],
                'phase':phase, 'intention':'retain approved immutable image versions',
                'self_check':'no secrets; unknown effects retain all recovery artifacts'})+'\n')
            output.flush(); os.fsync(output.fileno())

    def execute(self, candidate, journal):
        fields = candidate.fields
        if fields['schema'] != 2:
            if fields['operation'] != 'prepare':
                raise ValueError('version_contract_required_for_switch')
            return self.backend.execute(candidate, journal)
        if fields['operation'] == 'prepare':
            return self.backend.execute(candidate, journal)
        with self.locked():
            return self._execute(candidate, journal)

    def _execute(self, candidate, journal):
        fields = candidate.fields
        state_path = self.root/'state.json'
        state = json.loads(state_path.read_bytes()) if state_path.exists() else {'current':{},'rollback':{},'pending':None}
        if state['pending']: raise RuntimeError('version_outcome_unknown_reconcile')
        workload, version = fields['workload'], fields['version_id']
        directory = self.root/version
        raw = self.backend.configuration(candidate)
        config = public_config(raw)
        if hashlib.sha256(raw).hexdigest() != fields['config_digest']:
            raise ValueError('host_configuration_changed')
        if fields['operation'] == 'rollback':
            manifest = self.read(version)
            if any(manifest[name] != fields[name] for name in ('workload','source_commit','image_digest')):
                raise ValueError('retained_version_binding_mismatch')
            if not (directory/'image.tar').exists():
                # Read-only and verified before the pending marker; a failed or
                # corrupt download leaves no effect and no local archive.
                if self.archive is None: raise ValueError('archive_store_not_configured')
                self.archive.download(manifest['archive'], directory/'image.tar')
        elif directory.exists():
            raise ValueError('immutable_version_already_exists')
        else:
            # Pull + inspect + image contract BEFORE the pending marker. snapshot()
            # repeats the same check, but by then pending and the version
            # directory exist, so a wrong image would need reconciliation.
            # Only here does a definite image rejection become a terminal
            # receipt that releases the workload lock; any other
            # precheck failure keeps the claim for reconciliation.
            try:
                self.backend.precheck(candidate)
            except ImageRejected as error:
                self.audit(candidate, 'precheck_rejected_before_switch')
                raise RejectedBeforeSwitch({'state':'REJECTED_BEFORE_SWITCH', 'reason':str(error),
                    'phase':'precheck', 'version_id':version}) from error
        self.audit(candidate, 'before_archive_and_switch')
        state['pending'] = {'version':version,'execution':fields['execution_id']}
        write(state_path, state)  # Persist before any save/switch effect.
        journal({'phase':'version_pending','version_id':version})
        if fields['operation'] == 'activate':
            directory.mkdir(mode=0o700)
            image = self.backend.snapshot(candidate, directory/'image.tar')
            digest, archived = sha(directory/'image.tar'), None
            if self.archive is not None:
                try: archived = self.archive.upload(directory/'image.tar', workload, version, digest)
                except Exception as error:
                    # The object may or may not exist. Pending and the local
                    # archive stay; reconcile S3 before any further operation.
                    self.audit(candidate, 'archive_upload_outcome_unknown')
                    raise RuntimeError('archive_upload_outcome_unknown_reconcile') from error
            config[WORKLOADS[workload][0]] = image
            write(directory/'config.json', config)
            manifest = {'version_id':version,'workload':workload,'source_commit':fields['source_commit'],
                'image_digest':fields['image_digest'],'image_id':image,
                'created_at':datetime.now(timezone.utc).isoformat(),
                'summary':'Activate '+fields['source_commit'],
                'trigger':self.trigger,'candidate_digest':candidate.digest,
                'image_sha256':digest,'config_sha256':sha(directory/'config.json'),'archive':archived}
            write(directory/'manifest.json', manifest)
        receipt = (self.backend.execute_retained(candidate, journal, directory/'image.tar', manifest['image_id'])
                   if fields['operation'] == 'rollback' else self.backend.execute(candidate, journal))
        if receipt['after_image'] != manifest['image_id'] or self.backend.healthcheck(candidate, receipt) is not True:
            self.audit(candidate, 'health_failed_outcome_unknown')
            raise RuntimeError('version_healthcheck_failed_reconcile')
        receipt = dict(receipt, version_id=version, healthcheck='structural_passed', application_accepted=False)
        # Original deployment receipt stays immutable; every rollback receipt is
        # retained separately by ReceiptStore and an append-only operation file.
        write(self.root/(fields['execution_id']+'.json'), receipt)
        if fields['operation'] == 'activate': write(directory/'receipt.json', receipt)
        previous = state['current'].get(workload)
        if previous != version:
            state['rollback'][workload] = previous
            state['current'][workload] = version
        state['pending'] = None
        write(state_path, state)
        self.audit(candidate, 'switch_and_structural_health_completed')
        self.audit(candidate, 'before_prune_unprotected_versions')
        self.prune(workload, state)
        return receipt

    def read(self, version):
        if not re.fullmatch(r'v1-[0-9a-f]{40}-[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}', version):
            raise ValueError('invalid_version_id')
        directory = self.root/version
        try:
            manifest = json.loads((directory/'manifest.json').read_bytes())
            receipt = json.loads((directory/'receipt.json').read_bytes())
            config = json.loads((directory/'config.json').read_bytes())
            archived = manifest.get('archive')
            local = (directory/'image.tar').exists()
            if (manifest['version_id'] != version or receipt['version_id'] != version
                    or receipt['healthcheck'] != 'structural_passed'
                    or config[WORKLOADS[manifest['workload']][0]] != manifest['image_id']
                    or (local and sha(directory/'image.tar') != manifest['image_sha256'])
                    or (archived is not None and (archived['sha256'] != manifest['image_sha256']
                        or archived['key'] != S3Archive.key(manifest['workload'], version)))
                    or sha(directory/'config.json') != manifest['config_sha256']):
                raise ValueError('retained_version_corrupt')
            if not local and archived is None:
                raise ValueError('version_not_retained_or_incomplete')
            return manifest
        except (OSError, KeyError, json.JSONDecodeError) as error:
            raise ValueError('version_not_retained_or_incomplete') from error

    def prune(self, workload, state):
        if state['pending']: raise RuntimeError('cannot_prune_unknown_outcome')
        versions = []
        for directory in self.root.glob('v1-*'):
            try:
                manifest = self.read(directory.name)
            except ValueError:
                # Debris from a failed attempt (no or invalid manifest): leave it
                # in place for operator reconciliation and never let it block a
                # successful release's prune (an incident: an empty debris dir
                # from a failed execution crashed prune AFTER a successful
                # switch, leaving the execution CLAIMED with the lock held).
                self.audit_version(directory.name, 'incomplete_version_skipped_retained')
                continue
            if manifest['workload'] == workload: versions.append(manifest)
        protected = {state['current'].get(workload), state['rollback'].get(workload)}
        ordered = sorted(versions, key=lambda row: (row['created_at'], row['version_id']), reverse=True)
        keep = set(protected)
        # Fill from newest nonprotected; protected old rollback must not reduce
        # retention below five when already present among the newest entries.
        for row in ordered:
            if len(keep-{None}) >= KEEP: break
            keep.add(row['version_id'])
        for row in ordered:
            directory = self.root/row['version_id']
            archived = row.get('archive')
            if archived is not None and (self.archive is None or archived['bucket'] != self.archive.bucket):
                # Bound to a bucket this policy no longer uses: touch neither the
                # object nor the local copy; keep everything for migration/reconcile.
                self.audit_version(row['version_id'], 'archive_bucket_changed_retained')
                continue
            if row['version_id'] not in keep:
                if archived is not None:
                    try: self.archive.delete(archived)
                    except Exception:
                        # The switch already succeeded. Keep the metadata so the
                        # next prune retries this exact object version.
                        self.audit_version(row['version_id'], 'archive_delete_failed_retained')
                        continue
                shutil.rmtree(directory)
            elif archived is not None and row['version_id'] not in protected:
                # S3 holds the bound copy; local disk keeps only current/rollback.
                (directory/'image.tar').unlink(missing_ok=True)

    def audit_version(self, version, phase):
        with (self.root/'audit.log').open('a') as output:
            output.write(json.dumps({'time':datetime.now(timezone.utc).isoformat(),
                'agent':'restricted-versions', 'version':version, 'phase':phase})+'\n')
            output.flush(); os.fsync(output.fileno())
