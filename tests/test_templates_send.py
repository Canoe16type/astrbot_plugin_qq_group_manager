import asyncio
import unittest

from qgm.features.templates import send


class _Log:
    def warning(self, *a):
        pass
    def error(self, *a):
        pass


class _Host:
    logger = _Log()
    _tpl_formats = {}

    def _tpl_format(self, key):
        return "text"

    def _expand_msg_modules(self, text, event, fmt, target=""):
        return text

    def _plain_at_name(self, event, oid, group):
        return "@name"


class _Event:
    def __init__(self):
        self.sent = []

    def get_group_id(self):
        return "g"

    async def send(self, chain):
        self.sent.append(chain)


class SendTest(unittest.TestCase):
    def test_plain_reply(self):
        e = _Event()
        asyncio.run(send.reply(_Host(), e, "hi"))
        self.assertEqual(len(e.sent), 1)

    def test_empty_text_skipped(self):
        e = _Event()
        asyncio.run(send.reply(_Host(), e, ""))
        self.assertEqual(e.sent, [])


if __name__ == "__main__":
    unittest.main()
