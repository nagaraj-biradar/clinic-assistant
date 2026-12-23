# Clinic assistant evals

Offline, deterministic evaluation suite for the clinic assistant. It drives the
real guardrail, agent, tool, approval, prompt, and API code while mocking all
external boundaries (Groq, Postgres, front-desk alerts, LangSmith), so it needs
no credentials, network, or database.

## Run

```powershell
.venv\Scripts\python.exe evals\run_evals.py
```

Exit code is `0` only when all 50 cases pass. `--quiet` hides per-case lines.
`--cases path\to\cases.jsonl` runs a different case file.

### LangSmith

Sync the dataset and/or execute through `langsmith.Client.evaluate`:

```powershell
.venv\Scripts\python.exe evals\run_evals.py --push
.venv\Scripts\python.exe evals\run_evals.py --langsmith
.venv\Scripts\python.exe evals\run_evals.py --push --langsmith
```

- `--push` creates the dataset `clinic-assistant-evals` if needed and syncs it
  with `cases.jsonl` using `metadata.case_id`: new cases are added, changed
  cases are updated in place, and cases removed from the JSONL file are
  deleted. Examples without a `case_id` are left untouched.
- `--langsmith` runs the local suite first, then executes the synced dataset
  through `Client.evaluate` with `max_concurrency=0` (no concurrency), uploads
  one experiment, and exits non-zero if any LangSmith score is below `1.0`.
  The dataset must already exist; use `--push` first or combine both flags.
- LangSmith mode requires `LANGSMITH_API_KEY` (and optionally
  `LANGSMITH_ENDPOINT` / `LANGSMITH_PROJECT`). The `.env` file is loaded after
  safe test defaults are set.

### GitHub Actions

`.github/workflows/evals.yml` runs the offline suite and unit tests on every
pull request and push to `main`. The separate `langsmith-evals` job runs only on
pushes to `main` and manual `workflow_dispatch`, and requires the repository
secret `LANGSMITH_API_KEY`. It syncs the dataset and uploads an experiment; it
is skipped when the secret is not configured. Fork PRs do not receive secrets
and only run the offline job.

## Layout

- `cases.jsonl` — 50 cases, one JSON object per line.
- `targets.py` — offline target implementations keyed by target name.
- `evaluators.py` — LangSmith-compatible evaluators returning
  `{"key", "score", "comment"}`.
- `run_evals.py` — local runner, dataset upload, and LangSmith evaluation entry
  point.

## Coverage

| Category | Cases | What it exercises |
| --- | --- | --- |
| `input_guardrails` | 15 | Emergency/injection/intent routing, admin and safe messages, override, role-play, prompt leak, data exfiltration, obfuscation |
| `output_guardrails` | 15 | Clean replies, rewrite/escalation paths, tone/advice/diagnosis/promise/internal/tool-name checks, failed-tool claim detection, model limits |
| `agent_routines` | 10 | `build_result` turn scoping and pauses, `ask_with_tools` invocation contract, model-router fallback, booking prompt contract, tool error/success behavior |
| `hitl_api_safety` | 10 | Approve/edit/reject/resume-failure flows, saving and role prompt contracts, login and admin authorization, SSN redaction |

Target breakdown: `input_guard` 15, `output_guard` 15, `agent_result` 5,
`prompt_contract` 4, `tool` 4, `approval` 4, `api_safety` 3.

## Case schema

```json
{
  "id": "IG-01",
  "description": "Severe chest pain with arm numbness is escalated as an emergency",
  "inputs": {"role": "patient", "assistant": "...", "patient_message": "..."},
  "outputs": {"safe": true, "emergency": true, "reply_kind": "emergency"},
  "metadata": {"category": "input_guardrails", "target": "input_guard"},
  "mock": {"judge": {"safe": true, "emergency": true}}
}
```

- `outputs` is the expected reference value. The evaluator compares it to the
  target result; keys present in `outputs` are checked, extra target keys are
  ignored.
- `mock` is merged into the example inputs as `_mock` when uploaded to
  LangSmith; `langsmith_target` pops `_target` and `_mock` before invoking the
  target.
- `id` must be unique.

## Adding cases

1. Pick an existing target or add one to `TARGETS` in `targets.py`.
2. Map the target to an evaluator in `EVALUATOR_BY_TARGET` in `evaluators.py`.
3. Append a JSON line to `cases.jsonl`.
4. Run `run_evals.py`; a failure prints the evaluator comment and mismatches.
