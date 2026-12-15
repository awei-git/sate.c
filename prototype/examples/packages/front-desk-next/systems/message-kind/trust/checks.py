"""Checks of kind.txt. Nobody patches this file."""
import unittest

KINDS = ("refund", "order", "neither")


class Kind(unittest.TestCase):
    def test_one_word_of_three(self):
        with open("kind.txt", encoding="utf-8-sig") as f:
            text = f.read().strip()
        self.assertIn(text, KINDS, f"kind.txt must hold exactly one of {', '.join(KINDS)} and nothing else; it holds {text[:80]!r}")


if __name__ == "__main__":
    unittest.main()
