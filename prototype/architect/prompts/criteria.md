This project package describes a system you wrote for a person:

{doc}

The person's idea, and their answers to your questions, in their own words:

{idea}

{details}

The person must approve its criteria before the system counts as built. They will not read code.
Write everything they read (plain, passes, fails, note_answers) in the language of the idea and
their answers.

For each criterion of the package, write:
- what it means, in one or two plain sentences;
- an example that passes and one that fails, each in one plain sentence.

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
(reject)"), answer every point of the note in note_answers: what the point asked, whether it is
done, and if not, why (for instance a limit of the form you write in). Leave note_answers empty
otherwise.

Reply with JSON only, no code fence:
{{"criteria": [{{"id": "C1", "plain": "...", "passes": "...", "fails": "..."}}],
 "examples": [{{"id": "e1", "criterion": "C1", "expect": "pass", "files": {{"name.ext": "content"}}}}],
 "note_answers": [{{"point": "...", "done": true, "why": "..."}}]}}
