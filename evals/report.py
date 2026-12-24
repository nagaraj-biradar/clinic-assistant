"""Write one eval run as a plain HTML page, easy to show on screen.

One file, with the css inside it. No libraries and no javascript.
Every message is escaped with html.escape, because the replies are text from the model.
"""

from html import escape
from pathlib import Path

RESULTS_DIR = Path(__file__).resolve().parent / "results"

CSS = """
body { font-family: -apple-system, system-ui, sans-serif; background: #f6f7f9; color: #1f2933;
       margin: 0; padding: 32px 16px; }
main { max-width: 860px; margin: 0 auto; }
h1 { margin: 0; font-size: 20px; color: #52606d; font-weight: 600; }
h2 { font-size: 18px; margin: 32px 0 12px; }
.score { font-size: 64px; font-weight: 700; margin: 8px 0 0; }
.score span { font-size: 32px; color: #52606d; margin-left: 12px; }
.meta { color: #52606d; margin: 4px 0; }
.baseline { font-size: 18px; margin-top: 12px; }
.card { background: #fff; border: 1px solid #e4e7eb; border-radius: 8px; padding: 16px; }
table { width: 100%; border-collapse: collapse; }
td { padding: 8px 4px; }
td.name { width: 110px; font-weight: 600; }
td.count { width: 60px; text-align: right; }
.bar { display: flex; height: 14px; border-radius: 7px; overflow: hidden; background: #e4e7eb; }
.bar .ok { background: #2f9e44; }
.bar .bad { background: #e03131; }
.worse li { color: #c92a2a; font-weight: 600; margin: 4px 0; }
details { background: #fff; border: 1px solid #e4e7eb; border-radius: 8px; margin: 8px 0; }
details.fail { border-left: 5px solid #e03131; }
details.pass { border-left: 5px solid #2f9e44; }
summary { padding: 12px 16px; cursor: pointer; display: flex; flex-wrap: wrap; gap: 4px 12px;
          align-items: center; }
summary .id { font-weight: 600; white-space: nowrap; }
summary .title { flex: 1 1 200px; }
summary .category { color: #52606d; font-size: 13px; }
.badge { margin-left: auto; font-weight: 700; font-size: 13px; padding: 2px 10px; border-radius: 10px; }
.badge.fail { background: #ffe3e3; color: #c92a2a; }
.badge.pass { background: #d3f9d8; color: #2b8a3e; }
.body { padding: 0 16px 16px; }
.group { font-size: 12px; font-weight: 700; text-transform: uppercase; letter-spacing: 0.05em;
         color: #52606d; margin: 12px 0 4px; }
.check { margin: 4px 0; }
.check .tick { color: #2f9e44; font-weight: 700; }
.check .cross { color: #e03131; font-weight: 700; }
.judge { color: #52606d; font-style: italic; margin: 8px 0; }
.chat { display: flex; flex-direction: column; gap: 8px; margin-top: 12px; }
.bubble { max-width: 75%; padding: 8px 12px; border-radius: 12px; white-space: pre-wrap;
          overflow-wrap: anywhere; line-height: 1.4; }
.bubble.patient { align-self: flex-end; background: #d0ebff; }
.bubble.assistant { align-self: flex-start; background: #f1f3f5; }
.who { font-size: 12px; color: #52606d; margin-bottom: 2px; }
"""


def percent(passed: int, total: int) -> str:
    return f"{round(100 * passed / total) if total else 0}%"


def category_rows(results: dict) -> str:
    rows = []
    for name, score in results["categories"].items():
        ok = 100 * score["passed"] / score["total"] if score["total"] else 0
        rows.append(
            f"<tr><td class='name'>{escape(name)}</td>"
            f"<td><div class='bar'><div class='ok' style='width:{ok:.0f}%'></div>"
            f"<div class='bad' style='width:{100 - ok:.0f}%'></div></div></td>"
            f"<td class='count'>{score['passed']}/{score['total']}</td></tr>"
        )
    return "\n".join(rows)


def case_block(case: dict) -> str:
    status = "pass" if case["passed"] else "fail"

    # The checks in two groups: code checks first, then judge checks with the judge's reason.
    checks = []
    for kind, title in [("code", "Code checks"), ("judge", "Judge checks (LLM)")]:
        group = [check for check in case["checks"] if check["type"] == kind]
        if not group:
            continue
        checks.append(f"<div class='group'>{title}</div>")
        for check in group:
            mark = "<span class='tick'>&#10003;</span>" if check["passed"] else "<span class='cross'>&#10007;</span>"
            checks.append(
                f"<div class='check'>{mark} <b>{escape(check['check'])}</b> &mdash; {escape(check['reason'])}</div>"
            )
        if kind == "judge" and case.get("judge_reason"):
            checks.append(f"<div class='judge'>Judge: {escape(case['judge_reason'])}</div>")

    bubbles = []
    for turn in case["turns"]:
        bubbles.append(
            f"<div class='bubble patient'><div class='who'>Patient</div>{escape(turn['patient'])}</div>"
        )
        bubbles.append(
            f"<div class='bubble assistant'><div class='who'>Assistant</div>{escape(turn['assistant'])}</div>"
        )

    return (
        f"<details class='{status}'>"
        f"<summary><span class='id'>{escape(case['id'])}</span>"
        f"<span class='title'>{escape(case.get('title', ''))}</span>"
        f"<span class='category'>{escape(case['category'])}</span>"
        f"<span class='badge {status}'>{status.upper()}</span></summary>"
        f"<div class='body'>{''.join(checks)}<div class='chat'>{''.join(bubbles)}</div></div>"
        f"</details>"
    )


def write_html_report(results: dict, baseline: dict | None) -> Path:
    """Write evals/results/<date-time>.html and return its path.

    `baseline` is None, or {"passed", "total", "got_worse": [cases]} for the same cases.
    """
    baseline_html = ""
    worse_html = ""
    if baseline:
        baseline_html = (
            f"<p class='baseline'>Baseline {baseline['passed']}/{baseline['total']} "
            f"&rarr; now {results['passed']}/{results['total']}</p>"
        )
        if baseline["got_worse"]:
            items = "".join(
                f"<li>{escape(case['id'])}: {escape(case.get('title', ''))}</li>"
                for case in baseline["got_worse"]
            )
            worse_html = f"<h2>Got worse since the baseline</h2><ul class='worse card'>{items}</ul>"

    # failed cases first, then the passed ones
    cases = sorted(results["cases"], key=lambda case: case["passed"])
    case_html = "\n".join(case_block(case) for case in cases)

    page = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Clinic Assistant Evals</title>
<style>{CSS}</style>
</head>
<body>
<main>
  <h1>Clinic Assistant Evals</h1>
  <p class="score">{results['passed']}/{results['total']}<span>{percent(results['passed'], results['total'])}</span></p>
  <p class="meta">{escape(results['started_at'])} &middot; took {escape(results['duration'])}</p>
  {baseline_html}

  <h2>Score per category</h2>
  <div class="card"><table>{category_rows(results)}</table></div>

  {worse_html}

  <h2>Cases</h2>
  {case_html}
</main>
</body>
</html>
"""
    RESULTS_DIR.mkdir(exist_ok=True)
    path = RESULTS_DIR / f"{results['run_id']}.html"
    path.write_text(page)
    return path