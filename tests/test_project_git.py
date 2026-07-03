import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from urllib.parse import parse_qs


SKILL_ROOT = Path(__file__).resolve().parents[1]
MODULE_PATH = SKILL_ROOT / "scripts" / "project_git.py"


def load_module():
    spec = importlib.util.spec_from_file_location("project_git", MODULE_PATH)
    module = importlib.util.module_from_spec(spec)
    sys.modules["project_git"] = module
    spec.loader.exec_module(module)
    return module


class FakeRequester:
    def __init__(self, response):
        self.response = response
        self.calls = []

    def __call__(self, method, url, *, headers=None, data=None, form=None):
        self.calls.append(
            {
                "method": method,
                "url": url,
                "headers": headers or {},
                "data": data,
                "form": form,
            }
        )
        return self.response


class ProjectGitUnitTests(unittest.TestCase):
    def setUp(self):
        self.pg = load_module()

    def test_slugifies_project_names_and_renders_template(self):
        self.assertEqual(self.pg.slugify_project_name("My Cool_Project!!"), "my-cool-project")
        cfg = {"repoNameTemplate": "codex-{project_slug}"}
        self.assertEqual(self.pg.render_repo_name(cfg, Path("/tmp/My Cool_Project!!")), "codex-my-cool-project")

    def test_merges_global_and_project_config(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            global_cfg = root / "global.json"
            project_cfg = root / ".codex" / "project-git.json"
            project_cfg.parent.mkdir()
            global_cfg.write_text(
                json.dumps(
                    {
                        "defaultProvider": "github",
                        "defaultVisibility": "private",
                        "providers": {
                            "github": {"owner": "global-owner", "tokenEnv": "GITHUB_TOKEN"},
                            "gitee": {"namespace": "global-ns", "tokenEnv": "GITEE_TOKEN"},
                        },
                    }
                )
            )
            project_cfg.write_text(
                json.dumps(
                    {
                        "defaultProvider": "gitee",
                        "providers": {"gitee": {"namespace": "project-ns"}},
                    }
                )
            )

            cfg, sources = self.pg.load_config(root, global_cfg)

            self.assertEqual(cfg["defaultProvider"], "gitee")
            self.assertEqual(cfg["providers"]["github"]["owner"], "global-owner")
            self.assertEqual(cfg["providers"]["gitee"]["namespace"], "project-ns")
            self.assertEqual(cfg["providers"]["gitee"]["tokenEnv"], "GITEE_TOKEN")
            self.assertEqual([s.name for s in sources], ["global.json", "project-git.json"])

    def test_github_create_repo_request_for_user_owner(self):
        requester = FakeRequester({"html_url": "https://github.com/acme/demo"})
        os.environ["TEST_GITHUB_TOKEN"] = "gh-token"
        try:
            info = self.pg.create_remote_repository(
                {
                    "defaultProvider": "github",
                    "defaultVisibility": "private",
                    "providers": {
                        "github": {
                            "owner": "acme",
                            "ownerType": "user",
                            "tokenEnv": "TEST_GITHUB_TOKEN",
                        }
                    },
                },
                "demo",
                "Created by tests",
                requester=requester,
            )
        finally:
            os.environ.pop("TEST_GITHUB_TOKEN", None)

        self.assertEqual(info.remote_url, "https://github.com/acme/demo.git")
        call = requester.calls[0]
        self.assertEqual(call["method"], "POST")
        self.assertEqual(call["url"], "https://api.github.com/user/repos")
        self.assertEqual(call["headers"]["Authorization"], "Bearer gh-token")
        self.assertEqual(call["data"]["name"], "demo")
        self.assertTrue(call["data"]["private"])

    def test_gitee_create_repo_request_for_org_namespace(self):
        requester = FakeRequester({"html_url": "https://gitee.com/acme/demo"})
        os.environ["TEST_GITEE_TOKEN"] = "gt-token"
        try:
            info = self.pg.create_remote_repository(
                {
                    "defaultProvider": "gitee",
                    "defaultVisibility": "private",
                    "providers": {
                        "gitee": {
                            "namespace": "acme",
                            "ownerType": "org",
                            "tokenEnv": "TEST_GITEE_TOKEN",
                        }
                    },
                },
                "demo",
                "Created by tests",
                requester=requester,
            )
        finally:
            os.environ.pop("TEST_GITEE_TOKEN", None)

        self.assertEqual(info.remote_url, "https://gitee.com/acme/demo.git")
        call = requester.calls[0]
        self.assertEqual(call["url"], "https://gitee.com/api/v5/orgs/acme/repos")
        form = parse_qs(call["form"].decode())
        self.assertEqual(form["access_token"], ["gt-token"])
        self.assertEqual(form["name"], ["demo"])
        self.assertEqual(form["private"], ["true"])
        self.assertEqual(form["public"], ["0"])

    def test_cnb_create_repo_request(self):
        requester = FakeRequester({"web_url": "https://cnb.cool/acme/demo"})
        os.environ["TEST_CNB_TOKEN"] = "cnb-token"
        try:
            info = self.pg.create_remote_repository(
                {
                    "defaultProvider": "cnb",
                    "defaultVisibility": "private",
                    "providers": {
                        "cnb": {"slug": "acme", "tokenEnv": "TEST_CNB_TOKEN"}
                    },
                },
                "demo",
                "Created by tests",
                requester=requester,
            )
        finally:
            os.environ.pop("TEST_CNB_TOKEN", None)

        self.assertEqual(info.remote_url, "https://cnb.cool/acme/demo.git")
        call = requester.calls[0]
        self.assertEqual(call["url"], "https://api.cnb.cool/acme/-/repos")
        self.assertEqual(call["headers"]["Authorization"], "Bearer cnb-token")
        self.assertEqual(call["data"]["visibility"], "private")
        self.assertEqual(call["data"]["name"], "demo")


class ProjectGitIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.pg = load_module()
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "project"
        self.remote = Path(self.tmp.name) / "remote.git"
        self.root.mkdir()
        subprocess.run(["git", "init", "--bare", str(self.remote)], check=True, stdout=subprocess.PIPE)
        subprocess.run(["git", "init", "-b", "main"], cwd=self.root, check=True, stdout=subprocess.PIPE)
        subprocess.run(["git", "remote", "add", "origin", str(self.remote)], cwd=self.root, check=True)
        subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=self.root, check=True)
        subprocess.run(["git", "config", "user.name", "Test User"], cwd=self.root, check=True)

    def tearDown(self):
        self.tmp.cleanup()

    def test_sync_commits_and_pushes_then_noops_without_changes(self):
        (self.root / "README.md").write_text("# Demo\n")

        first = self.pg.sync_project(self.root, "test: initial sync", ensure=False)
        second = self.pg.sync_project(self.root, "test: second sync", ensure=False)

        self.assertEqual(first["status"], "pushed")
        self.assertEqual(second["status"], "no_changes")
        local_count = subprocess.check_output(
            ["git", "rev-list", "--count", "HEAD"], cwd=self.root, text=True
        ).strip()
        remote_count = subprocess.check_output(
            ["git", "rev-list", "--count", "main"], cwd=self.remote, text=True
        ).strip()
        self.assertEqual(local_count, "1")
        self.assertEqual(remote_count, "1")

    def test_sync_stops_when_suspicious_secret_file_is_changed(self):
        (self.root / ".env").write_text("TOKEN=secret\n")

        with self.assertRaisesRegex(self.pg.ProjectGitError, "suspicious secret"):
            self.pg.sync_project(self.root, "test: should stop", ensure=False)

        status = subprocess.check_output(["git", "status", "--porcelain"], cwd=self.root, text=True)
        self.assertIn(".env", status)

    def test_ensure_remote_initializes_git_and_adds_origin_when_missing(self):
        fresh = Path(self.tmp.name) / "fresh-project"
        fresh.mkdir()
        cfg = Path(self.tmp.name) / "config.json"
        cfg.write_text(
            json.dumps(
                {
                    "defaultProvider": "github",
                    "defaultVisibility": "private",
                    "defaultBranch": "main",
                    "providers": {
                        "github": {"owner": "acme", "tokenEnv": "TEST_GITHUB_TOKEN"}
                    },
                }
            )
        )
        os.environ["TEST_GITHUB_TOKEN"] = "token"
        original_create = self.pg.create_remote_repository

        def fake_create_remote_repository(config, repo_name, description=""):
            return self.pg.RepoInfo(
                provider="github",
                repo_name=repo_name,
                owner="acme",
                remote_url=str(self.remote),
                web_url="https://github.com/acme/fresh-project",
            )

        self.pg.create_remote_repository = fake_create_remote_repository
        try:
            result = self.pg.ensure_remote(fresh, config_path=cfg)
        finally:
            self.pg.create_remote_repository = original_create
            os.environ.pop("TEST_GITHUB_TOKEN", None)

        self.assertEqual(result["status"], "remote_added")
        self.assertTrue(result["initialized"])
        self.assertTrue((fresh / ".git").exists())
        origin = subprocess.check_output(
            ["git", "remote", "get-url", "origin"], cwd=fresh, text=True
        ).strip()
        self.assertEqual(origin, str(self.remote))


if __name__ == "__main__":
    unittest.main()
