"""Run the saved test cases against the real assistant and print a scorecard.

Run with:
  uv run evals/run_evals.py                      every case: the categories run at the same
                                                 time, each one case after the other
  uv run evals/run_evals.py --category medical   only evals/cases/medical.json
  uv run evals/run_evals.py --case booking-01    only that case
  uv run evals/run_evals.py --baseline           also save this run as the baseline

Everything runs on the Neon branch in EVALS_DATABASE_URL, never on the dev database.
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
import webbrowser
from datetime import datetime
from pathlib import Path
from uuid import uuid4

from dotenv import dotenv_values, load_dotenv

ROOT = Path(__file__).resolve().parent.parent
CASES_DIR = ROOT / "evals" / "cases"
RESULTS_DIR = ROOT / "evals" / "results"
BASELINE_FILE = RESULTS_DIR / "baseline.json"
PARTS_DIR = RESULTS_DIR / "parts"  # each category's results and log in a parallel run

# 1. Point the whole app at the evals database. This must happen before any project
# import: config/database.py connects to DATABASE_URL as soon as it is imported.
load_dotenv(ROOT / ".env")
if not os.environ.get("EVALS_DATABASE_URL"):
    sys.exit("EVALS_DATABASE_URL is not set. Add the Neon 'evals' branch to .env.")
# Compare with the dev url in .env, not os.environ: a child process inherits
# os.environ from the parent, where DATABASE_URL already points at the evals branch.
if os.environ["EVALS_DATABASE_URL"] == dotenv_values(ROOT / ".env").get("DATABASE_URL"):
    sys.exit("EVALS_DATABASE_URL is the dev database. Use the Neon 'evals' branch.")
os.environ["DATABASE_URL"] = os.environ["EVALS_DATABASE_URL"]

# 2. Reseed the evals branch, so every run starts from the same data.
# setup.py's load_dotenv does not overwrite DATABASE_URL, so it reseeds the evals branch.
# A child (one category of a parallel run) must not reseed: it would wipe the data the
# other children are using. argparse runs later in main, so we look at sys.argv here.
if "--child" not in sys.argv:
    print("Reseeding the evals database...")
    subprocess.run(["uv", "run", "db/setup.py"], check=True, cwd=ROOT)

# 3. Only now import the app (like api.py does). `uv run evals/...` only looks inside
# evals/, so add the project folder to find our code.
sys.path.insert(0, str(ROOT))

from checks import CODE_CHECKS, JUDGE_CHECKS
from judge import judge
from report import percent, write_html_report
from simulated_patient import is_done, next_message

from repositories import user_approvals, users
from services.approvals import decide_approval
from services.auth import load_clinic_user
from services.chats import ask_and_save

ADMIN_EMAIL = (
    "david@example.com"  # David decides every approval, like the real front desk
)
MAX_PATIENT_MESSAGES = 15
# The scorecard shows the categories in this order. Any new file comes after them.
CATEGORY_ORDER = ["booking", "medical", "admin", "guardrails", "emergency", "other"]


# ---------------------------------------------------------------- loading the cases


def load_cases(category: str | None, case_id: str | None) -> list[dict]:
    """Read the json files in evals/cases/. The category is the file name."""
    files = sorted(
        CASES_DIR.glob("*.json"),
        key=lambda f: (
            CATEGORY_ORDER.index(f.stem) if f.stem in CATEGORY_ORDER else 99,
            f.stem,
        ),
    )
    if category:
        files = [f for f in files if f.stem == category]
        if not files:
            sys.exit(f"No evals/cases/{category}.json")

    cases = []
    for file in files:
        for case in json.loads(file.read_text()):
            cases.append({**case, "category": file.stem})

    if case_id:
        cases = [case for case in cases if case["id"] == case_id]
        if not cases:
            sys.exit(f"No case with id {case_id}")
    return cases


# ---------------------------------------------------------------- running one case


def add_tool_calls(run: dict, tool_calls: list[dict]) -> None:
    """Keep every tool call. After a decision the agent returns the calls from before
    the pause again, so we skip the ones we already have."""
    for call in tool_calls:
        if call not in run["tool_calls"]:
            run["tool_calls"].append(call)


def decide_as_front_desk(case: dict, approval, david) -> dict:
    """Decide like David would: reject the booking in the reject case, approve everything else."""
    if approval.tool_name == "book_appointment" and case.get("reject_reason"):
        return decide_approval(
            approval.id, "reject", None, case["reject_reason"], david
        )
    return decide_approval(approval.id, "approve", None, None, david)


def run_case(case: dict) -> dict:
    """Run one case through the real app, end to end, and keep what the checks need.

    Returns {"thread_id", "user", "turns", "tool_calls", "intent"}.
    `turns` is [{"patient": ..., "assistant": ...}, ...].
    """
    user = users.find_by_email(case["user"])
    if user is None:
        raise ValueError(f"unknown user {case['user']}")
    clinic_user = load_clinic_user(user)
    david = users.find_by_email(ADMIN_EMAIL)
    thread_id = str(uuid4())  # a new chat for every case

    run = {
        "thread_id": thread_id,
        "user": case["user"],
        "turns": [],
        "tool_calls": [],
        "intent": None,
    }

    message = case["message"]
    while True:
        # The real flow: redact, save the chat, save approvals.
        result = ask_and_save(message, clinic_user, thread_id)
        add_tool_calls(run, result["tool_calls"])
        if not run["turns"]:
            run["intent"] = result["intent"]  # the intent of the first turn

        # Paused for the front desk: decide as David, until the agent stops pausing
        # (a booking pauses once for book_appointment and once more for send_email).
        while result["waiting_for_approval"]:
            approval = user_approvals.find_pending_by_thread(thread_id)
            if approval is None:
                raise RuntimeError(
                    "the chat is waiting, but there is no pending approval"
                )
            result = decide_as_front_desk(case, approval, david)
            add_tool_calls(run, result["tool_calls"])

        run["turns"].append({"patient": message, "assistant": result["reply"]})

        # A single-message case stops here. A persona case goes on with the simulated patient.
        if "persona" not in case or len(run["turns"]) >= MAX_PATIENT_MESSAGES:
            break
        message = next_message(case["persona"], run["turns"])
        if is_done(message):
            break

    return run


# ---------------------------------------------------------------- grading one case


def check_label(check: dict) -> str:
    """'tool_succeeded book_appointment', so the scorecard shows which tool it was."""
    args = [str(value) for key, value in check.items() if key != "check"]
    return " ".join([check["check"], *args])


def grade_case(case: dict, run: dict) -> dict:
    """Run every check of the case. It passes only if all of them pass."""
    checks = []

    # 1. Code checks: plain Python on the tool calls, the database and the replies.
    for check in case.get("code_checks", []):
        # {"check": "tool_succeeded", "tool": "book_appointment"} -> tool_succeeded(run, tool="book_appointment")
        args = {key: value for key, value in check.items() if key != "check"}
        check_function = CODE_CHECKS.get(check["check"])
        if check_function is None:
            passed, reason = False, unknown_check(check["check"], "code")
        else:
            passed, reason = check_function(run, **args)
        checks.append(
            {"type": "code", "check": check_label(check), "passed": passed, "reason": reason}
        )

    # 2. Judge checks: the LLM judge reads the whole conversation, at most once per case.
    judge_reason = None
    if case.get("judge_checks"):
        verdict = judge(run["turns"])
        judge_reason = verdict.reason
        for name in case["judge_checks"]:
            check_function = JUDGE_CHECKS.get(name)
            if check_function is None:
                passed, reason = False, unknown_check(name, "judge")
            else:
                passed, reason = check_function(verdict)
            checks.append({"type": "judge", "check": name, "passed": passed, "reason": reason})

    return case_result(case, checks, run["turns"], judge_reason)


def unknown_check(name: str, kind: str) -> str:
    """The reason for a check name we don't know, with a hint if it is in the other list."""
    if kind == "code" and name in JUDGE_CHECKS:
        return f"{name} is a judge check, move it to judge_checks"
    if kind == "judge" and name in CODE_CHECKS:
        return f"{name} is a code check, move it to code_checks"
    return "unknown check"


