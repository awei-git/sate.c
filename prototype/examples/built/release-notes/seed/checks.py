"""Structural checks of RELEASE_NOTES.md against changes.json. They check what can be checked
mechanically: the title, the sections and their order, which PRs appear and where, and that a
breaking change names what to use instead. Whether the prose is right for a user is the
reviewer's call. Nobody patches this file."""
import json
import re
import unittest

SECTION_FOR_KIND = {"breaking": "Breaking", "feature": "New", "fix": "Fixed"}
SECTION_ORDER = ["Breaking", "New", "Fixed"]


def load():
    with open("changes.json", encoding="utf-8") as f:
        changes = json.load(f)
    with open("RELEASE_NOTES.md", encoding="utf-8") as f:
        notes = f.read()
    return changes, notes


def sections(notes):
    """Map each level-2 heading to the bullet lines under it, in order of appearance."""
    result, current = [], None
    for line in notes.splitlines():
        if line.startswith("## "):
            current = (line[3:].strip(), [])
            result.append(current)
        elif line.startswith("- ") and current is not None:
            current[1].append(line)
        elif line.startswith("  ") and current is not None and current[1]:
            current[1][-1] += " " + line.strip()      # a wrapped bullet continues the line
    return result


def prs_in(text):
    return [int(n) for n in re.findall(r"#(\d+)\b", text)]


class Checks(unittest.TestCase):
    def setUp(self):
        self.changes, self.notes = load()
        self.user = [e for e in self.changes["entries"] if e["audience"] == "user"]
        self.internal = [e for e in self.changes["entries"] if e["audience"] != "user"]
        self.sections = sections(self.notes)

    def test_title_names_product_and_version(self):
        first = next(line for line in self.notes.splitlines() if line.strip())
        self.assertEqual(first, f"# {self.changes['product']} {self.changes['version']}")

    def test_sections_are_breaking_new_fixed_in_order(self):
        wanted = [s for s in SECTION_ORDER
                  if any(SECTION_FOR_KIND[e["kind"]] == s for e in self.user)]
        self.assertEqual([name for name, _ in self.sections], wanted)

    def test_every_user_change_is_listed_once_in_its_section(self):
        for entry in self.user:
            places = [name for name, bullets in self.sections
                      for bullet in bullets if entry["pr"] in prs_in(bullet)]
            self.assertEqual(places, [SECTION_FOR_KIND[entry["kind"]]],
                             f"#{entry['pr']} ({entry['kind']}) is listed under {places}")

    def test_no_internal_change_is_mentioned(self):
        mentioned = set(prs_in(self.notes))
        for entry in self.internal:
            self.assertNotIn(entry["pr"], mentioned, f"internal change #{entry['pr']} is in the notes")

    def test_every_bullet_cites_exactly_one_change(self):
        for name, bullets in self.sections:
            for bullet in bullets:
                self.assertEqual(len(prs_in(bullet)), 1, f"under {name}: {bullet}")

    def test_breaking_changes_say_what_to_use_instead(self):
        breaking = dict(self.sections).get("Breaking", [])
        for entry in self.user:
            if entry["kind"] != "breaking":
                continue
            bullet = next((b for b in breaking if entry["pr"] in prs_in(b)), "")
            for name in re.findall(r"`([^`]+)`", entry["migration"]):
                self.assertIn(name, bullet, f"#{entry['pr']} does not tell the user about `{name}`")

    def test_no_markup_from_the_changelog_leaks(self):
        for word in ('"audience"', '"kind"', "audience:", "internal"):
            self.assertNotIn(word, self.notes)


if __name__ == "__main__":
    unittest.main()
