import json
import unittest

from browsers import spec, templates

TOOLS = "ghcr.io/example/browsers:1.2.3"


def containers(objs):
    return {c["name"]: c for c in objs["deploy"]["spec"]["template"]["spec"]["containers"]}


class Browser(unittest.TestCase):
    def setUp(self):
        self.objs = templates.build(spec.clean({"name": "social", "start_url": "https://a.b"}), TOOLS)

    def test_objects(self):
        self.assertEqual(sorted(self.objs), ["deploy", "pvc", "route", "svc"])
        self.assertEqual(self.objs["deploy"]["metadata"]["name"], "b-social")
        self.assertEqual(self.objs["pvc"]["metadata"]["name"], "b-social-profile")

    def test_helpers_use_tools_image_and_no_configmap(self):
        c = containers(self.objs)
        self.assertEqual(c["mcp"]["image"], TOOLS)
        self.assertEqual(c["mcp"]["command"][0], "playwright-mcp")
        self.assertEqual(c["files"]["command"], ["python3", "-m", "browsers.files"])
        vols = [v["name"] for v in self.objs["deploy"]["spec"]["template"]["spec"]["volumes"]]
        self.assertNotIn("code", vols)

    def test_chrome_flags(self):
        cli = {e["name"]: e["value"] for e in containers(self.objs)["browser"]["env"]}["CHROME_CLI"]
        self.assertIn("--remote-debugging-port=9222", cli)
        self.assertTrue(cli.endswith("https://a.b"))

    def test_chromium_quits_cleanly(self):
        c = containers(self.objs)["browser"]
        cmd = c["lifecycle"]["preStop"]["exec"]["command"]
        self.assertIn("pkill -TERM -o -f", cmd[2])
        self.assertEqual(c["livenessProbe"]["exec"]["command"][:2], ["pgrep", "-f"])
        self.assertGreaterEqual(self.objs["deploy"]["spec"]["template"]["spec"]["terminationGracePeriodSeconds"], 30)

    def test_recovers_and_reports_chromium(self):
        pod = self.objs["deploy"]["spec"]["template"]["spec"]
        [init] = pod["initContainers"]
        self.assertIn("/config/profile/SingletonLock", init["command"][2])
        self.assertEqual(init["image"], TOOLS)
        self.assertIn("9222", " ".join(containers(self.objs)["mcp"]["readinessProbe"]["exec"]["command"]))
        mounts = {m["mountPath"] for m in containers(self.objs)["browser"]["volumeMounts"]}
        self.assertIn("/etc/chromium/policies/managed", mounts)
        self.assertIn({"name": "policies", "configMap": {"name": "browser-policies", "optional": True}},
                      pod["volumes"])

    def test_route(self):
        routes = self.objs["route"]["spec"]["routes"]
        self.assertEqual(routes[0]["match"], "Host(`b-social.in.neovara.uk`) && PathPrefix(`/mcp`)")


class Desktop(unittest.TestCase):
    def setUp(self):
        self.spec = spec.clean({"name": "dev", "kind": "desktop", "packages": "git curl"})
        self.objs = templates.build(self.spec, TOOLS)

    def test_objects(self):
        self.assertEqual(self.objs["deploy"]["metadata"]["name"], "d-dev")
        self.assertEqual(self.objs["pvc"]["metadata"]["name"], "d-dev-home")
        self.assertEqual(self.objs["pvc"]["spec"]["resources"]["requests"]["storage"], "20Gi")

    def test_desktop_env(self):
        env = {e["name"]: e["value"] for e in containers(self.objs)["desktop"]["env"]}
        self.assertEqual(env["PELORUS"], "true")
        self.assertEqual(env["SELKIES_COMMAND_ENABLED"], "true")
        self.assertEqual(env["INSTALL_PACKAGES"], "git|curl")

    def test_mcp_bridge(self):
        self.assertEqual(containers(self.objs)["mcp"]["command"], ["python3", "-m", "browsers.desktop_mcp"])

    def test_no_shell(self):
        objs = templates.build(spec.clean({"name": "dev", "kind": "desktop", "shell": False}), TOOLS)
        env = {e["name"] for e in containers(objs)["desktop"]["env"]}
        self.assertNotIn("SELKIES_COMMAND_ENABLED", env)


class Hash(unittest.TestCase):
    def test_hash_tracks_image_and_spec(self):
        s = spec.clean({"name": "abc"})
        h = lambda sp, img: templates.build(sp, img)["deploy"]["metadata"]["annotations"][templates.HASH_ANNOTATION]
        self.assertEqual(h(s, TOOLS), h(s, TOOLS))
        self.assertNotEqual(h(s, TOOLS), h(s, TOOLS + "x"))
        self.assertNotEqual(h(s, TOOLS), h({**s, "memory": "2Gi"}, TOOLS))

    def test_old_spec_without_kind_is_a_browser(self):
        old = json.loads(json.dumps(spec.clean({"name": "abc"})))
        old.pop("kind")
        self.assertEqual(templates.build(old, TOOLS)["deploy"]["metadata"]["name"], "b-abc")


if __name__ == "__main__":
    unittest.main()
