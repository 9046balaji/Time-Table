# Review and release a change

Create a focused branch and connect the change to a user-visible outcome. Include migration impact, access restrictions, fallback behavior and documentation in the pull request. Ask the owner of each affected boundary to review it.

## Interpret CI

The [workflow reference](workflows.md) lists tracked triggers, job steps and artifacts. Check branch protection separately. A skipped job supplies no test evidence.

| Workflow | Review and response |
| --- | --- |
| Architecture documentation | Regenerate affected references, resolve drift and inspect diagrams. |
| CI | Reproduce the first failed lint, portability, secret, type or test job and inspect its report. |
| CodeQL | Trace the reported data flow and review the fix or documented disposition with security. |
| Security | Check dependency versions and scanner output. Assign remediation and rerun the affected scan. |
| Docker | Inspect the candidate image scan and CycloneDX inventory. Resolve blocking high or critical findings before publication. |
| GHCR cleanup | Check retention policy, package permissions and protected digests before retrying registry maintenance. |

## Tracked versus local workflows

Only the **6** Git-tracked workflows above run in clean checkouts and remote GitHub Actions. Three additional local files exist in `.github/workflows/` but are excluded by `.gitignore`:

- `advanced-quality.yml` — references `config/quality/requirements-quality-advanced.txt` and `scripts/quality.py advanced-static` (both present locally).
- `nightly-security.yml` — references `docs/audits/2026-12-21-multi-institution/runtime-v32/current_openapi_v32.json` (**absent from this checkout**).
- `release-verify.yml` — references `docs/audits/2026-12-21-multi-institution/RELEASE_MANIFEST_V32.json` (**absent from this checkout**).

Do not document these local drafts as active CI or enable them until their missing baseline paths are reconciled with the release owner.

## Promote an artifact

Rotate disclosed secrets, restrict evidence and investigate use before correcting source. Avoid broad scanner exclusions. Compare resolved dependency versions in the lockfile and verify the tested image digest.

The [image workflow](https://github.com/9046balaji/Time-Table/blob/main/.github/workflows/docker-build-and-publish.yml) scans a local candidate before publication. Verify the published digest and provenance, especially for multi-platform builds. Check that the scan covers the architecture you plan to run.

Record the release commit, image digest, migration head, recovery rehearsal, isolation tests and user acceptance results. Resolve missing evidence with the release owner. Follow [targeted deployment](deployment.md) and retain the previous digest through the observation period. Registry publication alone does not authorize rollout.
