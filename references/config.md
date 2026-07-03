# Project Git Management Configuration

## Global config

Create:

```text
~/.codex/project-git-management/config.json
```

Minimal example:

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
    },
    "gitee": {
      "namespace": "your-user-or-org",
      "ownerType": "user",
      "tokenEnv": "GITEE_TOKEN"
    },
    "cnb": {
      "slug": "your-group-slug",
      "tokenEnv": "CNB_TOKEN"
    }
  }
}
```

Set only one `defaultProvider` per project. Supported values: `github`, `gitee`, `cnb`.

## Per-project override

Create `.codex/project-git.json` inside a project when it needs a different platform, owner, repo name, branch, or visibility. It deep-merges over the global config.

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

## Fields

| Field | Meaning |
|---|---|
| `defaultProvider` | Primary provider used for automatic repository creation. |
| `defaultVisibility` | `private` or `public`; CNB also supports `secret`. Defaults to `private`. |
| `defaultBranch` | Branch used when initializing a new Git repository. Defaults to `main`. |
| `repoNameTemplate` | Supports `{project_name}` and `{project_slug}`. Rendered name is slug-normalized. |
| `providers.*.tokenEnv` | Environment variable containing the provider API token. Required for automatic creation. |
| `providers.*.remoteProtocol` | `https` or `ssh`; defaults to `https`. Tokens are never embedded in remotes. |
| `ownerType` | For GitHub/Gitee: `user` or `org`; defaults to `user`. |

## Provider notes

- GitHub user repos use `POST https://api.github.com/user/repos`.
- GitHub org repos use `POST https://api.github.com/orgs/{owner}/repos` when `ownerType` is `org`.
- Gitee user/namespace repos use `POST https://gitee.com/api/v5/user/repos`.
- Gitee org repos use `POST https://gitee.com/api/v5/orgs/{org}/repos` when `ownerType` is `org`.
- CNB repos use `POST https://api.cnb.cool/{slug}/-/repos`.

## Token setup

Export tokens in the shell or agent environment before running `ensure-remote`:

```bash
export GITHUB_TOKEN="..."
export GITEE_TOKEN="..."
export CNB_TOKEN="..."
```

Use provider tokens with permission to create repositories and push code. Git push authentication is handled by normal Git credentials or SSH keys; API tokens are only used for repository creation.
