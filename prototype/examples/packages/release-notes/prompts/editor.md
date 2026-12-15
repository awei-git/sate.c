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

Edit RELEASE_NOTES.md in the current directory in place so that it holds the complete new
notes. Change no other file. Your reply is not read: only RELEASE_NOTES.md counts.