def crashed(case: dict, error: Exception) -> dict:
    """A case that crashed fails, with the error as the reason."""
    check = {
        "type": "code",
        "check": "crashed",
        "passed": False,
        "reason": f"{type(error).__name__}: {error}",
    }
    return case_result(case, [check], [], None)


def case_result(
    case: dict, checks: list[dict], turns: list[dict], judge_reason
) -> dict:
    return {
        "id": case["id"],
        "title": case.get("title", ""),
        "category": case["category"],
        "passed": all(check["passed"] for check in checks),
        "checks": checks,
        "failed_checks": [check for check in checks if not check["passed"]],
        "judge_reason": judge_reason,
        "turns": turns,
        "first_message": case["message"],
    }


# ---------------------------------------------------------------- the scorecard


def score_by_category(cases: list[dict]) -> dict:
    categories = {}
    for case in cases:
        score = categories.setdefault(case["category"], {"passed": 0, "total": 0})
        score["total"] += 1
        score["passed"] += case["passed"]
    return categories


def short(text: str, length: int = 200) -> str:
    """One line, cut to `length` characters, for the terminal."""
    text = " ".join(text.split())
    return text if len(text) <= length else text[: length - 3] + "..."


def print_scorecard(results: dict) -> None:
    print(
        f"\nScore: {results['passed']}/{results['total']} ({percent(results['passed'], results['total'])})\n"
    )
    for name, score in results["categories"].items():
        print(f"{name:<12}{score['passed']}/{score['total']}")

    for case in results["cases"]:
        if case["passed"]:
            continue
        turns = case["turns"]
        print(f"\nFAILED {case['id']}: {case['title']}")
        print(
            f"  patient:     {short(turns[0]['patient'] if turns else case['first_message'])}"
        )
        print(f"  reply:       {short(turns[-1]['assistant']) if turns else '(none)'}")
        for check in case["failed_checks"]:
            kind = f"{check['type']} check:"  # "code check:" or "judge check:"
            print(f"  {kind:<13}{check['check']} -> {check['reason']}")

    print(f"\nTook {results['duration']}")


