"""Tests for git-digest. Each test builds throwaway git repositories."""

from __future__ import annotations

import importlib.machinery
import importlib.util
import io
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "git-digest"
loader = importlib.machinery.SourceFileLoader("git_digest", str(SCRIPT))
spec = importlib.util.spec_from_file_location("git_digest", SCRIPT, loader=loader)
assert spec is not None and spec.loader is not None
gd = importlib.util.module_from_spec(spec)
sys.modules["git_digest"] = gd
spec.loader.exec_module(gd)

BASE_ENV = {
    **os.environ,
    "GIT_CONFIG_NOSYSTEM": "1",
    "GIT_AUTHOR_NAME": "Alice",
    "GIT_AUTHOR_EMAIL": "alice@example.com",
    "GIT_COMMITTER_NAME": "Alice",
    "GIT_COMMITTER_EMAIL": "alice@example.com",
    "GIT_AUTHOR_DATE": "2026-03-01T12:00:00 +0000",
    "GIT_COMMITTER_DATE": "2026-03-01T12:00:00 +0000",
}


def git(repo: str, *args: str, date: str | None = None,
        author: str | None = None) -> str:
    env = dict(BASE_ENV)
    if date:
        env["GIT_AUTHOR_DATE"] = date
        env["GIT_COMMITTER_DATE"] = date
    if author:
        env["GIT_AUTHOR_NAME"] = author
        env["GIT_COMMITTER_NAME"] = author
    proc = subprocess.run(
        ["git", "-C", repo, *args],
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    return proc.stdout


def make_repo(path: Path) -> str:
    path.mkdir(parents=True)
    git(str(path), "init", "-q")
    return str(path)


def commit(path: str, filename: str, content: str, message: str,
           date: str | None = None, author: str | None = None) -> str:
    (Path(path) / filename).write_text(content)
    git(path, "add", filename, date=date, author=author)
    git(path, "commit", "-q", "-m", message, date=date, author=author)
    return git(path, "rev-parse", "HEAD").strip()


class GitDigestTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def run_main(self, *argv: str) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = gd.main(list(argv))
        return code, out.getvalue(), err.getvalue()

    def test_find_repos_depth_and_skips(self) -> None:
        make_repo(self.root / "alpha")
        make_repo(self.root / "nested" / "beta")
        make_repo(self.root / "nested" / "deep" / "gamma")
        make_repo(self.root / "node_modules" / "ignored")
        make_repo(self.root / ".hidden")
        # A .git file (as used by worktrees / submodules) is also detected.
        wt = self.root / "worktree"
        wt.mkdir()
        (wt / ".git").write_text("gitdir: /somewhere/.git/worktrees/worktree\n")

        found = dict(gd.find_repos(str(self.root), max_depth=3))
        self.assertEqual(set(found), {"alpha", "beta", "gamma", "worktree"})
        shallow = dict(gd.find_repos(str(self.root), max_depth=0))
        self.assertEqual(set(shallow), {"alpha", "worktree"})
        skipped = dict(gd.find_repos(str(self.root), max_depth=3, extra_skip=["nested"]))
        self.assertEqual(set(skipped), {"alpha", "worktree"})

    def test_does_not_descend_into_repos(self) -> None:
        outer = make_repo(self.root / "outer")
        inner = make_repo(self.root / "outer" / "inner")
        commit(outer, "a.txt", "a\n", "outer commit")
        commit(inner, "b.txt", "b\n", "inner commit")
        found = dict(gd.find_repos(str(self.root), max_depth=5))
        self.assertEqual(set(found), {"outer"})

    def test_text_digest_with_stats(self) -> None:
        a = make_repo(self.root / "alpha")
        b = make_repo(self.root / "beta")
        commit(a, "f.txt", "one\ntwo\n", "initial", date="2026-03-01T12:00:00 +0000")
        commit(a, "f.txt", "one\nthree\nfour\n", "edit", date="2026-03-05T12:00:00 +0000")
        commit(b, "g.txt", "hello\n", "beta commit", date="2026-03-04T12:00:00 +0000")

        code, out, _ = self.run_main(
            str(self.root), "--since=all", "--stats",
        )
        self.assertEqual(code, 0)
        self.assertIn("alpha  [+4/-1]", out)
        self.assertIn("beta  [+1/-0]", out)
        self.assertIn("Total: 3 commits across 2 repositories, +5/-1", out)
        self.assertIn("2026-03-05", out)
        self.assertIn("edit  (+2/-1)", out)

    def test_binary_file_stats_do_not_crash(self) -> None:
        a = make_repo(self.root / "alpha")
        (Path(a) / "img.bin").write_bytes(b"\x00\x01\x02")
        git(a, "add", "img.bin")
        git(a, "commit", "-q", "-m", "add binary")
        args = gd.parse_args([str(self.root), "--since=all", "--stats"])
        revs = gd.log_revs(args)
        digest = gd.digest_repo("alpha", a, args, revs)
        self.assertEqual(len(digest.commits), 1)
        self.assertEqual((digest.commits[0].additions, digest.commits[0].deletions), (0, 0))

    def test_since_and_author_filters(self) -> None:
        a = make_repo(self.root / "alpha")
        commit(a, "a", "1\n", "alice old", date="2026-01-01T12:00:00 +0000", author="Alice")
        commit(a, "b", "2\n", "alice new", date="2026-03-05T12:00:00 +0000", author="Alice")
        commit(a, "c", "3\n", "bob new", date="2026-03-06T12:00:00 +0000", author="Bob")

        args = gd.parse_args([str(self.root), "--since=2026-03-01", "--author=Alice"])
        digest = gd.digest_repo("alpha", a, args, gd.log_revs(args))
        self.assertEqual([c.subject for c in digest.commits], ["alice new"])

    def test_group_by_day_and_markdown(self) -> None:
        a = make_repo(self.root / "alpha")
        commit(a, "a", "1\n", "first", date="2026-03-01T12:00:00 +0000")
        commit(a, "b", "2\n", "second", date="2026-03-02T12:00:00 +0000")
        code, out, _ = self.run_main(
            str(self.root), "--since=all", "--group=day", "--format=markdown",
        )
        self.assertEqual(code, 0)
        self.assertIn("# Git Digest", out)
        self.assertLess(out.index("## 2026-03-02"), out.index("## 2026-03-01"))
        self.assertIn("- `alpha` second (Alice)", out)

    def test_merge_commits(self) -> None:
        a = make_repo(self.root / "alpha")
        commit(a, "base", "base\n", "base", date="2026-03-01T12:00:00 +0000")
        git(a, "checkout", "-q", "-b", "feature")
        commit(a, "feat", "feat\n", "feature work", date="2026-03-02T12:00:00 +0000")
        git(a, "checkout", "-q", "HEAD~1")
        git(a, "merge", "-q", "--no-ff", "feature", "-m", "merge feature",
            date="2026-03-03T12:00:00 +0000")

        args = gd.parse_args([str(self.root), "--since=all"])
        revs = gd.log_revs(args)
        without = gd.digest_repo("alpha", a, args, revs)
        self.assertNotIn("merge feature", [c.subject for c in without.commits])
        args = gd.parse_args([str(self.root), "--since=all", "--merges"])
        with_merges = gd.digest_repo("alpha", a, args, gd.log_revs(args))
        self.assertIn("merge feature", [c.subject for c in with_merges.commits])

    def test_dirty_flag(self) -> None:
        a = make_repo(self.root / "alpha")
        commit(a, "a", "1\n", "initial")
        args = gd.parse_args([str(self.root), "--since=all", "--dirty"])
        clean = gd.digest_repo("alpha", a, args, gd.log_revs(args))
        self.assertFalse(clean.dirty)
        (Path(a) / "a").write_text("changed\n")
        dirty = gd.digest_repo("alpha", a, args, gd.log_revs(args))
        self.assertTrue(dirty.dirty)
        out = gd.render_text(str(self.root), [dirty], args)
        self.assertIn("(uncommitted changes)", out)

    def test_max_commits(self) -> None:
        a = make_repo(self.root / "alpha")
        commit(a, "a", "1\n", "first")
        commit(a, "b", "2\n", "second")
        commit(a, "c", "3\n", "third")
        args = gd.parse_args([str(self.root), "--since=all", "--max-commits=2", "--stats"])
        digest = gd.digest_repo("alpha", a, args, gd.log_revs(args))
        self.assertEqual(len(digest.commits), 2)
        self.assertEqual(digest.commits[0].subject, "third")

    def test_timeout_reports_error_without_aborting(self) -> None:
        a = make_repo(self.root / "alpha")
        commit(a, "a", "1\n", "first")
        with self.assertRaises(gd.GitError) as caught:
            gd.run_git(a, "log", timeout=0.000001)
        self.assertIn("timed out", str(caught.exception))

    def test_branch_and_all_branches(self) -> None:
        a = make_repo(self.root / "alpha")
        base_branch = git(a, "branch", "--show-current").strip()
        commit(a, "a", "1\n", "on main")
        git(a, "branch", "other")
        git(a, "checkout", "-q", "other")
        commit(a, "b", "2\n", "on other")

        args = gd.parse_args([str(self.root), "--since=all"])
        revs = gd.log_revs(args)
        self.assertEqual([c.subject for c in gd.digest_repo("alpha", a, args, revs).commits],
                         ["on other", "on main"])

        args_all = gd.parse_args([str(self.root), "--since=all", "--all-branches"])
        subjects = [c.subject for c in gd.digest_repo("alpha", a, args_all,
                                                      gd.log_revs(args_all)).commits]
        self.assertEqual(set(subjects), {"on main", "on other"})

        args_base = gd.parse_args([str(self.root), "--since=all",
                                   f"--branch={base_branch}"])
        self.assertEqual([c.subject for c in gd.digest_repo("alpha", a, args_base,
                                                            gd.log_revs(args_base)).commits],
                         ["on main"])

    def test_exit_codes(self) -> None:
        self.assertEqual(self.run_main(str(self.root / "missing"))[0], 2)
        self.assertEqual(self.run_main(str(self.root))[0], 1)
        make_repo(self.root / "alpha")
        self.assertEqual(self.run_main(str(self.root), "--since=all")[0], 0)


if __name__ == "__main__":
    unittest.main()
