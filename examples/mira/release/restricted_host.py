"""Infrastructure-owned image switch. Never execute candidate source as root.

No free-form command, path, environment, service, repository or target parameter
is accepted from a release. Invocation and trust-root installation remain frozen
until independent infrastructure review and live negative authorization tests.
"""
from contextlib import contextmanager
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import tempfile

from release_receipts import RejectedBeforeSwitch

# workload -> (image key in its configuration file, systemd units it owns).
WORKLOADS = {
    'mira': ('MIRA_CREATOR_IMAGE', ('mira-creator',)),
    'collector': ('COLLECTOR_IMAGE', ('collector-fetch', 'collector-report')),
    'analyzer': ('ANALYZER_IMAGE', ('analyzer-run',)),
    'example-workload': ('EXAMPLE_WORKLOAD_IMAGE', ('example-workload-daily',)),
}
SHARED_CONFIG = Path('/etc/mira-content/images.conf')
CONFIGURATION_PATHS = {
    'mira': SHARED_CONFIG,
    'collector': SHARED_CONFIG,
    'analyzer': SHARED_CONFIG,
    'example-workload': Path('/etc/example-workload/image.conf'),
}
# Per-workload image content contract. The generic boundary check below verifies
# only Id format, architecture, user and volumes; without an entrypoint contract
# a wrong Dockerfile stage (once, the builder shipped another workload's stage for
# the mira workload) passes every check and breaks the first tick.
# Workloads absent from this map keep the generic boundary only; extend the map
# once a workload's image contract is pinned down.
WORKLOAD_IMAGE_CONTRACT = {
    'mira': {'Entrypoint': ['python', '-m', 'mira.cloud_cli']},
}
IMAGE = re.compile(r'sha256:[0-9a-f]{64}')
REPOSITORY = re.compile(r'[0-9]{12}\.dkr\.ecr\.[a-z0-9-]+\.amazonaws\.com/[a-z0-9][a-z0-9/_-]{0,127}')


class ImageRejected(ValueError):
    """A completed inspect returned an image outside the reviewed boundary."""


def root_file(path):
    path = Path(path)
    for item in (path, *path.parents):
        stat = item.lstat()
        if item.is_symlink() or stat.st_uid != 0 or stat.st_mode & 0o022:
            raise ValueError('unsafe_infrastructure_path')
    if not path.is_file():
        raise ValueError('infrastructure_file_required')
    return path.read_bytes()


def run(argv):
    return subprocess.run(argv, check=True, capture_output=True, text=True, timeout=180,
                          env={'PATH':'/usr/bin:/bin', 'HOME':'/root', 'LANG':'C.UTF-8'}).stdout.strip()