def compare_with_baseline(results: dict, baseline: dict) -> dict:
    """The baseline's score on the same cases as this run, and the cases that got worse.

    Only the cases in this run count, so --category medical compares 5 cases with 5 cases.
    """
    ids = {case["id"] for case in results["cases"]}
    before = [case for case in baseline["cases"] if case["id"] in ids]
    passed_before = {case["id"] for case in before if case["passed"]}
    got_worse = [
        case
        for case in results["cases"]
        if case["id"] in passed_before and not case["passed"]
    ]
    return {"passed": len(passed_before), "total": len(before), "got_worse": got_worse}


# ---------------------------------------------------------------- running the cases


def run_cases(cases: list[dict]) -> list[dict]:
    """Run and grade the cases one after the other."""
    case_results = []
    for number, case in enumerate(cases, start=1):
        print(f"\n=== [{number}/{len(cases)}] {case['id']}: {case.get('title', '')} ===")
        case_start = time.monotonic()
        try:
            result = grade_case(case, run_case(case))
        except Exception as error:
            # One broken case must not stop the run.
            result = crashed(case, error)
        case_results.append(result)
        print(
            f"=== {case['id']}: {'PASS' if result['passed'] else 'FAIL'} ({time.monotonic() - case_start:.0f}s) ==="
        )
    return case_results


def run_child(category: str, cases: list[dict]) -> None:
    """A child runs its one category, one case after the other, and saves the results."""
    case_results = run_cases(cases)
    PARTS_DIR.mkdir(parents=True, exist_ok=True)
    (PARTS_DIR / f"{category}.json").write_text(
        json.dumps(case_results, indent=2, default=str)
    )


def run_in_parallel(cases: list[dict]) -> list[dict]:
    """Start one child process per category, wait for all of them, merge their results.

    Processes, not threads: config/database.py has one shared connection, and the booking
    tools open transactions on it. Each process imports the app and gets its own connections.
    """
    shutil.rmtree(PARTS_DIR, ignore_errors=True)
    PARTS_DIR.mkdir(parents=True)

    categories = list(dict.fromkeys(case["category"] for case in cases))  # in order, no duplicates
    children = []
    for category in categories:
        count = sum(case["category"] == category for case in cases)
        log = open(PARTS_DIR / f"{category}.log", "w")
        # sys.executable is the python uv started, so the child has the same packages.
        # It gets our os.environ, so it is already on the evals database.
        process = subprocess.Popen(
            # -u: print straight to the log, so `tail -f` shows progress as it happens
            [sys.executable, "-u", __file__, "--category", category, "--child"],
            stdout=log,
            stderr=subprocess.STDOUT,
            cwd=ROOT,
        )
        children.append((category, process, log))
        print(f"started {category} ({count} cases), log: evals/results/parts/{category}.log")

    for category, process, log in children:
        process.wait()
        log.close()
        print(f"{category} finished")

    # Merge. A category with no results file crashed outside the case loop.
    by_id = {}
    for category in categories:
        part_file = PARTS_DIR / f"{category}.json"
        if part_file.exists():
            for result in json.loads(part_file.read_text()):
                by_id[result["id"]] = result
        else:
            error = RuntimeError(
                f"the {category} process crashed, see evals/results/parts/{category}.log"
            )
            for case in cases:
                if case["category"] == category:
                    by_id[case["id"]] = crashed(case, error)

    return [by_id[case["id"]] for case in cases]  # the same order as the cases


