# Contributing

Please run the repository's git hooks installer to enable the single pre-push autofix flow.

1. Install Python deps (example using a virtualenv):

```bash
python -m pip install --upgrade pip
pip install -r requirements.txt
pip install pre-commit
```

2. Install the git hooks for this repo:

```bash
./scripts/install-git-hooks.sh
```

This sets `core.hooksPath` to the repository's `.githooks` directory. We use a single `pre-push` hook as the canonical enforcement point:

- Behavior: the `pre-push` hook runs `pre-commit` across the repository, applies autofixes where possible, and will create an automatic commit with message `chore: apply pre-commit fixes [skip ci]` when fixes were applied. If checks still fail after autofix, the hook will print a clear warning but allow the push to proceed.

- Rationale: a single pre-push flow gives a consistent, repo-wide autofix step while avoiding surprises from CI-side auto-commits. Developers still get fast feedback by running `pre-commit` locally before pushing.

Notes:
- The hook expects `pre-commit` to be available on your PATH; if you use a local virtualenv, the hook attempts to source `.venv/bin/activate` first.
- If you prefer to run checks locally before pushing, you can run:

```bash
pre-commit run --show-diff-on-failure --all-files || true
pre-commit run --all-files || true
```

- To uninstall the repo hooks:

```bash
git config --unset core.hooksPath
```

If you have questions or want stricter behavior (e.g., aborting pushes on failures), open an issue or a PR and we can discuss the policy.
