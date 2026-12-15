import base64
import hashlib
import json
from pathlib import Path
import sys

import pytest
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from release_authority import TrustPolicy, authorize_release
from release_receipts import ReceiptStore, ReconciliationRequired

EXEC = '11111111-1111-4111-8111-111111111111'


def pack(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':')).encode()


def sign(key, value):
    raw = pack(value)
    signature = key.sign(raw, padding.PSS(mgf=padding.MGF1(hashes.SHA256()), salt_length=32), hashes.SHA256())
    return pack({'payload': base64.b64encode(raw).decode(), 'signature': base64.b64encode(signature).decode()})


@pytest.fixture(scope='module')
def keys():
    return [rsa.generate_private_key(public_exponent=65537, key_size=3072) for _ in range(2)]


def bundle(keys, *, candidate_changes=None, approval_changes=None, attestation_changes=None):
    public = [k.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo) for k in keys]
    policy = TrustPolicy(public[0], public[1], 'test-account/test-host', 'owner/content', 'f' * 40)
    attestation = dict(schema=1, source_commit='a' * 40, image_digest='sha256:' + 'b' * 64,
                       tests_passed=True, repository=policy.repository, builder_workflow_commit=policy.builder_workflow_commit)
    attestation.update(attestation_changes or {})
    attestation = sign(keys[1], attestation)
    candidate = dict(schema=1, execution_id=EXEC, operation='activate', workload='mira',
                     source_commit='a' * 40, image_digest='sha256:' + 'b' * 64,
                     rollback_image_digest='sha256:' + 'c' * 64,
                     test_attestation_digest=hashlib.sha256(attestation).hexdigest(), config_digest='e' * 64)
    candidate.update(candidate_changes or {})
    candidate = pack(candidate)
    digest = hashlib.sha256(candidate).hexdigest()
    approval = dict(schema=1, execution_id=EXEC, candidate_digest=digest, audience=policy.audience, issued_at=100, expires_at=200)
    approval.update(approval_changes or {})
    return candidate, sign(keys[0], approval), attestation, dict(execution_id=candidate_changes.get('execution_id', EXEC) if candidate_changes else EXEC, expected_digest=digest, policy=policy, now=150)


def authorize(data):
    raw, approval, attestation, binding = data
    return authorize_release(raw, approval, attestation, **binding)


def test_valid_detached_signatures(keys):
    assert authorize(bundle(keys)).candidate.fields['source_commit'] == 'a' * 40


@pytest.mark.parametrize('changes', [{'expires_at':150}, {'issued_at':151}, {'expires_at':99999}, {'issued_at':True},
                                    {'audience':'other-host'}, {'execution_id':'other'}, {'candidate_digest':'0'*64}, {'approved':True}])
def test_approval_rejects_expiry_scope_and_boolean_authority(keys, changes):
    with pytest.raises(ValueError): authorize(bundle(keys, approval_changes=changes))


@pytest.mark.parametrize('changes', [{'tests_passed':False}, {'tests_passed':1}, {'source_commit':'0'*40},
                                    {'image_digest':'sha256:'+'0'*64}, {'repository':'attacker/repo'}, {'builder_workflow_commit':'0'*40}])
def test_unreviewed_or_untested_build_rejected(keys, changes):
    with pytest.raises(ValueError): authorize(bundle(keys, attestation_changes=changes))


def test_changed_candidate_and_attestation_bytes_rejected(keys):
    raw, approval, attestation, binding = bundle(keys)
    for c, a in [(raw+b' ', attestation), (raw, attestation+b' ')]:
        with pytest.raises(ValueError): authorize_release(c, approval, a, **binding)


def test_forged_approval_and_same_signer_rejected(keys):
    from cryptography.exceptions import InvalidSignature
    raw, approval, attestation, binding = bundle(keys)
    fields = json.loads(base64.b64decode(json.loads(approval)['payload']))
    with pytest.raises(InvalidSignature): authorize_release(raw, sign(keys[1], fields), attestation, **binding)
    with pytest.raises(ValueError, match='independent'): authorize(bundle([keys[0], keys[0]]))


