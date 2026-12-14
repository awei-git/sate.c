This doc describes a system you wrote for a person:

{doc}

The person must approve its criteria before the system counts as built. They will not read code.
For each criterion of the doc, write:
- what it means, in one or two plain sentences;
- an example that passes and one that fails, each in one plain sentence.

Then give concrete examples the system's own checks (and probe, if the doc has one) will be run
on: each example names the artifact files it replaces (whole content) and whether it should pass
(every check passes) or fail (at least one check refuses it). Give at least one pass example and
two fail examples, each fail example wrong in a way the person would care about. The files you do
not name keep the doc's starting content, so a pass example must replace every artifact the
checks read.

Reply with JSON only, no code fence:
{{"criteria": [{{"id": "C1", "plain": "...", "passes": "...", "fails": "..."}}],
 "examples": [{{"id": "e1", "criterion": "C1", "expect": "pass", "files": {{"name.ext": "content"}}}}]}}
