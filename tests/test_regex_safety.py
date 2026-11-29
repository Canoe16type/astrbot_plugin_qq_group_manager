import unittest

from qgm.features.lexicon.lexicon import nested_quantifier, risk_of


class RegexSafetyTest(unittest.TestCase):
    def test_nested_quantifiers(self):
        for pattern in ("(a+)+$", "(a*)*", "(a{1,10})*", "(.*)+"):
            self.assertTrue(nested_quantifier(pattern), pattern)

    def test_normal_patterns(self):
        for pattern in (r"加\s*微", r"vx[:：]\s*\w+", r"扫码.*进群"):
            self.assertFalse(nested_quantifier(pattern), pattern)
        self.assertIsNone(risk_of(r"加\s*微", True))


if __name__ == "__main__":
    unittest.main()
