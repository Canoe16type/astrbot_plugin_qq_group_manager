import asyncio
import unittest
from types import SimpleNamespace

from qgm.features.groups import lifecycle


class _Log:
    def info(self, *a):
        pass
    def warning(self, *a):
        pass


class _Api:
    def __init__(self):
        self.calls = []

    async def send_group_message(self, group, text, event_id=""):
        self.calls.append((group, text, event_id))


class _Host:
    def __init__(self, text="介绍"):
        self.text = text
        self.logger = _Log()
        self.api = _Api()
        self.mod = SimpleNamespace(get_group_meta=lambda g: {"name": "群名"})

    def _render(self, *a, **kw):
        return self.text

    def _get_api(self, pid):
        return self.api


class LifecycleTest(unittest.TestCase):
    def test_send_intro(self):
        h = _Host()
        self.assertTrue(asyncio.run(lifecycle.send_intro(h, "g", "p", "e1")))
        self.assertEqual(h.api.calls, [("g", "介绍", "e1")])

    def test_empty_intro_skips(self):
        h = _Host(text="")
        self.assertFalse(asyncio.run(lifecycle.send_intro(h, "g", "p")))
        self.assertEqual(h.api.calls, [])


if __name__ == "__main__":
    unittest.main()
