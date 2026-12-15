"""Detached-signature release authorization. No host operation or AWS call.

Trust roots and allowed repositories are installed by infrastructure review,
never loaded from candidate fields. A signed build attestation and an independent
human approval are both required. The signatures are compatible with KMS RSA
PSS SHA256 and can be checked offline without trusting a network verdict.
"""
import base64
import hashlib
import json
from dataclasses import dataclass

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa

from release_contract import Candidate, _unique_object, parse_candidate

MAX_ENVELOPE = 32768
MAX_APPROVAL_AGE = 3600


def _object(raw):
    if type(raw) is not bytes or not 0 < len(raw) <= MAX_ENVELOPE:
        raise ValueError('invalid_envelope_size')
    try:
        value = json.loads(raw.decode('utf-8'), object_pairs_hook=_unique_object)
    except (UnicodeError, ValueError, RecursionError) as exc:
        raise ValueError('invalid_envelope_json') from exc
    if type(value) is not dict:
        raise ValueError('invalid_envelope_object')
    return value


def _decode(value):
    if type(value) is not str:
        raise ValueError('invalid_base64_type')
    try:
        return base64.b64decode(value, validate=True)
    except ValueError as exc:
        raise ValueError('invalid_base64') from exc


def _signed(envelope, trusted_pem):
    value = _object(envelope)
    if set(value) != {'payload', 'signature'}:
        raise ValueError('unexpected_envelope_fields')
    payload, signature = _decode(value['payload']), _decode(value['signature'])
    key = serialization.load_pem_public_key(trusted_pem)
    if not isinstance(key, rsa.RSAPublicKey) or key.key_size < 3072:
        raise ValueError('invalid_trust_root')
    # KMS RSASSA_PSS_SHA_256 uses a digest-sized salt, not MAX_LENGTH.
    key.verify(signature, payload, padding.PSS(mgf=padding.MGF1(hashes.SHA256()), salt_length=32), hashes.SHA256())
    return _object(payload)


@dataclass(frozen=True)
class TrustPolicy:
    approval_key: bytes
    builder_key: bytes
    audience: str
    repository: str
    builder_workflow_commit: str


@dataclass(frozen=True)
class AuthorizedRelease:
    candidate: Candidate
    expires_at: int
    approval_digest: str


def authorize_release(raw_candidate, approval_envelope, attestation_envelope, *,
                      execution_id, expected_digest, policy, now):
    """Authenticate exact release bytes. This result does not grant repeat use."""
    if type(now) is not int or now < 0:
        raise ValueError('invalid_clock')
    approval_public = serialization.load_pem_public_key(policy.approval_key).public_bytes(
        serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    builder_public = serialization.load_pem_public_key(policy.builder_key).public_bytes(
        serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    if approval_public == builder_public:
        raise ValueError('independent_trust_roots_required')
    candidate = parse_candidate(raw_candidate, execution_id=execution_id, expected_digest=expected_digest)
    approval = _signed(approval_envelope, policy.approval_key)
    expected_fields = {'schema', 'execution_id', 'candidate_digest', 'audience', 'issued_at', 'expires_at'}
    if set(approval) != expected_fields or type(approval['schema']) is not int or approval['schema'] != 1:
        raise ValueError('invalid_approval_schema')
    if (approval['execution_id'] != execution_id or approval['candidate_digest'] != expected_digest
            or approval['audience'] != policy.audience):
        raise ValueError('approval_binding_mismatch')
    issued, expiry = approval['issued_at'], approval['expires_at']
    if (type(issued) is not int or type(expiry) is not int
            or not issued <= now < expiry or not 0 < expiry - issued <= MAX_APPROVAL_AGE):
        raise ValueError('approval_expired_or_invalid')
    if hashlib.sha256(attestation_envelope).hexdigest() != candidate.fields['test_attestation_digest']:
        raise ValueError('attestation_digest_mismatch')
    attestation = _signed(attestation_envelope, policy.builder_key)
    fields = {'schema', 'source_commit', 'image_digest', 'tests_passed', 'repository', 'builder_workflow_commit'}
    if set(attestation) != fields or type(attestation['schema']) is not int or attestation['schema'] != 1:
        raise ValueError('invalid_attestation_schema')
    if (attestation['source_commit'] != candidate.fields['source_commit']
            or attestation['image_digest'] != candidate.fields['image_digest']
            or attestation['tests_passed'] is not True
            or attestation['repository'] != policy.repository
            or attestation['builder_workflow_commit'] != policy.builder_workflow_commit):
        raise ValueError('unreviewed_or_untested_release')
    return AuthorizedRelease(candidate, expiry, hashlib.sha256(approval_envelope).hexdigest())