# ---------------------------------------------------------------- main

# How a run works:
# 0. point the app at the evals database and reseed it (top of this file)
# 1. read the flags
# 2. load the test cases from evals/cases/
# 3. run each case through the real app, as the patient and as the front desk.
#    A full run starts one child process per category: the categories run at the
#    same time, the cases inside a category one after the other.
# 4. grade each case with its code checks and judge checks
# 5. add up the score, total and per category
# 6. print the scorecard
# 7. save the run as json
# 8. save it as the baseline, or compare with the baseline
# 9. write the HTML report and open it
# 10. exit with code 1 if a case got worse than the baseline (fails CI)


def main() -> None:
    # 1. the flags
    parser = argparse.ArgumentParser(description="Run the clinic assistant evals.")
    parser.add_argument("--category", help="only run evals/cases/<category>.json")
    parser.add_argument("--case", help="only run the case with this id")
    parser.add_argument(
        "--baseline", action="store_true", help="also save this run as the baseline"
    )
    parser.add_argument(
        "--child",
        action="store_true",
        help="internal: the parallel run uses it to run one category and save its results",
    )
    args = parser.parse_args()

    # 2. the test cases from evals/cases/
    cases = load_cases(args.category, args.case)
    started_at = datetime.now()
    start = time.monotonic()

    # 3 and 4. run each case through the real app, then grade it
    if args.child:
        run_child(args.category, cases)
        return
    if args.category or args.case:
        case_results = run_cases(cases)  # one by one, in this process
    else:
        case_results = run_in_parallel(cases)  # one child process per category

    # 5. the score: the total and per category
    seconds = time.monotonic() - start
    results = {
        "run_id": started_at.strftime("%Y-%m-%d_%H-%M-%S"),
        "started_at": started_at.strftime("%Y-%m-%d %H:%M"),
        "duration": f"{int(seconds // 60)}m {int(seconds % 60)}s",
        "passed": sum(case["passed"] for case in case_results),
        "total": len(case_results),
        "categories": score_by_category(case_results),
        "cases": case_results,
    }

    # 6. the scorecard
    print_scorecard(results)

    # 7. save the run
    RESULTS_DIR.mkdir(exist_ok=True)
    run_file = RESULTS_DIR / f"{results['run_id']}.json"
    run_file.write_text(json.dumps(results, indent=2, default=str))
    print(f"\nSaved {run_file.relative_to(ROOT)}")

    # 8. save it as the baseline, or compare with the baseline
    comparison = None
    if args.baseline:
        BASELINE_FILE.write_text(json.dumps(results, indent=2, default=str))
        print(f"Saved as the baseline: {BASELINE_FILE.relative_to(ROOT)}")
    elif BASELINE_FILE.exists():
        comparison = compare_with_baseline(
            results, json.loads(BASELINE_FILE.read_text())
        )
        print(
            f"\nBaseline: {comparison['passed']}/{comparison['total']} -> "
            f"now: {results['passed']}/{results['total']}"
        )
        for case in comparison["got_worse"]:
            print(f"  got worse: {case['id']}: {case['title']}")

    # 9. the HTML report, opened in the browser
    html_file = write_html_report(results, comparison)
    print(f"\nReport: {html_file}")
    webbrowser.open(html_file.as_uri())

    # 10. fail the run (exit code 1) if a case that passed in the baseline fails now,
    # so a CI pipeline stops before the change is merged
    if comparison and comparison["got_worse"]:
        sys.exit(1)


if __name__ == "__main__":
    main()