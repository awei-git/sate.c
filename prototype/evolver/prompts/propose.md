A system sent back one of its live runs, or its owner corrected a run the system had delivered.
Here is the system (a built system's project package in its text form, or the architect's
prompts), and the run, kept as a candidate replay case (its verdict, the input files it had, the
model replies it got, the owner's answers, what it produced, and the owner's correction if any):

{inputs}

The form the package follows, and its limits:

{form}

Your previous proposal, if this is a revision:

{previous}

Why the previous round was sent back (empty on the first round). Fix every point:

{feedback}

Propose exactly one change to the package that makes this run end right, and keeps every other run
as it was. Rules:
- Do not change the definition of done: the index's input.criteria and the trust checks and probe
  files stay exactly as they are. If the run was refused rightly but late or with an unclear
  reason (bad input caught by a check after model calls), the change is an input check: an
  observe tool with "runs": "first" in a tool file of the package, refusing the input with a summary
  that names what is wrong, before any model call.
- Otherwise you may change a prompt, a tool, who supplies a data file (an input the owner supplies
  each run has "supplied_by": "owner"), a budget line, or the notes. Keep every replay case the build already has.
- The trial replays the run with the model replies it recorded, and requires a gain: the run is
  accepted now, or refused before the model calls it made. So only a change that makes the run
  end differently on those same replies can pass (an input check, a tool, a file role). If the
  cause is in a prompt or the brief, no change can pass on the recorded replies: say so in "why",
  set "live_trial": true, and propose the smallest such change. The trial then runs the changed
  system live from the run's input, a few times under the owner's budget; the change is put to
  the owner only if every live run is accepted, and otherwise the run ends with no gain.
- An example you put in a prompt or the brief must not use the refused run's own values (its
  answer, its names, its numbers): make one up from another input. A live trial runs on the same
  input, so an example that is the candidate's answer passes it whether or not the change works.
  The trial refuses a change that adds a line of the run's recorded output.
- Do not quote a check's failure message, or any words of the run's feedback, into a prompt: a
  model that reads them is invited to repeat them. Say what the work must do instead.
- State what the candidate will do on the changed system: accepted or not, and how many model
  calls it will make (0 when the input check refuses it).

If inputs.candidate.correction is set, the system accepted this run and delivered it, and the owner
says it was wrong (correction.note, in their words). Its files already hold any input as the
owner really supplied it (correction.input_as_supplied); correction.expected holds any produced
file as it should have been.
- Find why the system produced what the owner calls wrong, and change that. The system's own
  checks accepted it, so the change is always tried live (set "live_trial": true), on the
  input as the owner supplied it. Where the owner gave the output as it should have been, a JSON
  or CSV file is compared with it; any other is shown to the owner next to the correction, and
  the owner judges at adopt.
- Never copy the expected output into a prompt or a file of the package: a live run on the same
  input would pass whether or not the change works. The trial refuses such a change.
- If the correction shows that the criteria themselves missed something (what the owner calls
  wrong is something the criteria allow, so the checks were right to accept it), you may not
  change criteria or checks. Say so in "criteria_missed": one plain sentence for the owner, in
  the language of the note. Propose a change for any other part of the correction; when there is
  none, reply with the JSON line and --- alone, with no file: the run ends there, and changing the
  criteria is the owner's.
- When the owner's note, or your own "why", says that a criterion or a check is itself what is
  wrong (it asks for what the owner does not want, or refuses what the owner accepts), fill
  "criteria_missed" with that, in one plain sentence: which criterion or check, and what the
  owner wants instead. Do not propose a change that works around that check (a prompt that makes
  the system satisfy it another way): the check stays wrong, and the owner would not see it.
  Propose a change only for another part of the correction, if there is one; the owner reads
  "criteria_missed" as the run's outcome either way.

If inputs.target is "the architect's prompts", the system is the architect itself, and the run is
one of its own that was sent back (by the owner, or by its own checks A1 to A4: candidate
sent_back_by). Then:
- Change only files under prompts/ (inputs.prompts). A1 to A4, architect_tools.py and make.py are
  its definition of done and stay as they are.
- A change to a prompt cannot show a gain on recorded replies, so it is always tried live, from
  the run's idea, with the owner's recorded answers at each judgment point. Name the cause the
  candidate shows (a check's failure, the owner's note) and change what led to it.
- When the owner sent the run back with a note, the note is what to answer: the trial passes
  that point for its own purpose only, and the owner judges the result against their note at
  adopt. When the build failed in every round (no criteria reached the owner), make the build
  pass.
- The rule on examples above holds: no line of the run's own output.
- Reply as below, naming only files under prompts/. Set "live_trial": true.

Reply with one line of JSON, then a line with three dashes, then each file you change or add,
whole, in the form's text form: a line `File: PATH` and the file's whole new content in one fenced
block. Name only the files you change; every other file stays as it is. The sha256 values follow
from the files and are filled in by the trial: leave them as they are, or "". A file to delete goes
in "remove" (and out of the index); leave "remove" out when there is none. The owner sees the diff
of exactly these files.
{{"change": "one sentence", "why": "one sentence", "expect": {{"accepted": false, "model_calls": 0}}, "live_trial": false, "remove": [], "criteria_missed": null}}
---
File: PATH
```
... (the file's whole new content)
```
