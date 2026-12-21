import os
import tempfile
import unittest

import doctor


class DoctorTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.envfile = os.path.join(self.tmp.name, "settings.env")
        self.cfg = os.path.join(self.tmp.name, "config.toml")

    def results(self, root=False):
        return doctor.check(self.envfile, self.cfg, environ={"HOMEBIRD_HOME": self.tmp.name}, is_root=root)

    def write(self, path, text, mode=0o600):
        with open(path, "w") as fh:
            fh.write(text)
        os.chmod(path, mode)

    def test_loose_permissions_fail(self):
        self.write(self.envfile, "HOMEBIRD_ALLOWED_USERS=1\n", 0o644)
        if os.name == "nt":
            self.assertTrue(any(l == "WARN" and "Windows" in m for l, m in self.results()))
        else:
            self.assertTrue(any(l == "FAIL" and "chmod 600" in m for l, m in self.results()))

    def test_good_setup_has_no_fail(self):
        self.write(self.envfile, "HOMEBIRD_TELEGRAM_TOKEN=x\nHOMEBIRD_ALLOWED_USERS=1\n")
        self.assertFalse(any(l == "FAIL" for l, _ in self.results()))

    def test_empty_allowlist_warns(self):
        self.write(self.envfile, "HOMEBIRD_ALLOWED_USERS=\n")
        self.assertTrue(any(l == "WARN" and "nobody" in m for l, m in self.results()))

    def test_root_fails(self):
        self.write(self.envfile, "HOMEBIRD_ALLOWED_USERS=1\n")
        self.assertTrue(any(l == "FAIL" and "root" in m for l, m in self.results(root=True)))

    def test_secret_in_config_fails_and_is_not_printed(self):
        fake = "123456789:" + "A" * 35
        self.write(self.envfile, "HOMEBIRD_ALLOWED_USERS=1\n")
        self.write(self.cfg, f'note = "{fake}"\n')
        res = self.results()
        self.assertTrue(any(l == "FAIL" and "secret" in m for l, m in res))
        self.assertFalse(any(fake in m for _, m in res))

    def test_remote_ollama_warns(self):
        self.write(self.envfile, "HOMEBIRD_ALLOWED_USERS=1\n")
        self.write(self.cfg, '[providers.ollama]\nhost = "http://example.org:11434"\n')
        self.assertTrue(any(l == "WARN" and "not local" in m for l, m in self.results()))

    def test_env_allow_with_secret_variable_fails(self):
        self.write(self.envfile, "HOMEBIRD_ALLOWED_USERS=1\n")
        self.write(self.cfg, '[providers.claude_cli]\nenv_allow = ["PATH", "DB_PASSWORD"]\n')
        self.assertTrue(any(l == "FAIL" for l, _ in self.results()))


if __name__ == "__main__":
    unittest.main()
