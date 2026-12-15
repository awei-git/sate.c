import hashlib
import json
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from release_contract import MAX_BYTES, parse_candidate

EXECUTION = "11111111-1111-4111-8111-111111111111"


def candidate(**changes):
    value = dict(schema=1, execution_id=EXECUTION, operation="activate", workload="mira",
                 source_commit="a" * 40, image_digest="sha256:" + "b" * 64,
                 rollback_image_digest="sha256:" + "c" * 64,
                 test_attestation_digest="d" * 64, config_digest="e" * 64)
    value.update(changes)
    return json.dumps(value).encode()


def parse(raw, **binding):
    return parse_candidate(raw, execution_id=binding.get("execution_id", EXECUTION),
                           expected_digest=binding.get("expected_digest", hashlib.sha256(raw).hexdigest()))


def test_valid_candidate_is_immutable_and_not_an_approval():
    parsed = parse(candidate())
    assert parsed.fields["operation"] == "activate"
    assert not hasattr(parsed, "approved")
    with pytest.raises(TypeError):
        parsed.fields["workload"] = "collector"


@pytest.mark.parametrize("extra", ["approved", "shell", "path", "url", "bucket", "target", "document_version", "environment", "mounts"])
def test_rejects_unrecognized_fields(extra):
    with pytest.raises(ValueError, match="unexpected_fields"):
        parse(candidate(**{extra: "anything"}))


@pytest.mark.parametrize("field,value", [
    ("schema", True), ("operation", "activate;id"), ("operation", []),
    ("workload", "../../etc"), ("workload", {}), ("source_commit", "main"),
    ("image_digest", "image:latest"), ("rollback_image_digest", None),
    ("test_attestation_digest", "A" * 64), ("config_digest", "$()"),
])
def test_invalid_candidate_values(field, value):
    with pytest.raises(ValueError):
        parse(candidate(**{field: value}))


def test_byte_change_after_binding_is_rejected():
    raw = candidate()
    with pytest.raises(ValueError, match="digest_mismatch"):
        parse(raw + b" ", expected_digest=hashlib.sha256(raw).hexdigest())


def test_other_execution_is_rejected():
    with pytest.raises(ValueError, match="execution_mismatch"):
        parse(candidate(execution_id="22222222-2222-4222-8222-222222222222"))


@pytest.mark.parametrize("raw", [b"{}", b"[]", b"null", b"{", b"\xff", b" " * (MAX_BYTES + 1), b"{\"schema\":1,\"schema\":1}"])
def test_malformed_or_oversized_input(raw):
    with pytest.raises(ValueError):
        parse(raw)


@pytest.mark.parametrize("execution", ["$(id)", "../path", "https://example.org", "a" * 36])
def test_binding_cannot_contain_script_or_location(execution):
    with pytest.raises(ValueError, match="invalid_execution_id"):
        parse(candidate(), execution_id=execution)