@contextmanager
def config_lock(config):
    """Serialize writers of one selected file using a stable separate inode.

    The workloads on the shared file share a lock; a workload with its own
    configuration file has its own lock.

    Contention fails immediately. The caller's durable claim remains retained
    for reconciliation, just like any other failure after claiming execution.
    """
    root_file(config)  # Validate the infrastructure-owned parent before creation.
    path = config.with_name('.images.lock')
    descriptor = os.open(path, os.O_RDONLY | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
    try:
        root_file(path)
        opened, current = os.fstat(descriptor), path.stat()
        if (not stat.S_ISREG(opened.st_mode) or opened.st_mode & 0o077 or opened.st_nlink != 1
                or (opened.st_dev, opened.st_ino) != (current.st_dev, current.st_ino)):
            raise ValueError('unsafe_configuration_lock')
        try:
            fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise RuntimeError('host_configuration_busy_reconcile_before_retry') from error
        yield
    finally:
        # Never unlink this file: replacement would let another process lock a
        # different inode while the current configuration mutation is in flight.
        os.close(descriptor)


class ImageBackend:
    """Only reviewed, root-owned policy can configure an image repository or units."""
    def __init__(self, policy):
        self.policy = policy

    def configuration_path(self, candidate):
        # Infrastructure source owns every path; neither policy nor candidate
        # fields can redirect a workload or fall back to another configuration.
        return CONFIGURATION_PATHS[candidate.fields['workload']]

    def check(self, candidate):
        key, services = WORKLOADS[candidate.fields['workload']]
        repository = self.policy['repositories'][candidate.fields['workload']]
        if not REPOSITORY.fullmatch(repository):
            raise ValueError('invalid_infrastructure_repository')
        raw = root_file(self.configuration_path(candidate))
        if hashlib.sha256(raw).hexdigest() != candidate.fields['config_digest']:
            raise ValueError('host_configuration_changed')
        matches = re.findall(r'^' + key + r'=(sha256:[0-9a-f]{64})$', raw.decode(), re.M)
        if len(matches) != 1:
            raise ValueError('image_binding_missing_or_ambiguous')
        for name in services:
            for suffix in ('.service', '.timer'):
                unit = name + suffix
                path = '/etc/systemd/system/' + unit
                if hashlib.sha256(root_file(path)).hexdigest() != self.policy['unit_sha256'].get(unit):
                    raise ValueError('unreviewed_service_template')
                if run(['/usr/bin/systemctl','show',unit,'--property=DropInPaths','--value']):
                    raise ValueError('unreviewed_service_override')
            state = run(['/usr/bin/systemctl','show',name+'.service','--property=ActiveState','--value'])
            if state not in {'inactive', 'failed'}:
                raise ValueError('workload_busy_no_forced_stop')
        return raw, matches[0], repository, services

    def pull(self, reference):
        run(['/usr/bin/docker','pull',reference])

    def inspect_reference(self, reference):
        return reference

    def execute(self, candidate, journal):
        config = self.configuration_path(candidate)
        raw, before, repository, services = self.check(candidate)
        reference = repository + '@' + candidate.fields['image_digest']
        # Registry auth is provisioned by infrastructure, never supplied by candidate.
        journal({'phase':'before_pull','before_image':before,'manifest_digest':candidate.fields['image_digest']})
        self.pull(reference)
        inspected = json.loads(run(['/usr/bin/docker','image','inspect',self.inspect_reference(reference)]))
        if len(inspected) != 1:
            raise ImageRejected('ambiguous_image')
        image = inspected[0]
        if (not IMAGE.fullmatch(image.get('Id','')) or image.get('Architecture') != 'arm64'
                or image.get('Os') != 'linux' or image.get('Config',{}).get('User') != '10001:10001'
                or image.get('Config',{}).get('Volumes')):
            raise ImageRejected('invalid_runtime_image_boundary')
        contract = WORKLOAD_IMAGE_CONTRACT.get(candidate.fields['workload'])
        if contract:
            image_config = image.get('Config', {})
            if any(image_config.get(key) != expected for key, expected in contract.items()):
                raise ImageRejected('workload_image_contract_mismatch')
        receipt = {'operation':candidate.fields['operation'], 'source_commit':candidate.fields['source_commit'],
                   'manifest_digest':candidate.fields['image_digest'], 'before_image':before, 'after_image':before}
        if candidate.fields['operation'] == 'prepare':
            receipt['prepared_image'] = image['Id']
            return receipt
        with config_lock(config):
            return self._switch(candidate, journal, raw, image, services, receipt, config)

    def _switch(self, candidate, journal, raw, image, services, receipt, config):
        # Another writer may have replaced this workload's file during pull.
        # Reject that stale approval before stopping any of this workload's timers.
        self.check(candidate)
        active = []
        try:
            for name in services:
                timer = name+'.timer'
                state = run(['/usr/bin/systemctl','show',timer,'--property=ActiveState','--value'])
                if state not in {'active','inactive'}:
                    raise ValueError('timer_state_unknown')
                if state == 'active':
                    active.append(timer)
            journal({**receipt, 'phase':'before_switch','target_image':image['Id'], 'restore_timers':list(active)})
            for timer in active:
                run(['/usr/bin/systemctl','stop',timer])
            # Recheck after quiescing timers; never interrupt a report/publish job.
            checked, _, _, _ = self.check(candidate)
            if checked != raw:
                raise ValueError('configuration_race')
            key = WORKLOADS[candidate.fields['workload']][0]
            replacement = re.sub(r'^'+key+r'=sha256:[0-9a-f]{64}$', key+'='+image['Id'], raw.decode(), flags=re.M).encode()
            descriptor, path = tempfile.mkstemp(prefix='.images-', dir=config.parent)
            try:
                with os.fdopen(descriptor, 'wb') as output:
                    output.write(replacement)
                    output.flush()
                    os.fsync(output.fileno())
                os.chmod(path,0o600)
                os.replace(path,config)
                directory = os.open(config.parent, os.O_RDONLY)
                try: os.fsync(directory)
                finally: os.close(directory)
            finally:
                if os.path.exists(path): os.unlink(path)
            if root_file(config) != replacement:
                raise ValueError('switch_readback_failed')
            receipt['after_image'] = image['Id']
            receipt['restored_timers'] = list(active)
            journal({**receipt,'phase':'switched_before_timer_restore'})
            return receipt
        finally:
            # No service is started and no timer is enabled here. Restore only
            # timers observed active. A restoration failure leaves claim unknown.
            failures = []
            for timer in active:
                try: run(['/usr/bin/systemctl','start',timer])
                except Exception: failures.append(timer)
            if failures:
                raise RuntimeError('timer_restore_failed_reconcile:'+','.join(failures))


def execute_once(release, store, backend, *, now):
    """Claim BEFORE any effect; a crash retains a non-reclaimable claim."""
    previous = store.claim(release, now=now)
    if previous is not None:
        return previous
    try:
        receipt = backend.execute(release.candidate, lambda record: store.checkpoint(release, record))
    except RejectedBeforeSwitch as rejection:
        # Only the versioned activate precheck raises this, before any pending
        # marker. If recording it fails, the claim and lock stay as they are.
        store.reject_before_switch(release, rejection.receipt)
        raise
    store.finish(release, receipt)
    return receipt
