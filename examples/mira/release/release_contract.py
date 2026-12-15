"""Offline candidate parser. Validation is NOT approval or permission to deploy.

No AWS, filesystem or process operations. A future independently authenticated
control plane must bind the exact raw bytes' digest to its approval execution.
This module is deliberately not wired into a workflow or a host dispatcher.
"""
import hashlib
import json
import re
from dataclasses import dataclass
from types import MappingProxyType
from typing import Mapping

MAX_BYTES = 8192
FIELDS = frozenset({"schema", "execution_id", "operation", "workload",
                    "source_commit", "image_digest", "rollback_image_digest",
                    "test_attestation_digest", "config_digest"})


@dataclass(frozen=True)
class Candidate:
    digest: str
    fields: Mapping[str, object]


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate_field")
        result[key] = value
    return result


def parse_candidate(raw: bytes, *, execution_id: str, expected_digest: str) -> Candidate:
    """Check a bounded flat candidate against separately supplied binding values.

    Callers must obtain binding values from the independent approval service,
    never from the candidate. This parser does not authenticate that service,
    check expiry, enforce single-use receipts, or authorize any operation.
    Image repositories, host targets, paths and service settings are absent by
    design: infrastructure must select those from its own fixed mapping.
    """
    if type(raw) is not bytes or not 0 < len(raw) <= MAX_BYTES:
        raise ValueError("candidate_size_or_type")
    if type(expected_digest) is not str or not re.fullmatch(r"[0-9a-f]{64}", expected_digest):
        raise ValueError("invalid_expected_digest")
    if type(execution_id) is not str or not re.fullmatch(
            r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", execution_id):
        raise ValueError("invalid_execution_id")
    digest = hashlib.sha256(raw).hexdigest()
    if digest != expected_digest:
        raise ValueError("digest_mismatch")
    try:
        value = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_object)
    except (UnicodeError, ValueError, RecursionError) as exc:
        raise ValueError("invalid_candidate_json") from exc
    if type(value) is not dict or set(value) != (FIELDS | {"version_id"} if value.get("schema") == 2 else FIELDS):
        raise ValueError("unexpected_fields")
    if type(value["schema"]) is not int or value["schema"] not in {1, 2}:
        raise ValueError("unsupported_schema")
    if value["execution_id"] != execution_id:
        raise ValueError("execution_mismatch")
    if type(value["operation"]) is not str or value["operation"] not in {"prepare", "activate", "rollback"}:
        raise ValueError("invalid_operation")
    if type(value["workload"]) is not str or value["workload"] not in {"mira", "collector", "analyzer", "example-workload"}:
        raise ValueError("invalid_workload")
    for name, pattern in {
        "source_commit": r"[0-9a-f]{40}",
        "image_digest": r"sha256:[0-9a-f]{64}",
        "rollback_image_digest": r"sha256:[0-9a-f]{64}",
        "test_attestation_digest": r"[0-9a-f]{64}",
        "config_digest": r"[0-9a-f]{64}",
    }.items():
        if type(value[name]) is not str or not re.fullmatch(pattern, value[name]):
            raise ValueError("invalid_" + name)
    if value["schema"] == 2:
        version = value["version_id"]
        if type(version) is not str or not re.fullmatch(r"v1-[0-9a-f]{40}-[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", version):
            raise ValueError("invalid_version_id")
        if value["operation"] != "rollback" and version != "v1-" + value["source_commit"] + "-" + execution_id:
            raise ValueError("version_identity_mismatch")
        if version[3:43] != value["source_commit"]:
            raise ValueError("version_source_mismatch")
    return Candidate(digest=digest, fields=MappingProxyType(value))
