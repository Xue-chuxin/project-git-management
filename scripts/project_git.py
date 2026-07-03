#!/usr/bin/env python3
"""Project Git Management helper.

Provides deterministic checks and automation for project-level Git hygiene:
initialize local Git, create configured remote repositories, add `origin`,
commit safe changes, and push completed work.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable


DEFAULT_CONFIG_PATH = Path.home() / ".codex" / "project-git-management" / "config.json"
PROJECT_CONFIG_RELATIVE = Path(".codex") / "project-git.json"
DEFAULT_REMOTE_NAME = "origin"


class ProjectGitError(RuntimeError):
    """Error that should be presented directly to a user or agent."""

    def __init__(self, message: str, exit_code: int = 2):
        super().__init__(message)
        self.exit_code = exit_code


class HttpRequestError(ProjectGitError):
    """HTTP failure with status metadata."""

    def __init__(self, method: str, url: str, status_code: int, body: str):
        clipped = body[:800].strip()
        super().__init__(f"{method} {url} failed with HTTP {status_code}: {clipped}", exit_code=3)
        self.method = method
        self.url = url
        self.status_code = status_code
        self.body = body


@dataclass(frozen=True)
class RepoInfo:
    provider: str
    repo_name: str
    owner: str
    remote_url: str
    web_url: str
    created: bool = True


Requester = Callable[..., dict[str, Any]]


def run_git(
    args: list[str],
    cwd: Path,
    *,
    check: bool = True,
    text: bool = True,
) -> subprocess.CompletedProcess:
    env = os.environ.copy()
    env.setdefault("GIT_TERMINAL_PROMPT", "0")
    result = subprocess.run(
        ["git", *args],
        cwd=str(cwd),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=text,
    )
    if check and result.returncode != 0:
        stderr = (result.stderr or "").strip()
        stdout = (result.stdout or "").strip()
        detail = stderr or stdout or f"exit code {result.returncode}"
        raise ProjectGitError(f"git {' '.join(args)} failed in {cwd}: {detail}", exit_code=4)
    return result


def git_output(args: list[str], cwd: Path, *, check: bool = True) -> str:
    return run_git(args, cwd, check=check).stdout.strip()


def find_git_root(path: Path) -> Path | None:
    result = run_git(["rev-parse", "--show-toplevel"], path, check=False)
    if result.returncode == 0 and result.stdout.strip():
        return Path(result.stdout.strip()).resolve()
    return None


def is_git_repo(path: Path) -> bool:
    return find_git_root(path) is not None


def init_repository(path: Path, branch: str) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    result = run_git(["init", "-b", branch], path, check=False)
    if result.returncode != 0:
        run_git(["init"], path)
        run_git(["symbolic-ref", "HEAD", f"refs/heads/{branch}"], path)
    root = find_git_root(path)
    if root is None:
        raise ProjectGitError(f"git init did not create a repository at {path}")
    return root


def deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    merged = dict(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = deep_merge(merged[key], value)
        else:
            merged[key] = value
    return merged


def read_json_file(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ProjectGitError(f"Invalid JSON in {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise ProjectGitError(f"Config file must contain a JSON object: {path}")
    return data


def load_config(project_root: Path, config_path: Path | None = None) -> tuple[dict[str, Any], list[Path]]:
    config_path = Path(config_path or DEFAULT_CONFIG_PATH).expanduser()
    project_config_path = project_root / PROJECT_CONFIG_RELATIVE
    config: dict[str, Any] = {}
    sources: list[Path] = []
    for path in (config_path, project_config_path):
        if path.exists():
            config = deep_merge(config, read_json_file(path))
            sources.append(path)
    return config, sources


def validate_config(config: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    provider = config.get("defaultProvider")
    if not provider:
        raise ProjectGitError(
            f"Missing defaultProvider. Create {DEFAULT_CONFIG_PATH} or {PROJECT_CONFIG_RELATIVE}."
        )
    providers = config.get("providers")
    if not isinstance(providers, dict) or provider not in providers:
        raise ProjectGitError(f"Missing providers.{provider} configuration.")
    provider_config = providers[provider]
    if not isinstance(provider_config, dict):
        raise ProjectGitError(f"providers.{provider} must be an object.")
    token_env = provider_config.get("tokenEnv")
    if not token_env:
        raise ProjectGitError(f"providers.{provider}.tokenEnv is required.")
    if not os.environ.get(token_env):
        raise ProjectGitError(f"Environment variable {token_env} is required for {provider}.")
    return provider, provider_config


def slugify_project_name(name: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", name.strip()).strip("-").lower()
    slug = re.sub(r"-{2,}", "-", slug)
    return slug or "project"


def render_repo_name(config: dict[str, Any], project_root: Path) -> str:
    project_name = project_root.name
    project_slug = slugify_project_name(project_name)
    template = config.get("repoNameTemplate") or "{project_slug}"
    try:
        rendered = template.format(project_name=project_name, project_slug=project_slug)
    except KeyError as exc:
        raise ProjectGitError(f"Unknown repoNameTemplate field: {exc}") from exc
    return slugify_project_name(rendered)


def normalize_visibility(value: str | None) -> str:
    visibility = (value or "private").strip().lower()
    if visibility not in {"private", "public", "secret", "internal"}:
        raise ProjectGitError(f"Unsupported visibility: {value}")
    return visibility


def provider_owner(provider: str, provider_config: dict[str, Any]) -> str:
    if provider == "github":
        owner = provider_config.get("owner")
    elif provider == "gitee":
        owner = provider_config.get("namespace") or provider_config.get("owner")
    elif provider == "cnb":
        owner = provider_config.get("slug")
    else:
        owner = None
    if not owner:
        raise ProjectGitError(f"providers.{provider} is missing owner/namespace/slug.")
    return str(owner).strip("/")


def remote_protocol(provider_config: dict[str, Any]) -> str:
    protocol = (provider_config.get("remoteProtocol") or "https").lower()
    if protocol not in {"https", "ssh"}:
        raise ProjectGitError(f"Unsupported remoteProtocol: {protocol}")
    return protocol


def construct_remote_url(provider: str, owner: str, repo_name: str, provider_config: dict[str, Any]) -> str:
    protocol = remote_protocol(provider_config)
    if provider == "github":
        return (
            f"git@github.com:{owner}/{repo_name}.git"
            if protocol == "ssh"
            else f"https://github.com/{owner}/{repo_name}.git"
        )
    if provider == "gitee":
        return (
            f"git@gitee.com:{owner}/{repo_name}.git"
            if protocol == "ssh"
            else f"https://gitee.com/{owner}/{repo_name}.git"
        )
    if provider == "cnb":
        return (
            f"git@cnb.cool:{owner}/{repo_name}.git"
            if protocol == "ssh"
            else f"https://cnb.cool/{owner}/{repo_name}.git"
        )
    raise ProjectGitError(f"Unsupported provider: {provider}")


def http_request(
    method: str,
    url: str,
    *,
    headers: dict[str, str] | None = None,
    data: dict[str, Any] | None = None,
    form: bytes | None = None,
) -> dict[str, Any]:
    request_headers = dict(headers or {})
    body: bytes | None = None
    if data is not None:
        body = json.dumps(data).encode("utf-8")
        request_headers.setdefault("Content-Type", "application/json")
    elif form is not None:
        body = form
        request_headers.setdefault("Content-Type", "application/x-www-form-urlencoded")
    request = urllib.request.Request(url, data=body, headers=request_headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            response_body = response.read().decode("utf-8")
            if not response_body:
                return {}
            try:
                parsed = json.loads(response_body)
            except json.JSONDecodeError:
                return {"raw": response_body}
            if isinstance(parsed, dict):
                return parsed
            return {"value": parsed}
    except urllib.error.HTTPError as exc:
        body_text = exc.read().decode("utf-8", errors="replace")
        raise HttpRequestError(method, url, exc.code, body_text) from exc
    except urllib.error.URLError as exc:
        raise ProjectGitError(f"{method} {url} failed: {exc}", exit_code=3) from exc


def create_remote_repository(
    config: dict[str, Any],
    repo_name: str,
    description: str = "",
    *,
    requester: Requester = http_request,
) -> RepoInfo:
    provider, provider_config = validate_config(config)
    owner = provider_owner(provider, provider_config)
    visibility = normalize_visibility(
        provider_config.get("visibility") or config.get("defaultVisibility") or "private"
    )
    token = os.environ[str(provider_config["tokenEnv"])]
    remote_url = construct_remote_url(provider, owner, repo_name, provider_config)

    try:
        if provider == "github":
            response = create_github_repo(
                owner, repo_name, description, visibility, token, provider_config, requester
            )
        elif provider == "gitee":
            response = create_gitee_repo(
                owner, repo_name, description, visibility, token, provider_config, requester
            )
        elif provider == "cnb":
            response = create_cnb_repo(
                owner, repo_name, description, visibility, token, requester
            )
        else:
            raise ProjectGitError(f"Unsupported provider: {provider}")
    except HttpRequestError as exc:
        if exc.status_code in {409, 422}:
            return RepoInfo(provider, repo_name, owner, remote_url, remote_url.removesuffix(".git"), False)
        raise

    web_url = str(response.get("html_url") or response.get("web_url") or remote_url.removesuffix(".git"))
    return RepoInfo(provider, repo_name, owner, remote_url, web_url, True)


def create_github_repo(
    owner: str,
    repo_name: str,
    description: str,
    visibility: str,
    token: str,
    provider_config: dict[str, Any],
    requester: Requester,
) -> dict[str, Any]:
    owner_type = (provider_config.get("ownerType") or provider_config.get("type") or "user").lower()
    if owner_type == "org":
        url = f"https://api.github.com/orgs/{urllib.parse.quote(owner)}/repos"
    else:
        url = "https://api.github.com/user/repos"
    body = {
        "name": repo_name,
        "description": description,
        "private": visibility != "public",
        "auto_init": False,
    }
    return requester(
        "POST",
        url,
        headers={
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {token}",
            "X-GitHub-Api-Version": "2022-11-28",
        },
        data=body,
    )


def create_gitee_repo(
    namespace: str,
    repo_name: str,
    description: str,
    visibility: str,
    token: str,
    provider_config: dict[str, Any],
    requester: Requester,
) -> dict[str, Any]:
    owner_type = (provider_config.get("ownerType") or provider_config.get("type") or "user").lower()
    if owner_type == "org":
        url = f"https://gitee.com/api/v5/orgs/{urllib.parse.quote(namespace)}/repos"
        form_fields = {}
    else:
        url = "https://gitee.com/api/v5/user/repos"
        form_fields = {"namespace": namespace}
    is_private = visibility != "public"
    form_fields.update(
        {
            "access_token": token,
            "name": repo_name,
            "path": repo_name,
            "description": description,
            "private": "true" if is_private else "false",
            "public": "0" if is_private else "1",
            "auto_init": "false",
        }
    )
    form = urllib.parse.urlencode(form_fields).encode("utf-8")
    return requester("POST", url, headers={"Accept": "application/json"}, form=form)


def create_cnb_repo(
    slug: str,
    repo_name: str,
    description: str,
    visibility: str,
    token: str,
    requester: Requester,
) -> dict[str, Any]:
    safe_slug = urllib.parse.quote(slug.strip("/"), safe="/")
    url = f"https://api.cnb.cool/{safe_slug}/-/repos"
    cnb_visibility = visibility if visibility in {"public", "private", "secret"} else "private"
    return requester(
        "POST",
        url,
        headers={
            "Accept": "application/vnd.cnb.api+json",
            "Authorization": f"Bearer {token}",
        },
        data={"name": repo_name, "description": description, "visibility": cnb_visibility},
    )


def get_remotes(project_root: Path) -> dict[str, str]:
    result = run_git(["remote", "-v"], project_root, check=False)
    remotes: dict[str, str] = {}
    if result.returncode != 0:
        return remotes
    for line in result.stdout.splitlines():
        parts = line.split()
        if len(parts) >= 2 and parts[0] not in remotes:
            remotes[parts[0]] = parts[1]
    return remotes


def current_branch(project_root: Path) -> str:
    branch = git_output(["branch", "--show-current"], project_root, check=False)
    if branch:
        return branch
    symbolic = git_output(["symbolic-ref", "--short", "HEAD"], project_root, check=False)
    return symbolic or "HEAD"


def changed_paths(project_root: Path) -> list[str]:
    output = git_output(["status", "--porcelain"], project_root, check=False)
    paths: list[str] = []
    for line in output.splitlines():
        if not line:
            continue
        path = line[3:] if len(line) > 3 else line
        if " -> " in path:
            path = path.split(" -> ", 1)[1]
        paths.append(path.strip('"'))
    return paths


def is_suspicious_secret_path(path: str) -> bool:
    name = Path(path).name.lower()
    safe_env_examples = {".env.example", ".env.sample", ".env.template", ".env.local.example"}
    if name == ".env" or (name.startswith(".env.") and name not in safe_env_examples):
        return True
    if name in {"id_rsa", "id_dsa", "id_ecdsa", "id_ed25519", ".npmrc", ".pypirc"}:
        return True
    return any(name.endswith(suffix) for suffix in (".pem", ".key", ".p12", ".pfx"))


def ensure_remote(
    project: Path,
    *,
    config_path: Path | None = None,
    remote_name: str = DEFAULT_REMOTE_NAME,
    description: str = "",
    dry_run: bool = False,
) -> dict[str, Any]:
    project = project.resolve()
    git_root = find_git_root(project)
    initialized = False
    if git_root is None:
        config, _ = load_config(project, config_path)
        branch = config.get("defaultBranch") or "main"
        if dry_run:
            git_root = project
        else:
            git_root = init_repository(project, branch)
        initialized = True

    remotes = get_remotes(git_root)
    if remote_name in remotes:
        return {
            "status": "remote_exists",
            "projectRoot": str(git_root),
            "remote": remote_name,
            "remoteUrl": remotes[remote_name],
            "initialized": initialized,
        }

    config, sources = load_config(git_root, config_path)
    repo_name = render_repo_name(config, git_root)
    provider, provider_config = validate_config(config)
    owner = provider_owner(provider, provider_config)
    planned_remote_url = construct_remote_url(provider, owner, repo_name, provider_config)

    if dry_run:
        return {
            "status": "would_create_remote",
            "projectRoot": str(git_root),
            "remote": remote_name,
            "repoName": repo_name,
            "provider": provider,
            "remoteUrl": planned_remote_url,
            "configSources": [str(path) for path in sources],
            "initialized": initialized,
        }

    repo_info = create_remote_repository(config, repo_name, description)
    run_git(["remote", "add", remote_name, repo_info.remote_url], git_root)
    return {
        "status": "remote_added",
        "projectRoot": str(git_root),
        "remote": remote_name,
        "repoName": repo_name,
        "provider": provider,
        "remoteUrl": repo_info.remote_url,
        "webUrl": repo_info.web_url,
        "remoteCreated": repo_info.created,
        "configSources": [str(path) for path in sources],
        "initialized": initialized,
    }


def staged_has_changes(project_root: Path) -> bool:
    result = run_git(["diff", "--cached", "--quiet"], project_root, check=False)
    return result.returncode != 0


def has_upstream(project_root: Path) -> bool:
    result = run_git(["rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{u}"], project_root, check=False)
    return result.returncode == 0


def generate_commit_message(paths: list[str]) -> str:
    if len(paths) == 1:
        return f"chore: update {paths[0]}"
    return f"chore: sync {len(paths)} project files"


def sync_project(
    project: Path,
    message: str | None = None,
    *,
    config_path: Path | None = None,
    ensure: bool = True,
    allow_secret_files: bool = False,
    dry_run: bool = False,
) -> dict[str, Any]:
    project = project.resolve()
    ensure_result: dict[str, Any] | None = None
    if ensure:
        ensure_result = ensure_remote(project, config_path=config_path, dry_run=dry_run)

    git_root = find_git_root(project)
    if git_root is None:
        raise ProjectGitError(f"Not a git repository: {project}")

    paths = changed_paths(git_root)
    if not paths:
        return {"status": "no_changes", "projectRoot": str(git_root), "ensureRemote": ensure_result}

    suspicious = [path for path in paths if is_suspicious_secret_path(path)]
    if suspicious and not allow_secret_files:
        raise ProjectGitError(
            "Refusing to sync suspicious secret file(s): "
            + ", ".join(suspicious)
            + ". Rename, ignore, or pass --allow-secret-files if intentional."
        )

    commit_message = message or generate_commit_message(paths)
    if dry_run:
        return {
            "status": "would_commit",
            "projectRoot": str(git_root),
            "message": commit_message,
            "paths": paths,
            "ensureRemote": ensure_result,
        }

    run_git(["add", "-A"], git_root)
    if not staged_has_changes(git_root):
        return {"status": "no_staged_changes", "projectRoot": str(git_root), "ensureRemote": ensure_result}

    run_git(["commit", "-m", commit_message], git_root)
    branch = current_branch(git_root)
    remotes = get_remotes(git_root)
    if DEFAULT_REMOTE_NAME not in remotes:
        raise ProjectGitError(f"Remote {DEFAULT_REMOTE_NAME} is required before push.")
    if has_upstream(git_root):
        run_git(["push"], git_root)
    else:
        run_git(["push", "-u", DEFAULT_REMOTE_NAME, branch], git_root)
    return {
        "status": "pushed",
        "projectRoot": str(git_root),
        "branch": branch,
        "message": commit_message,
        "paths": paths,
        "ensureRemote": ensure_result,
    }


def status_json(project: Path, *, config_path: Path | None = None) -> dict[str, Any]:
    project = project.resolve()
    git_root = find_git_root(project)
    root_for_config = git_root or project
    config, sources = load_config(root_for_config, config_path)
    remotes = get_remotes(git_root) if git_root else {}
    provider = config.get("defaultProvider")
    return {
        "projectPath": str(project),
        "projectRoot": str(git_root) if git_root else None,
        "isGitRepo": git_root is not None,
        "branch": current_branch(git_root) if git_root else None,
        "remotes": remotes,
        "hasOrigin": DEFAULT_REMOTE_NAME in remotes,
        "hasChanges": bool(changed_paths(git_root)) if git_root else None,
        "configFound": bool(sources),
        "configSources": [str(path) for path in sources],
        "defaultProvider": provider,
        "providerConfigured": bool(provider and config.get("providers", {}).get(provider)),
    }


def doctor(project: Path, *, config_path: Path | None = None) -> dict[str, Any]:
    status = status_json(project, config_path=config_path)
    problems: list[str] = []
    if not status["isGitRepo"]:
        problems.append("Project is not a Git repository yet.")
    if not status["hasOrigin"]:
        problems.append("Remote origin is not configured.")
    if not status["configFound"]:
        problems.append(f"No config found at {config_path or DEFAULT_CONFIG_PATH} or {PROJECT_CONFIG_RELATIVE}.")
    if status["defaultProvider"] and status["providerConfigured"]:
        config, _ = load_config(Path(status["projectRoot"] or project), config_path)
        try:
            provider, provider_config = validate_config(config)
            status["provider"] = provider
            status["tokenEnv"] = provider_config.get("tokenEnv")
            status["tokenPresent"] = True
        except ProjectGitError as exc:
            problems.append(str(exc))
            status["tokenPresent"] = False
    status["problems"] = problems
    status["ok"] = not problems
    return status


def print_json(data: dict[str, Any]) -> None:
    print(json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Ensure projects are managed with Git remotes and pushed.")
    parser.add_argument("--project", default=".", help="Project directory. Defaults to current directory.")
    parser.add_argument("--config", default=str(DEFAULT_CONFIG_PATH), help="Global config JSON path.")
    subparsers = parser.add_subparsers(dest="command", required=True)

    subparsers.add_parser("status-json", help="Print machine-readable project Git status.")
    subparsers.add_parser("doctor", help="Print checks for git/config/token/remote readiness.")

    ensure_parser = subparsers.add_parser("ensure-remote", help="Initialize Git and add origin if missing.")
    ensure_parser.add_argument("--remote", default=DEFAULT_REMOTE_NAME, help="Remote name to ensure.")
    ensure_parser.add_argument("--description", default="", help="Remote repository description.")
    ensure_parser.add_argument("--dry-run", action="store_true", help="Report actions without changing state.")

    sync_parser = subparsers.add_parser("sync", help="Commit safe changes and push to origin.")
    sync_parser.add_argument("-m", "--message", help="Commit message. Generated if omitted.")
    sync_parser.add_argument("--no-ensure-remote", action="store_true", help="Do not create/add remote first.")
    sync_parser.add_argument("--allow-secret-files", action="store_true", help="Allow changed files like .env or *.pem.")
    sync_parser.add_argument("--dry-run", action="store_true", help="Report actions without changing state.")

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    project = Path(args.project).expanduser()
    config_path = Path(args.config).expanduser()
    try:
        if args.command == "status-json":
            print_json(status_json(project, config_path=config_path))
        elif args.command == "doctor":
            print_json(doctor(project, config_path=config_path))
        elif args.command == "ensure-remote":
            print_json(
                ensure_remote(
                    project,
                    config_path=config_path,
                    remote_name=args.remote,
                    description=args.description,
                    dry_run=args.dry_run,
                )
            )
        elif args.command == "sync":
            print_json(
                sync_project(
                    project,
                    args.message,
                    config_path=config_path,
                    ensure=not args.no_ensure_remote,
                    allow_secret_files=args.allow_secret_files,
                    dry_run=args.dry_run,
                )
            )
        else:
            parser.error(f"unknown command {args.command}")
    except ProjectGitError as exc:
        print(f"project_git.py: {exc}", file=sys.stderr)
        return exc.exit_code
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
