"""What happens when a draft does not pass (#2655 fills this in): retry once with the specific errors, then a
conservative answer; the turn is never thrown away."""
from dataclasses import dataclass

MAX_RETRIES = 1
# Placeholder wording until #2655 writes the conservative answer and the show-to-someone card.
CONSERVATIVE = {
    'zh': '这个问题我现在给不出可靠的回答。可以换个说法再问一次，或者告诉我你最想先解决哪一步。',
    'en': 'I can’t give you a reliable answer to this right now. Try asking it another way, or tell me which step '
          'you want to sort out first.',
}


@dataclass(frozen=True)
class Retry:
    feedback: str
    effort: str | None = None


@dataclass(frozen=True)
class GiveConservative:
    pass


def decide(attempt, problems, *, max_retries=MAX_RETRIES):
    if attempt >= max_retries or any(problem.severity == 'block' for problem in problems):
        return GiveConservative()
    effort = next((problem.effort for problem in problems if problem.effort), None)
    return Retry(' '.join(problem.message for problem in problems), effort)


def conservative_text(request):
    return CONSERVATIVE['zh' if request.locale == 'zh' else 'en']
