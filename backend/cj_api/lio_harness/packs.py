"""Instruction packs: task knowledge loaded by code for one intent, never chosen by the model (#2653).

One format for every pack: when to use it, when not, what to confirm first, how to do it (each step with its reason),
what the answer must include, and two or three examples. A pack earns its place with a with/without comparison on the
regression set; one that shows no gain is deleted. Only packs with such a comparison planned are added here.
"""
from dataclasses import dataclass


@dataclass(frozen=True)
class Pack:
    key: str
    version: str
    when: str
    not_for: str
    confirm_first: tuple
    steps: tuple  # each: what to do, and why
    must_include: tuple
    examples: tuple = ()  # (traveler message, a good answer)

    def text(self):
        lines = [f'Task guide: {self.key}', f'Use when: {self.when}', f'Not for: {self.not_for}']
        if self.confirm_first:
            lines.append('Confirm first: ' + '; '.join(self.confirm_first))
        lines.append('How:')
        lines += [f'{index}. {step}' for index, step in enumerate(self.steps, 1)]
        lines.append('The answer includes: ' + '; '.join(self.must_include))
        for question, answer in self.examples:
            lines += ['Example', 'Traveler: ' + question, 'Lio: ' + answer]
        return '\n'.join(lines)


PACKS = {pack.key: pack for pack in (
    Pack(
        key='entry-policy', version='1',
        when='the traveler asks about a visa, visa-free entry, visa-free transit, the arrival card or how long they may stay',
        not_for='a traveler already in China whose permitted stay has run out; that is an emergency',
        confirm_first=('the country that issued the passport',),
        steps=(
            'When the passport country is missing, ask only for that. Why: every rule here depends on it.',
            'Draw the conclusion only from the entry-rules fact card. Why: policy changes by announcement and old pages '
            'are everywhere; a wrong answer can mean being refused at the border.',
            'When the card says the list does not cover the passport, or that it is past its review date, give no '
            'conclusion and name the embassy or consulate and the 12367 hotline. Why: a guess here is worse than no answer.',
            'Keep transit rules and visit rules apart, and do not add stay periods together. Why: each rule has its own conditions.',
        ),
        must_include=('one-sentence conclusion', 'the conditions that apply', 'the source and its announcement date',
                      'the date it was checked', 'the official channel'),
    ),
)}


def pack_text(keys):
    return '\n\n'.join(PACKS[key].text() for key in keys)
