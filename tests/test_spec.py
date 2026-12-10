import unittest

from browsers import spec


class CleanSpec(unittest.TestCase):
    def test_browser_defaults(self):
        s = spec.clean({"name": "social"})
        self.assertEqual(s["kind"], "browser")
        self.assertEqual(s["memory"], "3Gi")
        self.assertFalse(s["shell"])
        self.assertTrue(s["persistent"])

    def test_desktop_defaults(self):
        s = spec.clean({"name": "dev", "kind": "desktop", "packages": "git, curl"})
        self.assertEqual(s["memory"], "6Gi")
        self.assertTrue(s["shell"])
        self.assertEqual(s["packages"], "git curl")

    def test_desktop_drops_browser_only_fields(self):
        s = spec.clean({"name": "dev", "kind": "desktop", "start_url": "https://x.y", "chrome_flags": "--a"})
        self.assertEqual((s["start_url"], s["chrome_flags"]), ("", ""))

    def test_rejects_bad_input(self):
        bad = [{"name": "x"}, {"name": "Bad_Name"},
               {"name": "abc", "start_url": "javascript:alert(1)"},
               {"name": "abc", "chrome_flags": "--a; rm -rf /"},
               {"name": "abc", "memory": "lots"},
               {"name": "abc", "node": "a b"},
               {"name": "abc", "kind": "desktop", "packages": "git; rm -rf /"},
               {"name": "abc", "kind": "desktop", "packages": "$(x)"}]
        for raw in bad:
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                spec.clean(raw)


if __name__ == "__main__":
    unittest.main()
