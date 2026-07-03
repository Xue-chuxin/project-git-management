# Project Git Management Skill

中文 | [English](./README_EN.md)

一个用于 Codex 的通用项目 Git 管理 Skill：让每个项目都自动进入规范的 Git 管理流程，并在配置好远程平台后自动创建 GitHub / Gitee / CNB 仓库、设置 `origin`、提交并推送阶段性成果。

## 功能特性

- 自动检查项目是否已经是 Git 仓库。
- 项目没有 `.git` 时自动执行 `git init`。
- 项目没有 `origin` 时，根据配置自动创建远程仓库。
- 支持 GitHub、Gitee、CNB 三个平台。
- 默认创建私有仓库，避免误公开。
- 任务或阶段完成时自动 `git add -A`、`git commit`、`git push`。
- 无变更时自动跳过，不创建空提交。
- 阻止误提交 `.env`、`.pem`、私钥等疑似敏感文件。
- 提供 `status-json`，方便 Codex 或其他自动化工具读取项目状态。

## 目录结构

```text
project-git-management/
├── SKILL.md                  # Codex Skill 主说明
├── agents/openai.yaml         # Codex UI 元数据
├── references/config.md       # 配置说明
├── scripts/project_git.py     # Git 管理 CLI 工具
└── tests/test_project_git.py  # 单元测试和本地集成测试
```

## 安装方式

把本仓库放到你的 Codex skills 目录：

```bash
mkdir -p ~/.codex/skills
cp -R project-git-management ~/.codex/skills/project-git-management
```

安装后，可直接对 Codex 说：

> 使用 project-git-management 管理这个项目，并在任务完成后提交推送。

也可以直接运行脚本。

## 全局配置

创建配置文件：

```bash
mkdir -p ~/.codex/project-git-management
vim ~/.codex/project-git-management/config.json
```

GitHub 示例：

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

Gitee 示例：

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

CNB 示例：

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

## Token 配置

脚本只从环境变量读取平台 Token，不会把 Token 写入 Git remote URL。

```bash
export GITHUB_TOKEN="你的 GitHub Token"
export GITEE_TOKEN="你的 Gitee Token"
export CNB_TOKEN="你的 CNB Token"
```

Token 需要具备创建仓库的权限。代码推送仍使用你本机已有的 Git 凭据或 SSH Key。

## 基本用法

检查项目状态：

```bash
python3 ~/.codex/skills/project-git-management/scripts/project_git.py \
  --project /path/to/project \
  doctor
```

确保项目有 Git 仓库和远程 `origin`：

```bash
python3 ~/.codex/skills/project-git-management/scripts/project_git.py \
  --project /path/to/project \
  ensure-remote
```

任务完成后提交并推送：

```bash
python3 ~/.codex/skills/project-git-management/scripts/project_git.py \
  --project /path/to/project \
  sync -m "feat: 完成项目初始化"
```

当前目录就是项目时可以简写：

```bash
python3 ~/.codex/skills/project-git-management/scripts/project_git.py doctor
python3 ~/.codex/skills/project-git-management/scripts/project_git.py ensure-remote
python3 ~/.codex/skills/project-git-management/scripts/project_git.py sync -m "chore: sync project"
```

## 常用命令

| 命令 | 作用 |
|---|---|
| `doctor` | 检查 Git 仓库、`origin`、配置文件、平台配置和 Token 状态。 |
| `ensure-remote` | 没有 `.git` 就初始化；没有 `origin` 就创建远程仓库并添加 remote。 |
| `sync` | 检查变更、阻止疑似密钥文件、提交并推送。 |
| `status-json` | 输出机器可读 JSON，方便自动化判断下一步。 |

常用选项：

```bash
--project <path>                  # 指定项目目录，默认当前目录
--config <path>                   # 指定配置文件，默认 ~/.codex/project-git-management/config.json
ensure-remote --dry-run           # 只预览，不创建仓库或修改 remote
sync --no-ensure-remote           # 不自动创建 remote，只提交推送已有 origin
sync --allow-secret-files         # 明确允许提交疑似敏感文件
```

## 项目级覆盖配置

如果某个项目需要不同平台、owner、仓库名或可见性，可以创建：

```text
.codex/project-git.json
```

示例：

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

项目配置会覆盖并深度合并全局配置。

## 安全策略

默认会拒绝提交以下疑似敏感文件：

- `.env`
- `.env.local` 等非示例环境变量文件
- `*.pem`
- `*.key`
- `*.p12`
- `*.pfx`
- `id_rsa`、`id_ed25519` 等私钥文件
- `.npmrc`
- `.pypirc`

如果确实要提交，需要显式加：

```bash
python3 ~/.codex/skills/project-git-management/scripts/project_git.py sync \
  -m "chore: add intentional secret template" \
  --allow-secret-files
```

更推荐提交 `.env.example`、`.env.sample` 或 `.env.template`。

## GitHub 开源发布步骤

如果你想把这个 Skill 开源到 GitHub：

```bash
cd project-git-management

git init -b main
git add -A
git commit -m "feat: open source project git management skill"
```

然后在 GitHub 创建一个公开仓库，例如：

```text
project-git-management
```

添加远程并推送：

```bash
git remote add origin git@github.com:<你的用户名或组织>/project-git-management.git
git push -u origin main
```

如果使用 HTTPS：

```bash
git remote add origin https://github.com/<你的用户名或组织>/project-git-management.git
git push -u origin main
```

## 测试

运行测试：

```bash
python3 -m unittest discover -s tests -v
```

当前测试覆盖：

- GitHub / Gitee / CNB 建仓请求生成。
- 全局配置和项目配置深度合并。
- 仓库名 slug 化。
- 新项目初始化 Git 并添加 remote。
- 本地 bare repo 的 commit + push 流程。
- 无变更时不创建空提交。
- 疑似敏感文件阻断。

## 许可证

本项目使用 MIT License。详见 [LICENSE](./LICENSE)。
