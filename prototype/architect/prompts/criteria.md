This project package describes a system you wrote for a person:

{doc}

The person's idea, in their own words:

{idea}

Each question you asked, with the answer it got (where `taken` is true, the default they took, as
its own text):

{details}

The person must approve its criteria before the system counts as built. They will not read code.
Write everything they read (plain, passes, fails, note_answers) in the language of the idea and
their answers.

For each criterion of the package, write:
- what it means, in one or two plain sentences;
- an example that passes and one that fails, each in one plain sentence.

If the person's answers ask for something about how the system is written (for instance a sentence
to put in a prompt as is), say in plain words, in the plain text of the nearest criterion or in one
extra sentence of it, where it was put (which file) so the person does not have to search the notes.

If notes.md names a departure from a default the person accepted, say so in the plain text of the
nearest criterion (for a budget value, the criterion about cost or rounds, or one extra sentence of
any): the default, the value written, and why, so the person sees it before approving.

Then give concrete examples the system's own checks (and probe, if the package has one) will be run
on: each example names the artifact files it replaces (whole content) and whether it should pass
(every check passes) or fail (at least one check refuses it). Give at least one pass example and
two fail examples, each fail example wrong in a way the person would care about. Name each
example's criterion by the instrument that really judges it: a fail example belongs to the
criterion whose check refuses it. The files you do not name keep the package's starting content, so a
pass example must replace every artifact the checks read.

Why the previous round was sent back (empty on the first round):

{feedback}

If the person refused the previous criteria with a note (criterion A2 above, "not approved
(reject)"), note_answers must not be empty: split the note into its points and write one entry per
point: what the point asked (in the person's words), whether it is done (true or false), and where
(which file) or, if not done, why (for instance a limit of the form you write in). Leave
note_answers empty otherwise.

Reply with JSON only, no code fence:
{{"criteria": [{{"id": "C1", "plain": "...", "passes": "...", "fails": "..."}}],
 "examples": [{{"id": "e1", "criterion": "C1", "expect": "pass", "files": {{"name.ext": "content"}}}}],
 "note_answers": [{{"point": "...", "done": true, "why": "..."}}]}}
