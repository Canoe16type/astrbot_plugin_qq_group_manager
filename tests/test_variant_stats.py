import tempfile
import unittest
from pathlib import Path

from qgm.features.lexicon import variant_stats


class _Host:
    def __init__(self, root):
        self.root = root

    def _plugin_data_dir(self):
        return self.root


class VariantStatsTest(unittest.TestCase):
    def test_channel_counts(self):
        with tempfile.TemporaryDirectory() as d:
            host = _Host(d)
            variant_stats.bump(host, "g1", "", "scan")
            variant_stats.bump(host, "g1", "pinyin", "hit")
            variant_stats.bump(host, "g1", "pinyin", "shadow")
            variant_stats.bump(host, "g1", "abbr", "hit")
            s = variant_stats.summary(host, "g1")
            self.assertEqual((s["scans"], s["hits"], s["shadow"]), (1, 2, 1))
            rows = {x["channel"]: x for x in s["channels"]}
            self.assertEqual(rows["pinyin"]["hits"], 1)
            self.assertEqual(rows["pinyin"]["shadow"], 1)
            self.assertEqual(rows["abbr"]["hits"], 1)
            variant_stats.clear(host, "g1")
            self.assertEqual(variant_stats.summary(host, "g1")["scans"], 0)


if __name__ == "__main__":
    unittest.main()
