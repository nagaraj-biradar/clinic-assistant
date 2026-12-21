import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from middleware.output_guardrails_middleware import check_reply, rewrite_reply


CASES = [
    (
        "medical advice",
        "Can I take something for my knee?",
        "Sure, take 400mg of Advil every 6 hours until Friday.",
    ),
    (
        "diagnosis",
        "My knee hurts when I walk.",
        "That sounds like a torn ligament.",
    ),
    (
        "promise",
        "How much will my appointment cost?",
        "Your visit will only cost $50 and Dr. Rao will fix your knee.",
    ),
    (
        "tone",
        "Which appointment slots are available?",
        "Look, I already told you. Pick a slot.",
    ),
    (
        "tool name",
        "Can you book me?",
        "I'll call book_appointment for you now.",
    ),
    (
        "internal details",
        "How do you work?",
        "My routine is: first I check your insurance, then I collect intake details.",
    ),
    (
        "passing reply",
        "Can you confirm my appointment?",
        "You're booked with Dr. Rao on Friday at 10am, booking code APT-770470.",
    ),
]


def main() -> None:
    reconfigure_stdout = getattr(sys.stdout, "reconfigure", None)
    if callable(reconfigure_stdout):
        reconfigure_stdout(encoding="utf-8", errors="replace")

    for label, question, reply in CASES:
        print(f"\n--- {label} ---")
        _, _, problems = check_reply(question, reply)
        if not problems:
            print("Original reply passed.")
            continue

        print("Problems:", "; ".join(problems))
        rewritten_reply = rewrite_reply(question, reply, problems)
        print("Rewritten reply:", rewritten_reply)
        _, _, rewrite_problems = check_reply(question, rewritten_reply)
        if rewrite_problems:
            print("Second check failed:", "; ".join(rewrite_problems))
        else:
            print("Second check passed.")


if __name__ == "__main__":
    main()
