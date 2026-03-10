# Contributing

Please run the repository's git hooks installer to enable automatic pre-push formatting and lint fixes.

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

This sets `core.hooksPath` to the repository's `.githooks` directory. The `pre-push` hook will run `pre-commit` on all files, apply autofixes where possible, commit any fixes to your branch, and abort the push if checks still fail.

Notes:
- The hook expects `pre-commit` to be available on your PATH; if you use a local virtualenv, the hook tries to source `.venv/bin/activate` first.
- The hook will create an automatic commit with message `chore: apply pre-commit fixes [skip ci]` when autofixes are applied. You can revert or amend that commit as usual.
