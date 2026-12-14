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
