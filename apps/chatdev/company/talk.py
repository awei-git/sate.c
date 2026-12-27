"""A phase's talk: two roles in turn, until one of them closes it or the turns run out, and one conclusion."""
from __future__ import annotations

from collections import Counter

from .log import say, table

CEO, COUNSELOR = "Chief Executive Officer", "Counselor"
REFLECTION = "Here is a conversation between two roles: {conversations} {question}"
QUESTIONS = {
    "DemandAnalysis": 'Answer their final product modality in the discussion without any other words, e.g., "PowerPoint" ',
    "LanguageChoose": "Conclude the programming language being discussed for software development, in the format: \"*\" where '*' "
                      'represents a programming language." ',
    "EnvironmentDoc": "According to the codes and file format listed above, write a requirements.txt file to specify the dependencies "
                      'or packages required for the project to run properly." ',
}


class Talks:
    """The talks of one run. ASK(role, phase, heard, said, wants) puts one message to a role and gives back its
    reply and what it has heard by then; it is the engine's (engine.py), and every role is a part of its own there.
    WANTS is the phase its reply is used for as it stands, or None."""

    def __init__(self, project, roles: dict, background: str, model, ask, watch):
        self.project, self.background, self.model, self.ask, self.watch = project, background, model, ask, watch
        self.roles = {name: "\n".join(lines) for name, lines in roles.items()}

    def hold(self, phase: str, assistant: str, user: str, prompt: str, env: dict, turns: int, reflect: bool,
             wants: str | None = None) -> str:
        """What the two conclude, without the mark."""
        project = self.project
        table("chatting", {"task_prompt": project.task, "need_reflect": reflect, "assistant_role_name": assistant, "user_role_name": user,
                           "phase_prompt": prompt, "phase_name": phase, "assistant_role_prompt": self.roles[assistant],
                           "user_role_prompt": self.roles[user], "chat_turn_limit": turns, "placeholders": env, "memory": "",
                           "model_type": self.model})
        for role in (assistant, user):
            if not project.recruited(role):
                raise ValueError(f"{role} not recruited in ChatEnv.")
        table("RolePlaying", {"assistant_role_name": assistant, "user_role_name": user, "assistant_role_prompt": self.roles[assistant],
                              "user_role_prompt": self.roles[user], "task_prompt": project.task, "with_task_specify": False, "memory": "",
                              "model_type": self.model, "background_prompt": self.background})
        system = {role: self.roles[role].format(chatdev_prompt=self.background, task=project.task, assistant_role=assistant, user_role=user)
                  for role in (assistant, user)}
        opening = prompt.format(**{"assistant_role": assistant, **env})
        # Each role has its own account of the talk: what it said itself is "assistant" there. The user role is
        # taken to have said the opening
        heard = {role: [_line(role, "system", system[role])] for role in (assistant, user)}
        heard[user].append(_line(user, "assistant", opening))
        say(user, f"**[Start Chat]**\n\n[{system[assistant]}]\n\n{opening}")
        said, conclusion, seen, stuck = opening, None, Counter(), False
        if turns == 1 and not reflect:
            wants = wants or phase
        for turn in range(turns):
            replies = []
            for role, other in ((assistant, user), (user, assistant)):
                back = self.ask(role, phase, heard[role], _line(other, "user", said), wants)
                heard[role] = back["heard"]
                said = back["text"]
                replies.append((role, other, said))
                if back["ends"]:                     # a reply that closes the talk is not part of it
                    conclusion = said
                    break
                heard[role].append(_line(role, "assistant", said))
                stuck = stuck or self.watch.again(seen, (role, said), f"turn {turn + 1} of {phase}")
                if turns == 1 or stuck:
                    break
            for role, other, text in replies:
                say(role, f"**{assistant}<->{user} on : {phase}, turn {turn}**\n\n[{system[other]}]\n\n{text}")
            if conclusion is not None or stuck:
                break
        last = [text for role, _, text in replies if role == assistant][-1]
        if not reflect:
            conclusion = last
        elif not conclusion:
            conclusion = "<INFO> " + self._reflect(phase, heard[assistant], heard[user])
        say(f"**[Seminar Conclusion]**:\n\n {conclusion}")
        return conclusion.split("<INFO>")[-1]

    def _reflect(self, phase: str, one: list, other: list) -> str:
        """One more talk, of one call, over everything that was said."""
        lines = one if len(one) >= len(other) else other
        said = "\n\n".join("{}: {}".format(m["name"], m["content"].replace("\n\n", "\n")) for m in lines)
        if phase not in QUESTIONS:
            raise ValueError(f"Reflection of phase {phase}: Not Assigned.")
        return self.hold("Reflection", CEO, COUNSELOR, REFLECTION, {"conversations": said, "question": QUESTIONS[phase]}, 1, False, phase)


def _line(name: str, role: str, content: str) -> dict:
    return {"name": name, "role": role, "content": content}
