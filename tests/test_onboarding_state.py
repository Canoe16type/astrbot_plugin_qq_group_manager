import tempfile
import unittest
from pathlib import Path

from qgm.features.status import onboarding


class _Host:
    def __init__(self, root):
        self.root = Path(root)

    def _plugin_data_dir(self):
        return str(self.root)


class OnboardingStateTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.host = _Host(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_later_is_distinct_from_completed(self):
        onboarding.dismiss(self.host)
        self.assertTrue(onboarding.is_dismissed(self.host))
        self.assertFalse(onboarding.state(self.host).get("completed"))

    def test_completed_round_trip(self):
        onboarding.dismiss(self.host, completed=True)
        self.assertTrue(onboarding.state(self.host).get("completed"))

    def test_reset_reopens(self):
        onboarding.dismiss(self.host, completed=True)
        onboarding.reset(self.host)
        self.assertFalse(onboarding.is_dismissed(self.host))
        self.assertFalse(onboarding.state(self.host).get("completed"))


if __name__ == "__main__":
    unittest.main()
