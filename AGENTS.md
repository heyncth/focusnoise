# AGENTS.md — Working Agreement for Coding Agents

## 1. Context: read order
On session start, read in this order:
1. `docs/PRD.md` — what the product must do
2. `docs/TDD.md` — architecture, public API contracts, and data flow
3. `docs/IMPLEMENTATION_PLAN.md` — what to build next
4. Other `docs/` files only when the task touches them (`USER_STORIES.md`, `USER_FLOWS.md`, `TESTING.md`, `TECH_STACK.md`, `DECISIONS_LOG.md`)

Never implement from memory of a doc — re-read the relevant section.

Before implementing a task: restate what it must do and name the `verify:` command from the plan. If unclear, ask, don't guess.

## 2. Living-docs law
If code changes behavior, data shape, API contract, or tech stack:
1. Identify affected files in `docs/`.
2. Report them and get user approval BEFORE editing docs.
3. Re-run `python scripts/validate_ids.py` after edits.
Never let docs drift silently from code.

## 3. Task progress
- Mark `[x]` in `docs/IMPLEMENTATION_PLAN.md` only after the task's `verify:` passes and its output is shown.
- Never mark `[x]` on a red build or skipped verify.
- Use `[~]` for reframed tasks and `[-]` for skipped tasks, with a written reason, and report both to the user.
- Update plan checkboxes as a separate small commit or with the task's commit; keep commit units logical.

## 4. Git discipline
- Inspect `git status`, `git diff`, and recent log before committing.
- Stage only intended files. Never commit secrets, generated WAVs, or venv/build output.
- Commit only after verification passes; never commit if the verify is red.

## 5. When stuck (debug & search protocol)
1. Reproduce the error; read the full error and stack trace.
2. Check `docs/` (TDD, PRD, TESTING) for the intended behavior.
3. Fix from first principles; run the failing verify.
4. Still stuck — search official docs (Python, NumPy, sounddevice, soundfile, PortAudio), then GitHub issues, Stack Overflow, Reddit.
5. Still stuck — stop and report to the user: exact error, what you tried, what you found.
Never guess a fix and commit it without a passing verify.

## 6. Project commands
- Install (dev): `python -m pip install -e ".[dev]"`
- Test: `pytest -q`
- Benchmarks: `pytest -s benchmarks/test_bench_mixer.py`
- Validate docs: `python scripts/validate_ids.py`
- Build: `python -m build`

## 7. Hard constraints
- Offline only: package source must not import or call socket/HTTP/network modules. `sounddevice` stays lazy (imported only when live playback is opened); `soundfile` is only for decode fallback.
- No new runtime dependencies without a change request and approval. No bundled audio assets, GUI framework, or OS notification requests.
- Public API names, signatures, validation rules, and error types follow `docs/TDD.md` exactly; typed errors only at boundaries, no tracebacks from CLI for expected failures.
- Validate all untrusted input: paths, WAV headers, JSON, gains, sample rates, counts. Never write partial output files: use atomic temp+replace.
- Keep audio outputs finite and bounded; preserve the 44-byte RIFF header and byte-exact 16-bit mono trim guarantee.
- Do not mark tests as passed, skip checks, or loosen thresholds (spectral ±1.5 dB, limiter bounds, perf targets) without explicit user approval.
