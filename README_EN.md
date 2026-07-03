# Project Git Management Skill

[中文文档](./README.md) | English

A general-purpose Codex skill for project-level Git management. It helps every project stay under Git control, automatically creates a configured GitHub / Gitee / CNB repository, sets `origin`, commits finished work, and pushes it to the remote repository.

## Features

- Detect whether a project is already a Git repository.
- Run `git init` automatically when `.git` is missing.
- Create a remote repository when `origin` is missing.
- Support GitHub, Gitee, and CNB.
- Create private repositories by default to avoid accidental public exposure.
- Commit and push task or milestone results with one command.
- Skip empty commits when there are no changes.
- Block likely secret files such as `.env`, `.pem`, private keys, and registry credential files.
- Provide `status-json` for Codex agents and other automation tools.

## Repository Layout

```text
project-git-management/
├── SKILL.md                  # Main Codex skill instructions
├── agents/openai.yaml         # Codex UI metadata
├── references/config.md       # Configuration reference
├── scripts/project_git.py     # Git management CLI helper
└── tests/test_project_git.py  # Unit tests and local integration tests
```

## Installation

Copy this repository into your Codex skills directory:

```bash
mkdir -p ~/.codex/skills
cp -R project-git-management ~/.codex/skills/project-git-management
```

After installation, you can ask Codex:

> Use project-git-management to manage this project and push completed work.

You can also run the helper script directly.

## Global Configuration

Create the global config file:

```bash
mkdir -p ~/.codex/project-git-management
vim ~/.codex/project-git-management/config.json
```

GitHub example:

```json
{
  "defaultProvider": "github",
  "defaultVisibility": "private",
  "defaultBranch": "main",
  "repoNameTemplate": "{project_slug}",
  "providers": {
    "github": {
      "owner": "your-user-or-org",
      "ownerType": "user",
      "tokenEnv": "GITHUB_TOKEN"
    }
  }
}
```

Gitee example:

```json
{
  "defaultProvider": "gitee",
  "defaultVisibility": "private",
  "defaultBranch": "main",
  "repoNameTemplate": "{project_slug}",
  "providers": {
    "gitee": {
      "namespace": "your-user-or-org",
      "ownerType": "user",
      "tokenEnv": "GITEE_TOKEN"
    }
  }
}
```

CNB example:

```json
{
  "defaultProvider": "cnb",
  "defaultVisibility": "private",
  "defaultBranch": "main",
  "repoNameTemplate": "{project_slug}",
  "providers": {
    "cnb": {
      "slug": "your-group-slug",
      "tokenEnv": "CNB_TOKEN"
    }
  }
}
```

## Token Setup

The script reads provider tokens only from environment variables. Tokens are never embedded in Git remote URLs.

```bash
export GITHUB_TOKEN="your GitHub token"
export GITEE_TOKEN="your Gitee token"
export CNB_TOKEN="your CNB token"
```

The token needs permission to create repositories. Git push authentication still uses your local Git credentials or SSH keys.

## Basic Usage

Check project readiness:

```bash
python3 ~/.codex/skills/project-git-management/scripts/project_git.py \
  --project /path/to/project \
  doctor
```

Ensure local Git and remote `origin` exist:

```bash
python3 ~/.codex/skills/project-git-management/scripts/project_git.py \
  --project /path/to/project \
  ensure-remote
```

Commit and push completed work:

```bash
python3 ~/.codex/skills/project-git-management/scripts/project_git.py \
  --project /path/to/project \
  sync -m "feat: initialize project"
```

When the current directory is the project root:

```bash
python3 ~/.codex/skills/project-git-management/scripts/project_git.py doctor
python3 ~/.codex/skills/project-git-management/scripts/project_git.py ensure-remote
python3 ~/.codex/skills/project-git-management/scripts/project_git.py sync -m "chore: sync project"
```

## Commands

| Command | Purpose |
|---|---|
| `doctor` | Check Git repository, `origin`, config file, provider config, and token state. |
| `ensure-remote` | Initialize Git if needed, create the remote repository, and add `origin`. |
| `sync` | Check changes, block likely secrets, commit, and push. |
| `status-json` | Emit machine-readable JSON for automation. |

Common options:

```bash
--project <path>                  # Project directory; defaults to current directory
--config <path>                   # Config path; defaults to ~/.codex/project-git-management/config.json
ensure-remote --dry-run           # Preview actions without creating repositories or changing remotes
sync --no-ensure-remote           # Only commit/push when origin already exists
sync --allow-secret-files         # Explicitly allow suspicious secret-like files
```

## Project-Level Overrides

Create this file inside a project when it needs a different provider, owner, repository name, branch, or visibility:

```text
.codex/project-git.json
```

Example:

```json
{
  "defaultProvider": "gitee",
  "repoNameTemplate": "client-a-{project_slug}",
  "providers": {
    "gitee": {
      "namespace": "client-a",
      "ownerType": "org"
    }
  }
}
```

The project config is deep-merged over the global config.

## Secret Protection

By default, `sync` refuses to commit likely secret files, including:

- `.env`
- Non-example `.env.*` files such as `.env.local`
- `*.pem`
- `*.key`
- `*.p12`
- `*.pfx`
- Private keys such as `id_rsa` and `id_ed25519`
- `.npmrc`
- `.pypirc`

If a file is intentionally safe to commit, pass:

```bash
python3 ~/.codex/skills/project-git-management/scripts/project_git.py sync \
  -m "chore: add intentional secret template" \
  --allow-secret-files
```

Prefer committing `.env.example`, `.env.sample`, or `.env.template` instead of real secret files.

## Testing

Run the test suite:

```bash
python3 -m unittest discover -s tests -v
```

The tests cover:

- GitHub / Gitee / CNB repository creation request generation.
- Global and project config deep merge.
- Repository name slug normalization.
- Git initialization and remote setup for new projects.
- Commit and push flow with a local bare repository.
- No-op behavior when there are no changes.
- Secret-file blocking.

## License

MIT License. See [LICENSE](./LICENSE).
