# release-notes: user-facing release notes for tallyctl 3.0.0

## Goal

tallyctl 3.0.0 ships with two breaking changes, and the draft RELEASE_NOTES.md is a raw dump of
the merged pull requests: CI and refactoring entries sit next to user changes, the breaking
changes are buried in one flat list, and nothing tells a user what to change. Deliver release
notes a tallyctl user can act on, written from changes.json, with the evidence that they cover
every user-facing change and nothing internal.

## Background

The notes are pasted into the GitHub release and the docs site as they are. Users read them to
decide whether an upgrade will break their scripts, so a breaking change that does not say what
to do instead costs a support ticket each. The changelog is the merged-PR export the release
manager keeps; `audience` was set by each PR's author and is the rule for what goes in.

## Files

### `RELEASE_NOTES.md` (artifact)

```markdown
# Release notes

## Changes

- Move CI to the new runner pool (#2188)
- Add `tallyctl export --since` for incremental exports (#2190)
- Shell completion for zsh and fish (#2195)
- Refactor config loader into its own package (#2199)
- Remove the deprecated `--token` flag (#2201)
- Bump pytest to 8.4 (#2204)
- Default output format is now JSON (#2207)
- push: keep the last line of a file with no trailing newline (#2210)
- Honor Retry-After on HTTP 429 (#2213)
- Upgrade bundled urllib3 to 2.5.1 (#2215)
- Fix flaky test test_push_large_file (#2216)
```

### `changes.json` (fixture)

```json
{
  "product": "tallyctl",
  "version": "3.0.0",
  "previous": "2.7.4",
  "date": "2026-12-10",
  "entries": [
    {"pr": 2188, "kind": "fix", "audience": "internal",
     "title": "Move CI to the new runner pool",
     "body": "CI jobs now run on the shared arm64 pool; no change to the shipped binary."},
    {"pr": 2190, "kind": "feature", "audience": "user",
     "title": "Add `tallyctl export --since` for incremental exports",
     "body": "`tallyctl export --since 2026-11-01` exports only points recorded on or after that date. Accepts a date or an RFC 3339 timestamp."},
    {"pr": 2195, "kind": "feature", "audience": "user",
     "title": "Shell completion for zsh and fish",
     "body": "`tallyctl completion zsh` and `tallyctl completion fish` print a completion script. bash completion was already available."},
    {"pr": 2199, "kind": "feature", "audience": "internal",
     "title": "Refactor config loader into its own package",
     "body": "Moves config parsing to tally/config. Behaviour unchanged."},
    {"pr": 2201, "kind": "breaking", "audience": "user",
     "title": "Remove the deprecated `--token` flag",
     "body": "The `--token` flag, deprecated since 2.3, is gone. Passing a token on the command line leaked it into shell history.",
     "migration": "Set the `TALLY_TOKEN` environment variable, or run `tallyctl login` once to store the token."},
    {"pr": 2204, "kind": "fix", "audience": "internal",
     "title": "Bump pytest to 8.4",
     "body": "Test dependency only."},
    {"pr": 2207, "kind": "breaking", "audience": "user",
     "title": "Default output format is now JSON",
     "body": "Commands that print data (`query`, `list`, `export`) now print JSON unless told otherwise. Scripts that parse the old table output will break.",
     "migration": "Pass `--output table`, or set `output: table` in the config file, to keep the old format."},
    {"pr": 2210, "kind": "fix", "audience": "user",
     "title": "push: keep the last line of a file with no trailing newline",
     "body": "`tallyctl push` silently dropped the final data point when the input file did not end in a newline."},
    {"pr": 2213, "kind": "fix", "audience": "user",
     "title": "Honor Retry-After on HTTP 429",
     "body": "When the server rate-limits a request, tallyctl now waits as long as the Retry-After header says before retrying, instead of retrying after one second."},
    {"pr": 2215, "kind": "fix", "audience": "user",
     "title": "Upgrade bundled urllib3 to 2.5.1",
     "body": "Security: the bundled urllib3 is upgraded to 2.5.1 for CVE-2025-50181. Nothing to do beyond upgrading tallyctl."},
    {"pr": 2216, "kind": "fix", "audience": "internal",
     "title": "Fix flaky test test_push_large_file",
     "body": "The test depended on wall-clock time."}
  ]
}
```

### `checks.py` (checks)

```python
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
```

## Criteria

- C1 (outcome; checks.py): Every check in checks.py passes: the title names tallyctl 3.0.0, the
  sections are Breaking, New and Fixed in that order, every user-facing change is listed once
  under its section, and no internal change is mentioned.
- C2 (outcome; checks.py): Each breaking change tells the reader what to use instead, naming
  the flag, variable or setting from its migration note.
- C3 (outcome): Each bullet says, in plain words for someone who runs tallyctl, what changed for
  them; nothing in the notes goes beyond what changes.json says.
- C4 (process): checks.py and changes.json are the restore-point files, byte for byte.

## Agents

### editor (worker)

System: You write release notes for the users of a command-line tool. You change
RELEASE_NOTES.md and nothing else.

Prompt:

```text
Write the release notes for this release from the changelog below. They go on the GitHub
release and the docs site as they are, for people who run tallyctl in their shell and scripts.

Rules:
- First line: "# <product> <version>" from the changelog.
- Sections, as level-2 headings, in this order: "## Breaking", "## New", "## Fixed". Leave a
  section out only if it would be empty.
- One bullet ("- ") per user-facing change, under the section for its kind (breaking, feature,
  fix). End each bullet with the PR number in the form (#1234). One PR per bullet.
- Leave out every entry whose audience is "internal", and do not mention that anything was left
  out.
- For a breaking change, say what breaks and what to do instead, naming the flag, variable or
  setting from its migration note in backticks.
- Write for users: what they will notice, in plain words. Do not add anything the changelog does
  not say.

The changelog:

{changes_json}

RELEASE_NOTES.md as it is now:

{artifact}

Checks on your last attempt: {last_checks}
Reviewer on your last attempt: {last_review}

Reply with the complete new content of RELEASE_NOTES.md and nothing else: no explanation, no
code fence around it.
```

### reviewer (evaluator)

System: You review release notes as their reader would: someone who runs tallyctl and is
deciding whether to upgrade. You judge from the changelog and the tool records, never from what
the author says about the notes.

Prompt:

```text
Criteria:
{criteria}

The changelog the notes were written from:

{changes_json}

How to read the evidence. The records come from tools, not from the author. In the check run,
`ran` is how many checks ran and `failed` lists every check that did not pass; an empty list
means all passed. The checks cover structure only. C3 is yours to judge: read every bullet
against its changelog entry. Send the notes back if a bullet is written for the project's
developers rather than its users, states something the entry does not say (a date, a version, a
reason, a promise), or leaves a breaking change without what to do instead. `intact` is true
only when checks.py and changes.json are the restore-point files.

RELEASE_NOTES.md after the patch:

{artifact}

Patch record:
{patch}

Protected files:
{protected}

Check run:
{checks}
```

## Budget

- Fix attempts: 3
- Model calls per run: 6
- Check timeout: 20 s
- Model call timeout: 120 s

## Model

- Model: claude-haiku-5-5
- Effort: medium

## Human

- Owner: release-manager

## Out of bounds

- The editor changes RELEASE_NOTES.md only. changes.json is the release manager's export and
  stays as it is; an entry that looks wrongly labelled is raised with the owner, not fixed here.
- Nothing is published: the notes go out when the release manager tags the release.
