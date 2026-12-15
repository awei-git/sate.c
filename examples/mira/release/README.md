# release

The signed release path for container workloads on a single host. A release is a small JSON candidate (workload, image digest, rollback digest, source commit, test attestation). It is applied only when two independent signatures check out, and each execution id can be claimed exactly once. The host side accepts no free-form command, path, service or environment from a release.

| Path | What it is |
|---|---|
| `release_contract.py` | Strict offline parser for release candidates: fixed field set, size limit, digest formats, duplicate-key rejection. Parsing is not approval. |
| `release_authority.py` | Detached RSA-PSS SHA256 signature checks (KMS-compatible, verifiable offline). Needs both a builder attestation and a separately keyed approval (designed for a human approver; see `docs/deployment.md` for how the approval key is held today); trust roots come from the installed policy, never from the candidate. |
| `release_receipts.py` | SQLite single-use claims (`CLAIMED` / `COMPLETED` / `REJECTED_BEFORE_SWITCH`) and per-workload locks. An unknown outcome never expires into a re-run. |
| `restricted_host.py` | The image switch: fixed workload table, reviewed unit hashes, image inspection against the runtime boundary and workload contract, timer quiesce, locked atomic config rewrite (fsync, read-back), timer restore. |
| `release_versions.py` | Retained image versions (keeps 5) with an optional write-once S3 archive bound by checksum and version id. |
| `restricted_entrypoint.py` | The fixed entrypoint a root-run document calls with an execution id and a manifest hash. |
| `restricted_policy.py` | Builds the root-owned host policy from an export of the reviewed commit and verifies installed units against it. |
| `restricted-boundary.json` | CloudFormation for the trust boundary: a read-only IAM policy, two independent KMS signing keys and the fixed SSM document. Placeholder account `123456789012`. |
| `restricted-g2-signers/template.json` | CloudFormation for the signer side: three CodeBuild projects with their IAM roles, policies and log groups. |
| `units/` | Hardened example systemd units for the four workloads (`docker run --read-only --cap-drop ALL`, no new privileges, fixed user). |

The workload names (`mira`, `collector`, `analyzer`, `example-workload`) and all account ids, bucket names and ARNs are placeholders.

## Tests

From the repository root, with `requirements-dev.txt` installed:

```
pytest release/tests
```

The tests generate throwaway RSA keys, build manifests from `units/`, and drive the host code against temp directories with the `docker`/`systemctl` calls replaced by recorders. Nothing touches AWS or the local system.
