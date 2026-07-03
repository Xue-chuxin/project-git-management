---
name: project-git-management
description: Use when starting, continuing, or finishing work in any project that must be under Git management; when a project lacks .git or origin, needs GitHub/Gitee/CNB remote creation, or completed changes must be committed and pushed.
---

# Project Git Management

## Overview

Ensure every project has local Git, a configured remote repository, and completed work committed and pushed. Use the bundled helper script for deterministic checks and sync; do not hand-roll remote creation unless the script cannot support the case.

## Required Workflow

At the start of project work or before the first file change:

```bash
python3 <skill>/scripts/project_git.py --project <project-root> doctor
python3 <skill>/scripts/project_git.py --project <project-root> ensure-remote
```

At task or milestone completion:

```bash
python3 <skill>/scripts/project_git.py --project <project-root> sync -m "<clear commit message>"
```

If the script reports `no_changes`, do not create an empty commit. If it reports suspicious secret files, stop and fix `.gitignore`, rename the file, or explicitly decide that committing the file is intentional before using `--allow-secret-files`.

## Command Reference

| Command | Use |
|---|---|
| `doctor` | Check Git repo, `origin`, config, provider, and token readiness. |
| `ensure-remote` | Run `git init` if needed, create the configured remote repo, and add `origin`. |
| `sync` | Check changed files, block likely secrets, `git add -A`, commit, and push. |
| `status-json` | Emit machine-readable state for agents and automation. |

Common options:

```bash
--project <path>                  # project directory; defaults to .
--config <path>                   # global config; defaults to ~/.codex/project-git-management/config.json
ensure-remote --dry-run           # preview init/create/add-remote actions
sync --no-ensure-remote           # only commit/push when origin already exists
sync --allow-secret-files         # override secret-file guard
```

## Configuration

Read `references/config.md` when config is missing, a provider fails validation, or the project needs non-default platform/visibility/naming behavior.

Default global config path:

```text
~/.codex/project-git-management/config.json
```

Optional per-project override:

```text
.codex/project-git.json
```

The project config deep-merges over the global config. Default provider is a single primary remote; multi-platform mirroring is intentionally out of scope for v1.

## Operating Rules

- Prefer `ensure-remote` before meaningful project edits so work never accumulates outside Git.
- Prefer `sync` at task/milestone completion, not after every tiny edit.
- Inspect `git status --short` before `sync` if generated files, build artifacts, or unrelated changes might be present.
- Use clear commit messages such as `feat: add checkout flow` or `chore: sync project setup`.
- Never embed tokens in Git remote URLs; provider tokens come from environment variables only.
- Existing `origin` wins: do not create a second remote unless the user explicitly asks.
- If `sync` push fails because credentials are unavailable, report the exact Git error and leave the local commit intact.
