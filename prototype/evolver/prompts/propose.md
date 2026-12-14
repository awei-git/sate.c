A built system refused one of its live runs. Here is its doc, and the run, kept as a candidate
replay case (its verdict, the input files it had, the model replies it got):

{inputs}

The form the doc follows, and its limits:

{form}

Your previous proposal, if this is a revision:

{previous}

Why the previous round was sent back (empty on the first round). Fix every point:

{feedback}

Propose exactly one change to the doc that makes this run end right, and keeps every other run
as it was. Rules:
- Do not change the definition of done: the ## Criteria section and every file of role checks or
  probe stay exactly as they are. If the run was refused rightly but late or with an unclear
  reason (bad input caught by a check after model calls), the change is an input check: an
  observe tool with `Runs: first` in a tool file of the doc, refusing the input with a summary
  that names what is wrong, before any model call.
- Otherwise you may change a prompt, a tool, a file role (an input the owner supplies each run is
  `input`), a budget line, or add notes. Keep every replay case the build already has.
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
- State what the candidate will do on the changed system: accepted or not, and how many model
  calls it will make (0 when the input check refuses it).

Reply with one line of JSON, then a line with three dashes, then the whole changed doc:
{{"change": "one sentence", "why": "one sentence", "expect": {{"accepted": false, "model_calls": 0}}, "live_trial": false}}
---
# name: ... (the whole doc, starting with its level-1 title; no fence around it)