def test_duplicate_keys_cannot_change_approval(keys):
    raw, approval, attestation, binding = bundle(keys)
    envelope = json.loads(approval)
    duplicate = ('{"payload":"ignored","payload":' + json.dumps(envelope['payload']) + ',"signature":' + json.dumps(envelope['signature']) + '}').encode()
    with pytest.raises(ValueError): authorize_release(raw, duplicate, attestation, **binding)


def test_lost_response_retains_claim_after_process_restart(keys, tmp_path):
    release = authorize(bundle(keys))
    path = tmp_path / 'receipts.sqlite'
    store = ReceiptStore(path)
    assert store.claim(release, now=150) is None
    store.close()
    store = ReceiptStore(path)
    try:
        with pytest.raises(ReconciliationRequired): store.claim(release, now=999999)
        store.finish(release, {'actual_digest': release.candidate.fields['image_digest']})
        assert store.claim(release, now=999999)['actual_digest'] == release.candidate.fields['image_digest']
    finally: store.close()


def test_workload_cannot_have_two_unknown_deployments(keys, tmp_path):
    import sqlite3
    store = ReceiptStore(tmp_path / 'receipts.sqlite')
    first = authorize(bundle(keys))
    second_id = '22222222-2222-4222-8222-222222222222'
    second = authorize(bundle(keys, candidate_changes={'execution_id': second_id}, approval_changes={'execution_id':second_id}))
    try:
        store.claim(first, now=150)
        with pytest.raises(sqlite3.IntegrityError): store.claim(second, now=150)
        store.finish(first, {'done':True})
        assert store.claim(second, now=150) is None
    finally: store.close()


def test_expired_approval_cannot_create_claim(keys, tmp_path):
    store = ReceiptStore(tmp_path / 'receipts.sqlite')
    try:
        with pytest.raises(ValueError): store.claim(authorize(bundle(keys)), now=200)
        assert store.db.execute('SELECT COUNT(*) FROM receipts').fetchone()[0] == 0
    finally: store.close()


def test_executor_never_repeats_unknown_or_successful_effect(keys, tmp_path):
    from restricted_host import execute_once
    release = authorize(bundle(keys))
    store = ReceiptStore(tmp_path/'effects.sqlite')
    class Backend:
        calls = 0
        def execute(self, candidate, journal):
            self.calls += 1
            journal({'phase':'before_switch','before_image':'sha256:'+'c'*64})
            raise TimeoutError('response lost after potential switch')
    backend = Backend()
    try:
        with pytest.raises(TimeoutError): execute_once(release, store, backend, now=150)
        with pytest.raises(ReconciliationRequired): execute_once(release, store, backend, now=151)
        assert backend.calls == 1
    finally: store.close()


def test_fixed_entrypoint_rejects_shell_paths_and_urls():
    from restricted_entrypoint import bindings
    for execution,digest in [('$(id)','a'*64),('../x','a'*64),(EXEC,'https://example.org'),(EXEC,'a'*64+';id')]:
        with pytest.raises(ValueError): bindings(execution,digest)


def test_iam_lockdown_has_no_mutation_exception_and_document_has_no_commands_input():
    template = json.loads((Path(__file__).resolve().parents[1]/'restricted-boundary.json').read_text())
    resources = template['Resources']
    policy = resources['FrozenOperators']['Properties']
    assert set(policy['Roles']) == {'MiraContentOperator','MiraMigrationDeploy'}
    statement = policy['PolicyDocument']['Statement'][0]
    assert statement['Effect'] == 'Deny' and statement['Resource'] == '*'
    import fnmatch
    for action in ['ssm:SendCommand','ssm:StartSession','iam:PutRolePolicy','sts:AssumeRole','kms:Sign','lambda:InvokeFunction','cloudformation:ExecuteChangeSet','ec2:ModifyInstanceAttribute','ec2-instance-connect:SendSSHPublicKey']:
        assert not any(fnmatch.fnmatchcase(action, allowed) for allowed in statement['NotAction'])
    document = resources['FixedReleaseDocument']['Properties']['Content']
    assert set(document['parameters']) == {'ExecutionId','ManifestDigest'}
    assert all(value['interpolationType']=='ENV_VAR' for value in document['parameters'].values())
    command = '\n'.join(document['mainSteps'][0]['inputs']['runCommand'])
    assert '{{' not in command
    assert 'restricted_entrypoint.py' in command
