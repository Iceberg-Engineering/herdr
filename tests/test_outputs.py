import unittest

from teams.outputs import extract


def bash(command, stdout="", stderr=""):
    return extract("Bash", {"command": command}, {"stdout": stdout, "stderr": stderr})


class ExtractTests(unittest.TestCase):
    def test_pr_from_gh_pr_create(self):
        out = bash('gh pr create --title "x" --body "y"',
                   "https://github.com/Iceberg-Engineering/wow_addons/pull/210\n")
        self.assertEqual(out, [{"kind": "pr", "key": "github.com/Iceberg-Engineering/wow_addons/pull/210",
                                "label": "wow_addons #210",
                                "url": "https://github.com/Iceberg-Engineering/wow_addons/pull/210"}])

    def test_pr_url_from_other_commands_is_not_output(self):
        self.assertEqual(bash("gh pr view 210", "https://github.com/o/r/pull/210"), [])
        self.assertEqual(bash("git push -u origin x", "remote: https://github.com/o/r/pull/new/x"), [])

    def test_branch_from_push_of_new_branch(self):
        err = ("To github.com:Iceberg-Engineering/wclogs_analyzer.git\n"
               " * [new branch]      test/local-checks -> test/local-checks\n"
               "branch 'test/local-checks' set up to track 'origin/test/local-checks'.\n")
        self.assertEqual(bash("git push -q -u origin test/local-checks", stderr=err), [
            {"kind": "branch", "key": "github.com/Iceberg-Engineering/wclogs_analyzer:test/local-checks",
             "label": "test/local-checks",
             "url": "https://github.com/Iceberg-Engineering/wclogs_analyzer/tree/test/local-checks"}])

    def test_branch_push_over_https_and_without_known_host(self):
        err = "To https://github.com/o/r.git\n * [new branch]      feat/a -> feat/a\n"
        self.assertEqual(bash("git push origin feat/a", stderr=err)[0]["url"], "https://github.com/o/r/tree/feat/a")
        err = "To /srv/git/r.git\n * [new branch]      feat/a -> feat/a\n"
        self.assertEqual(bash("git push origin feat/a", stderr=err),
                         [{"kind": "branch", "key": "/srv/git/r.git:feat/a", "label": "feat/a", "url": None}])

    def test_commit(self):
        out = bash('git commit -q -m "fix: x"', "[feat/strip-output 1a2b3c4] fix: the strip lists output\n"
                   " 2 files changed, 3 insertions(+)\n")
        self.assertEqual(out, [{"kind": "commit", "key": "1a2b3c4", "label": "1a2b3c4 fix: the strip lists output",
                                "url": None}])
        root = bash("git commit -m init", "[main (root-commit) 9f8e7d6] init\n")
        self.assertEqual(root[0]["label"], "9f8e7d6 init")

    def test_commit_amend_and_chained_commands(self):
        out = bash("git add a && git commit --amend --no-edit && git push -u origin b",
                   "[b 0011223] feat: a\n Date: Sat\n",
                   "To github.com:o/r.git\n * [new branch]      b -> b\n")
        self.assertEqual([o["kind"] for o in out], ["commit", "branch"])

    def test_no_commit_from_other_output(self):
        self.assertEqual(bash("git log --oneline -1", "[x 1234567] looks like a commit\n"), [])

    def test_published_artifact(self):
        resp = [{"type": "text", "text": '{"slug": "u", "version": "v2", "url": "https://claude.ai/artifact/AbC123"}'}]
        out = extract("mcp__claude-artifacts__publish_version", {"title": "Raid recap", "content": "<html>"}, resp)
        self.assertEqual(out, [{"kind": "page", "key": "https://claude.ai/artifact/AbC123", "label": "Raid recap",
                                "url": "https://claude.ai/artifact/AbC123"}])

    def test_edited_artifact_without_title_uses_the_url(self):
        out = extract("mcp__claude-artifacts__edit_version", {"slug": "u"},
                      {"content": [{"text": "published https://claude.ai/artifact/XyZ."}]})
        self.assertEqual(out[0]["label"], "https://claude.ai/artifact/XyZ")

    def test_doc(self):
        out = extract("mcp__claude_ai_Claude_Docs__batch", {"container": {"create": {"name": "Plan"}}},
                      {"content": [{"text": "created https://claude.ai/doc/k1"}]})
        self.assertEqual(out[0]["kind"], "page")
        self.assertEqual(out[0]["label"], "Plan")

    def test_reading_a_page_is_not_output(self):
        self.assertEqual(extract("mcp__claude-artifacts__read_artifact", {"slug": "u"},
                                 {"text": "https://claude.ai/artifact/AbC123"}), [])

    def test_copilot_bash_and_junk(self):
        self.assertEqual(len(extract("bash", {"command": "gh pr create"},
                                     {"textResultForLlm": "https://github.com/o/r/pull/3"})), 1)
        for args in ((None, None, None), ("Bash", "x", 3), ("Bash", {"command": 5}, {}), ("", {}, [])):
            self.assertEqual(extract(*args), [])

    def test_ssh_remote_and_global_options(self):
        err = "To ssh://github.com/o/r.git\n * [new branch]      b -> b\n"
        self.assertEqual(bash("git -c x=y push origin b", stderr=err)[0]["url"], "https://github.com/o/r/tree/b")
        self.assertEqual(len(bash("gh -R o/r pr create -t x", "https://github.com/o/r/pull/4\n")), 1)
        self.assertEqual(len(bash("gh --repo o/r pr create", "https://github.com/o/r/pull/4\n")), 1)
        self.assertEqual(bash("gh pr list; echo pr create", "https://github.com/o/r/pull/4\n"), [])
        out = bash("git -C /x commit -m m", "[detached HEAD 6eaf886] fix: on a detached head\n")
        self.assertEqual(out[0]["label"], "6eaf886 fix: on a detached head")

    def test_copilot_page_tool_name(self):
        out = extract("claude-artifacts-publish_version", {"title": "T"},
                      {"textResultForLlm": "https://claude.ai/artifact/Q1"})
        self.assertEqual(out[0]["label"], "T")

    def test_labels_are_bounded(self):
        out = bash("git commit -m x", "[b abcdef0] " + "x" * 500 + "\n")
        self.assertLessEqual(len(out[0]["label"]), 120)


if __name__ == "__main__":
    unittest.main()
