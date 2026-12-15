"""Build the root-owned /etc/mira-deployment/policy.json for the restricted release.

Runs on a trusted machine (or in an operator's interactive root session) against an export
of exactly the reviewed commit. It never touches the host. unit_sha256 comes only
from the unit files at that commit, cross-checked with the top-level manifest.json,
whose own sha256 is a required argument. A unit missing from the commit or the
manifest is refused: units absent on a host need a reviewed mapping, never a guess.

--verify-installed <root> reads <root>/etc/systemd/system back against the policy
(read-only) so the step 3 installation can be checked before any release runs.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from restricted_host import REPOSITORY, WORKLOADS  # noqa: E402

UNIT_DIRECTORY = 'release/units'
INSTANCE = re.compile(r'i-[0-9a-f]{8,17}')
REGION = re.compile(r'[a-z]{2}(-[a-z]+)+-[0-9]')
BUCKET = re.compile(r'[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]')
# Same rules release_versions.S3Archive applies to the archive keys.
ARCHIVE_BUCKET = re.compile(r'[a-z0-9][a-z0-9-]{1,61}[a-z0-9]')
ACCOUNT = re.compile(r'[0-9]{12}')
COMMIT = re.compile(r'[0-9a-f]{40}')
SHA256 = re.compile(r'[0-9a-f]{64}')


class PolicyRejected(ValueError):
    pass


def read_plain(root, relative):
    """Read a regular file below root without following a link at any level."""
    descriptor = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
    try:
        parts = Path(relative).parts
        for part in parts[:-1]:
            child = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=descriptor)
            os.close(descriptor)
            descriptor = child
        handle = os.open(parts[-1], os.O_RDONLY | os.O_NOFOLLOW, dir_fd=descriptor)
    except OSError:
        raise PolicyRejected('unreadable_or_linked:' + str(relative)) from None
    finally:
        os.close(descriptor)
    with os.fdopen(handle, 'rb') as source:
        if not stat.S_ISREG(os.fstat(source.fileno()).st_mode):
            raise PolicyRejected('not_a_regular_file:' + str(relative))
        return source.read()


def units_for(workloads):
    return [name + suffix for workload in workloads for name in WORKLOADS[workload][1]
            for suffix in ('.service', '.timer')]


def unit_hashes(source_root, workloads, expect_manifest_sha256):
    raw = read_plain(source_root, 'manifest.json')
    if hashlib.sha256(raw).hexdigest() != expect_manifest_sha256:
        raise PolicyRejected('manifest_sha256_mismatch')
    manifest = json.loads(raw)['sha256']
    hashes = {}
    for unit in units_for(workloads):
        path = UNIT_DIRECTORY + '/' + unit
        if path not in manifest:
            raise PolicyRejected('unit_not_in_manifest:' + unit)
        digest = hashlib.sha256(read_plain(source_root, path)).hexdigest()
        if digest != manifest[path]:
            raise PolicyRejected('unit_differs_from_manifest:' + unit)
        hashes[unit] = digest
    return hashes


def build(args):
    workloads = list(dict.fromkeys(args.workload))
    for workload in workloads:
        if workload not in WORKLOADS:
            # Umbrella names are rejected too: each workload has its own image.
            raise PolicyRejected('unknown_workload:' + workload)
    repositories = {}
    for item in args.image_repository:
        workload, _, repository = item.partition('=')
        if workload not in workloads or workload in repositories:
            raise PolicyRejected('image_repository_not_for_selected_workload:' + workload)
        if not REPOSITORY.fullmatch(repository):
            raise PolicyRejected('invalid_image_repository:' + workload)
        repositories[workload] = repository
    if set(repositories) != set(workloads):
        raise PolicyRejected('image_repository_missing:' + ','.join(sorted(set(workloads) - set(repositories))))
    checks = [(INSTANCE, args.instance_id, 'instance_id'), (REGION, args.region, 'region'),
              (BUCKET, args.approved_bucket, 'approved_bucket'), (COMMIT, args.builder_workflow_commit, 'builder_workflow_commit'),
              (SHA256, args.expect_manifest_sha256, 'expect_manifest_sha256')]
    if (args.archive_bucket is None) != (args.archive_bucket_owner is None):
        raise PolicyRejected('archive_bucket_and_owner_go_together')
    if args.archive_bucket is not None:
        checks += [(ARCHIVE_BUCKET, args.archive_bucket, 'archive_bucket'),
                   (ACCOUNT, args.archive_bucket_owner, 'archive_bucket_owner')]
    for pattern, value, name in checks:
        if not pattern.fullmatch(value):
            raise PolicyRejected('invalid_' + name)
    for value, name in ((args.audience, 'audience'), (args.repository, 'repository')):
        if not value or value != value.strip():
            raise PolicyRejected('invalid_' + name)
    policy = {
        'instance_id': args.instance_id,
        'region': args.region,
        'approved_bucket': args.approved_bucket,
        'audience': args.audience,
        'repository': args.repository,
        'builder_workflow_commit': args.builder_workflow_commit,
        'repositories': repositories,
        'unit_sha256': unit_hashes(args.source_root, workloads, args.expect_manifest_sha256),
    }
    if args.archive_bucket is not None:
        policy['archive_bucket'] = args.archive_bucket
        policy['archive_bucket_owner'] = args.archive_bucket_owner
    return policy


def verify_installed(policy, root):
    """Compare installed units with the policy; returns a list of problems."""
    problems = []
    for unit, expected in sorted(policy['unit_sha256'].items()):
        try:
            body = read_plain(root, 'etc/systemd/system/' + unit)
        except PolicyRejected as error:
            problems.append(str(error))
            continue
        if hashlib.sha256(body).hexdigest() != expected:
            problems.append('installed_unit_differs:' + unit)
    return problems


def encode(policy):
    return (json.dumps(policy, indent=2, sort_keys=True) + '\n').encode()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split('\n', 1)[0])
    parser.add_argument('--source-root', required=True, help='export of exactly the reviewed commit')
    parser.add_argument('--expect-manifest-sha256', required=True, help='sha256 of manifest.json at that commit')
    parser.add_argument('--workload', action='append', required=True, help='repeat per workload: ' + ', '.join(WORKLOADS))
    parser.add_argument('--image-repository', action='append', default=[], help='workload=<account>.dkr.ecr.<region>.amazonaws.com/<name>')
    parser.add_argument('--instance-id', required=True)
    parser.add_argument('--region', required=True)
    parser.add_argument('--approved-bucket', required=True)
    parser.add_argument('--audience', required=True)
    parser.add_argument('--repository', required=True, help='builder repository bound in the attestation')
    parser.add_argument('--builder-workflow-commit', required=True)
    parser.add_argument('--archive-bucket', help='optional; absent means local-only version archive')
    parser.add_argument('--archive-bucket-owner', help='12-digit account id, required with --archive-bucket')
    parser.add_argument('--verify-installed', metavar='ROOT', help='read-only check of ROOT/etc/systemd/system')
    args = parser.parse_args(argv)
    try:
        policy = build(args)
    except PolicyRejected as error:
        print(json.dumps({'ok': False, 'error': str(error)}), file=sys.stderr)
        return 2
    if args.verify_installed:
        problems = verify_installed(policy, args.verify_installed)
        print(json.dumps({'ok': not problems, 'problems': problems,
                          'policy_sha256': hashlib.sha256(encode(policy)).hexdigest()}, sort_keys=True))
        return 1 if problems else 0
    sys.stdout.buffer.write(encode(policy))
    return 0


if __name__ == '__main__':
    sys.exit(main())
