# Caller-Owned Artifact Upload

Status: Accepted

Artifact upload belongs in an explicit caller step. The composite Action keeps
read-only permissions and never uploads automatically. No companion Action is
needed: callers can use their chosen storage provider and retention policy.

For GitHub-hosted artifacts, upload the verified bundle as a unit. A selection
of four legacy paths omits the evidence graph, claims and other exports
needed for offline verification. Use a fresh runner directory and keep
generation and upload adjacent.

```yaml
name: Archive AI-BOM
on: [push]
permissions:
  contents: read

jobs:
  inventory:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v7
      - id: bom
        uses: 0disoft/ai-bom-generator@v1.9.0
        with:
          model-directory: .
          redaction: strict
      - name: Upload verified bundle
        if: success() && steps.bom.outputs.exit-code == '0' && steps.bom.outputs.bundle-path != ''
        uses: actions/upload-artifact@cf430e030ddbb5b0abf93d22962f4752f3646cd9 # v7.0.2
        with:
          name: ai-bom-${{ github.run_id }}-${{ github.run_attempt }}
          path: ${{ steps.bom.outputs.bundle-path }}
          include-hidden-files: false
          if-no-files-found: error
          retention-days: 7
```

Download and extract the artifact into a fresh directory. Run
`ai-bom verify ./restored.aibom` where `restored.aibom/manifest.json` is
the extracted manifest. Hidden coordination locks are outside the manifest.
If you request a review report, its `report-path` is separate from the bundle.

Only upload evidence intended for the repository audience. Keep caches,
error reports and source files private. Strict redaction is best effort.
Avoid unconditional uploads after failures, which can expose stale files.
Choose retention according to the sensitivity of the evidence.

Upload failures fail the caller step; they do not undo local generation. The
caller owns retries, artifact deletion, repository access, storage quotas, and
retention settings. A retry should use a distinct run attempt name. GitHub
Enterprise Server users must choose their platform-supported upload mechanism.

Rollback is removal of the caller upload step or deletion of its hosted artifact.
No generator state migration or permission expansion is involved.
