# Deployment: three layers, two AWS planes

The deployment question that mattered was not which platform has enough compute. It was who can touch the runtime. Agents need a place to run commands, read logs and rehearse changes every day; production needs to change only through a reviewed, signed path. The architecture separates the two.

## Layers

| Layer | Platform | Holds |
|---|---|---|
| Source and tasks | GitHub | Code, issues (the task bus), reviews, CI |
| Runtime | AWS, two planes | **Production plane:** the host that runs scheduled workloads and accepts only signed releases. **Workbench plane:** a VM where agents work, with no production credentials |
| Private data | On-premises Mac and NAS | Photo archive, large files, private material; not attached to any network scheme |
| Facade (designed) | Cloudflare | Access login, outbound-only Tunnel, static pages |

```mermaid
flowchart TB
    subgraph GitHub
        repo[(Repositories<br/>issues, PRs, CI)]
    end
    subgraph AWS["AWS (one region)"]
        subgraph WB[Workbench plane]
            vm[Workbench VM<br/>zero inbound, no key pair<br/>instance role: SSM only]
        end
        subgraph PROD[Production plane]
            host[Production host<br/>zero inbound, SSM only]
            units[systemd oneshot containers]
            host --- units
        end
        cb[CodeBuild: test, image,<br/>trusted builder]
        kms[(KMS signing keys)]
        s3[(S3 approved/ prefix)]
        ecr[(ECR)]
    end
    subgraph OnPrem[On-premises]
        mac[Mac + NAS]
    end
    agents[Agents] -->|SSM session,<br/>tag-scoped| vm
    repo -->|reviewed commit| cb
    cb --> ecr
    cb -->|build attestation| kms
    s3 -->|signed bundle| host
    ecr -->|pull by digest| host
    agents -.->|local only| mac
```

## Production plane

### The host

- One ARM instance with no inbound ports. The only management channel is SSM.
- Every workload is a systemd `oneshot` unit that runs a container with a read-only root filesystem, a non-root user, `--cap-drop ALL`, `no-new-privileges`, memory, CPU and process-count limits, a size-limited `noexec` tmpfs, and a start timeout. Timers drive the units; a hung workload is killed by systemd, not by a human.
- Credentials and runtime configuration are bind-mounted read-only. Model spending is capped by a budget file that the workload can read but not write.
- The CI workflows that used to mutate the host are disabled in source; the only active AWS workflow is a read-only inventory.

### Signed-release chain

A change reaches production only as a signed release. The modules in [`release/`](../release/) implement the host side.

1. **Test and build.** Two CodeBuild projects run the tests and build the image from a reviewed commit.
2. **Build attestation.** A third CodeBuild project, the trusted builder, checks the records of both builds and signs an attestation with a KMS key that only it can use. It has no source checkout and does not run repository code, so nothing an agent writes can execute with that key.
3. **Candidate.** A flat JSON document of at most 8 KB is bound to an execution UUID, the image digest and the target workload.
4. **Approval.** A second key signs the candidate. The bundle is written to an `approved/` prefix with `--if-none-match '*'`, so an existing object can never be overwritten.
5. **Dispatch.** A fixed SSM document is the only command the dispatcher may send. It accepts exactly two parameters, an `ExecutionId` (UUID) and a `ManifestDigest` (64 lowercase hex characters), and its single step executes the host entrypoint. There is no way to pass a shell command through it.
6. **Verify and install on the host.**
   - Both RSA-PSS signatures are verified offline against public keys pinned on the host.
   - The claim is single-use, recorded in SQLite, and a `flock` per configuration file serialises writers.
   - The image is pulled by digest, then its architecture, user and entrypoint are checked against policy.
   - The image line in the unit configuration is replaced atomically and the timers are restored. Five versions are retained per workload.
7. **Receipt.** The host writes a receipt that binds the execution, digest and outcome; an acceptance step that did not dispatch the release checks it against the source contract and the next scheduled run.

Rollback is a new signed candidate with `operation=rollback` through the same path. Nothing retries automatically and nothing edits the host configuration by hand.

**Status.** Installed in October 2026 and used for the content workload, followed by an activate-and-rollback drill that restored the unit configuration byte for byte. Extending it to the research platform's workloads requires per-workload builder targets and host policy entries.

**Known trade-off.** The approval signature was designed for a human identity with MFA. To keep routine releases free of manual steps, the approval key is now held by the orchestrator-side identity, which can also upload bundles and send the fixed SSM command. The build signature remains out of agents' reach, so the chain still guarantees that only reviewed, CodeBuild-built images run; it no longer guarantees an approval independent of the agent side.

## Workbench plane

- One ARM VM in the same region, encrypted root volume, no inbound rules, no key pair. Its instance role carries only the SSM management policy.
- Agents enter through SSM Session Manager. Each agent identity has one `ssm:StartSession` grant, limited to instances tagged for the workbench. Adding an agent or a new kind of task does not require new IAM grants.
- The VM holds no production credentials. Agents rehearse, run batch jobs and read their own logs there; nothing produced on the workbench enters the signing chain.
- Code reaches the workbench as a git-less export: an archive of one commit, filtered by an exclude list and passed through a privacy scan that must report zero hits. No deploy keys and no git history land on the machine.

IAM appears in exactly three places: building the workbench, the per-identity session grants, and the release pipeline.

## On-premises tier

The Mac and the NAS hold the photo archive and other private material. They are deliberately not joined to any network scheme; a local agent reaches them directly, and cloud agents ask that agent to relay. The trade-off is explicit in the access matrix: no cloud agent has first-class access to private data.

## Access matrix (target)

| Resource | Owner | Orchestrator | Coding agents | Low-cost workers |
|---|---|---|---|---|
| GitHub | Full | Full | Full | Issues only |
| Workbench: shell, jobs, logs | Not needed | SSM session | SSM session | Through a worker that runs on the workbench |
| Production: deploy | Approves new workloads and IAM changes only | Starts signed releases | Starts signed releases | None |
| Production: shell | None | None in routine operation | None | None |
| Web facade (designed) | Browser via Access | Yes | Yes | None |
| Mac and NAS | Local | Relayed by the local agent | Local agent only | None |

Production is intentionally unreachable for routine work. The workbench absorbs that cost.

## Facade (designed, not deployed)

- Cloudflare Access puts a login in front of web consoles, and a Tunnel makes only outbound connections from the workbench, so no inbound port opens anywhere.
- The application behind it verifies the Access JWT itself and fails closed if the header, signature, audience or subject does not check out.
- The configuration is written as a reviewed package; it has not been applied.

## Alternatives considered

| Option | Why not |
|---|---|
| Every agent reaches production through its own IAM grant | Grants accumulate with every new agent and task type, and each one needs an administrator |
| Everything on-premises behind a tunnel | No uptime when power or the home network drops; cloud agents cannot reach the LAN |
| Cloudflare as the runtime | Workers have per-request CPU limits far below a long-running agent loop or a backtest; Containers start from a fresh disk after sleeping, which does not fit stateful Postgres or SQLite workloads |
| A mesh VPN joining cloud and home | Rejected to keep the NAS off every network; session access through SSM covers the workbench without it |
| Free external compute (Kaggle, Colab, free cloud tiers) | Useful only for GPU work on public data; quotas change without notice, which is exactly the silent degradation this system tries to avoid |

Budget: the AWS bill is capped at $100 a month; the workbench adds about $30.
