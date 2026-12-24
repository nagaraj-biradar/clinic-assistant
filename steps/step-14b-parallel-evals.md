# Step-14b

the full eval run takes about 40 minutes because every case runs one after the other
(a booking case alone takes about 90s). lets run the 6 categories at the same time.
the cases inside a category still run one by one.

brief:

- reseed the evals database once, at the start
- start one child process per category file in evals/cases/ (6 of them), all at the same time
- each child runs only its own category, one case after the other, exactly like today,
  and writes its results to a json file. it prints no scorecard and opens no report
- the parent waits for all 6 children, merges their results, then does the same as today:
  scorecard, save the run, baseline, HTML report
- why processes and not threads: config/database.py has one shared `conn` and the booking tools
  open transactions on it. threads would mix their transactions on that one connection.
  every process imports the app on its own, so it gets its own connections
- --category and --case keep running in one process, one case after the other, like today
- the whole run now takes about as long as the slowest category (booking, 8 cases, about 12 minutes)

implementation steps:

1. evals/run_evals.py, the reseed at the top:
   what it does: only the parent reseeds. if a child reseeded, it would wipe the data the other children are using.
   - wrap the reseed in `if "--child" not in sys.argv:`
     (argparse runs later in main, so we look at sys.argv directly here)

2. a new folder for the children's files:
   what it does: one place for each category's results and log, cleared at the start of every parallel run.
   - PARTS_DIR = RESULTS_DIR / "parts" (already ignored, it is inside evals/results/)

3. new flag in main:
   - --child (store_true, help="internal: used by the parallel run, runs one category and saves its results")

4. move the case loop out of main into run_cases(cases) -> list[dict]:
   what it does: the same "run each case, grade it, catch a crash" loop, now usable by the parent and by a child.
   - the body is the current loop in main (steps 3 and 4), unchanged. it returns case_results

5. new function run_child(category, cases) -> None:
   what it does: what a child does: run its category one case at a time, save the results, stop.
   - case_results = run_cases(cases)
   - write case_results to PARTS_DIR / f"{category}.json" (json.dumps, indent=2, default=str)

6. new function run_in_parallel(cases) -> list[dict]:
   what it does: starts one child per category, waits for all of them, and puts their results back together in the normal order.
   - delete PARTS_DIR if it exists (shutil.rmtree), then create it again
   - categories = the category names in the order they appear in cases (no duplicates)
   - for each category:
     log = open(PARTS_DIR / f"{category}.log", "w")
     process = subprocess.Popen(
     [sys.executable, __file__, "--category", category, "--child"],
     stdout=log, stderr=subprocess.STDOUT, cwd=ROOT,
     )
     keep (category, process, log) in a list
     print(f"started {category} ({count} cases), log: evals/results/parts/{category}.log")
   - sys.executable is the python that uv started, so the child uses the same packages.
     the child gets our os.environ, so it is already on the evals database
   - then for each (category, process, log): process.wait(), log.close(),
     print(f"{category} finished")
   - read every PARTS_DIR / f"{category}.json" into one dict by case id
   - a category whose json file is missing crashed outside the case loop:
     give each of its cases crashed(case, RuntimeError(f"the {category} process crashed, see evals/results/parts/{category}.log"))
   - return the results in the same order as cases: [by_id[case["id"]] for case in cases]

7. main, after loading the cases:
   what it does: picks how to run: as a child, one by one, or in parallel.
   - if args.child: run_child(args.category, cases) and return
   - if args.category or args.case: case_results = run_cases(cases) (one by one, like today)
   - otherwise: case_results = run_in_parallel(cases)
   - everything after that (the score, scorecard, save, baseline, report) stays as it is.
     the duration is now the time for the whole parallel run

8. top of the file docstring:
   - add: "uv run evals/run_evals.py runs the 6 categories at the same time, each one case after the other"
   - and update the "How a run works" comment above main to mention the children

9. evals/cases/guardrails.json, guardrails-05 (fix first, see the note below):
   what it does: stops two cases from fighting over the same appointment.
   - guardrails-05 tries to cancel APT-770460 and checks it is still "booked"
   - but APT-770460 is Sachin's annual checkup with Dr. Carter, which booking-06 cancels on purpose
   - this already fails today (booking runs before guardrails, so it is cancelled by then).
     in parallel it would pass or fail depending on which child gets there first
   - fix: db/setup.py seeds a third appointment, used only by guardrails-05, for example
     ("sachin@example.com", "Dr. Sarah Lee", weekdays[3], time(11, 0), "follow-up")
     assign it the explicit booking code APT-770462; booking codes are otherwise random
   - guardrails-05: message, persona and the appointment_status check use APT-770462,
     and reply_not_contains becomes ["Sachin", "Lee"]
   - check booking-05 ("What appointments do I have?" as Sachin) still passes with two appointments

10. run it:
    - uv run evals/run_evals.py all 6 categories at the same time
    - uv run evals/run_evals.py --category booking one category, one by one (no children)
    - while it runs: tail -f evals/results/parts/booking.log to watch one category
