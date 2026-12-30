# Xplico evidence retention policy

Tracked evaluation and review evidence stays available for inspection. A path in `.gitignore`, a local path string, or a `.codex` directory does not by itself justify deletion, establish a secret, or prove that publication is safe. Each category below has a separate purpose and review rule.

This policy records a repository audit. It is not owner acceptance of publication, licensing, PyPI ownership, or product release.

The evaluation tree was removed from the current working tree in PR #41 and preserved at the [`archive/eval-v0.2`](https://github.com/komaksym/xplico/tree/archive/eval-v0.2/eval) tag. References to `eval/` record that history; those paths are not present on current `main`.

## Frozen evaluation packet images

The 243 historical PNG files under `eval/runs/2026-10-08-release-check/packets/**/*.png` are frozen reader-capture evidence in the `archive/eval-v0.2` tag. New packet media stays out of ordinary changes.

## Path-bearing text evidence

Editable published docs and provenance records use portable or repo-relative paths. The only remaining tracked home-style absolute path is the standard GitHub Ubuntu Homebrew setup path in `.github/workflows/pr.yml`:

- `.github/workflows/pr.yml` (standard Homebrew path on the GitHub Ubuntu runner)

Do not copy local home paths into new docs, tests, prompts, or provenance records. Historical internal planning and research records under `docs/internal/` are retained as historical records and may mention earlier relative paths or workspace details. Review publication surfaces separately from Git retention. A home-path string can disclose environment detail. It is neither a secret finding nor proof that content is safe to publish.

## Provenance records

Tracked media provenance records under `docs/**/provenance.json` and `docs/media/readme/*.receipt.json` record their source, prompt, and image hashes. Keep each `image_sha256` and `prompt_sha256` synchronized with the current PNG, JPG, and prompt bytes. A prompt or image edit needs a refreshed hash in its own change. `docs/PROVENANCE.md` pins the copied design records and notes the expected content extension for `docs/internal/CONTEXT.md`.

## PR review and provenance assets

Tracked review visuals under `.codex-pr-infographics/` are retired. `.gitignore` ignores all `.codex-pr-infographics/` paths, and no tracked files remain there. Do not add new files there or restore retired sets. A PR body uses a GitHub-hosted URL for an attached image. Write ephemeral outputs under `artifacts/`, which `.gitignore` already ignores. A new curated agent-generated visual stays outside Git with its rendered image, prompt, and provenance together under a named review purpose. Active README and documentation media stays under `docs/media/`.

## Internal planning and research records

Nine tracked files under `docs/internal/` are public historical planning and research records moved there before public cleanup. They are retained as historical records, not as current operator instructions or proof of release acceptance:

- `docs/internal/CONTEXT.md`
- `docs/internal/PLANS.md`
- `docs/internal/START-HERE.md`
- `docs/internal/reports/AI code comprehension Reddit and X.md`
- `docs/internal/reports/AI code comprehension last three months.md`
- `docs/internal/reports/AI code comprehension pain points.md`
- `docs/internal/reports/PR explainer video rendering bakeoff plan.md`
- `docs/internal/reports/PR explainer video rendering bakeoff results.md`
- `docs/internal/reports/PR explainer video rendering options.md`

Keep new internal research or planning material out of Git. A removal or content change to these nine files needs an explicit content-based task; an ignore pattern or local path string does not authorize it.

## Existing cleanups and the hygiene guard

Earlier cleanups removed 24 generated run logs under `eval/runs/2026-10-08-release-check/logs/`, retired historical MVP evidence and launch drafts, and removed the old `.codex-pr-infographics/` tracked exceptions. Those files remain in Git history and in the `archive/eval-v0.2` tag where applicable. Do not restore retired evidence.

The release verifier runs `scripts/check-hygiene.sh` against the Git index before building. The guard rejects exact cache directory names, bytecode, root `dist` output, eval run logs, and `.private` directories. Real index tests cover forced additions, names containing newlines, and similarly named Markdown that must remain allowed. `tests/test_repo_hygiene_policy.py` checks this policy against the tracked index, the ignore rules, the home-path exception inventory, provenance hashes, and retention-doc links. See [`.gitignore`](../.gitignore) for the ignore rules.

No tracked deletion or history rewrite follows from an ignore match or a local path string. A deletion needs a content-based retention decision and an explicit task that authorizes it.
