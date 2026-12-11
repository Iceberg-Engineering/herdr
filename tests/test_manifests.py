import json
import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def load(*parts):
    with open(os.path.join(ROOT, *parts), encoding="utf-8") as f:
        return json.load(f)


class ManifestTests(unittest.TestCase):
    def test_versions_match(self):
        copilot = load("plugin", "plugin.json")["version"]
        cm = load("plugin", ".claude-plugin", "plugin.json")
        self.assertEqual(cm["name"], "teams")
        claude = cm["version"]
        versions = {"copilot": copilot, "claude": claude}
        for p in load(".claude-plugin", "marketplace.json")["plugins"]:
            if p.get("name") == "teams" and "version" in p:
                versions["marketplace"] = p["version"]
        with open(os.path.join(ROOT, "plugin", "base", "CHANGELOG.md"), encoding="utf-8") as f:
            m = re.search(r"^## (\S+)", f.read(), re.M)
        self.assertIsNotNone(m)
        versions["changelog"] = m.group(1)
        self.assertEqual(len(set(versions.values())), 1, versions)

    def test_copilot_manifest_paths_exist(self):
        m = load("plugin", "plugin.json")
        self.assertNotIn("$schema", m)
        self.assertEqual(m["name"], "teams")
        for key in ("skills", "hooks"):
            paths = m[key] if isinstance(m[key], list) else [m[key]]
            for p in paths:
                self.assertTrue(os.path.exists(os.path.join(ROOT, "plugin", p)), (key, p))


if __name__ == "__main__":
    unittest.main()
