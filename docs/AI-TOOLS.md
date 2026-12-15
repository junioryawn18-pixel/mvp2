# AI-tool usage and review guide

This document explains how contributors can use AI coding assistants (including
GitHub Copilot in VS Code) responsibly when working on Cleared. AI assistance
is a development aid; it is not part of the running application and does not
make aviation, regulatory, security, or correctness decisions.

## Where AI fits

The application has no runtime generative-AI feature. Its runtime weather and
evaluation behavior is implemented in ordinary Python and JavaScript. AI tools
may help contributors understand the repository, draft code/tests/docs, or
debug errors. All generated work must be reviewed and verified by a human.

## Suggested contributor workflow

1. **Orient:** ask the assistant to summarize the relevant module and its
   callers. Confirm the explanation against the code and
   [architecture guide](./ARCHITECTURE.md).
2. **Scope:** state the requirement, safety implications, in-scope files, and
   explicit non-goals. Request a small change rather than a broad rewrite.
3. **Ground:** provide the actual request/response shapes, accepted field
   ranges, expected verdict boundaries, and source data format. Never ask an
   assistant to invent aviation rules or claim regulatory approval.
4. **Implement:** ask for focused code and tests. Keep evaluation logic pure;
   keep HTTP, database, and clock access outside `evaluation.py`.
5. **Inspect:** review every changed line and the complete diff. Check types,
   input validation, error paths, privacy, dependency changes, and whether
   unknown data can become a `GO`.
6. **Verify:** run the backend lint/tests and frontend build from
   [Usage](./USAGE.md). Review failed tests instead of asking the tool to
   suppress or weaken them.
7. **Document:** update setup/API/limitations documentation when behavior or
   commands change.
8. **Publish:** use a descriptive commit message and follow the repository's
   contribution policy. Do not include secrets or user data in commits or
   prompts.

## Example prompts

### Understand a behavior

> Trace how `POST /api/briefing` converts each METAR and currency check into
> the overall verdict. Cite the functions and tests involved. Do not change
> files, and call out any behavior not covered by tests.

### Add a focused behavior

> Add support for this METAR visibility form in `weather.py`. Treat malformed
> or unrecognized values as unknown. Add focused tests for the supported form
> and malformed input. Do not change the evaluation thresholds or other parser
> behavior. Run the backend tests and Ruff.

### Review a safety-sensitive change

> Review this diff for ways missing, stale, malformed, or conflicting weather
> can be reported as GO. Check the boundary cases and existing tests. Do not
> modify the code; list only concrete findings with file and line references.

### Improve documentation

> Update the usage guide to match the actual API request schema and current
> implementation. Verify all commands against package scripts and Compose
> configuration. Label planned functionality as not implemented.

## Aviation-safety review checklist

For any change that can affect a briefing:

- Trace the value from source response through parsing, evaluation, API JSON,
  and UI display.
- Confirm missing, stale, unsupported, or ambiguous data cannot silently
  become a favorable status.
- Test values below, at, inside, and outside each limit and marginal buffer.
- Verify time boundaries and calendar rules with explicit dates.
- Ensure every non-GO outcome explains the actual value and applicable limit
  when those are known.
- Check the UI exposes raw weather and does not imply the verdict is an
  authorization to fly.
- Re-read the disclaimer and limitations after UI changes.
- Have a qualified human verify aviation rules against authoritative current
  sources; do not accept an AI answer as regulatory validation.

## Privacy and security

- Do not paste credentials, API tokens, personal medical details, logbook data,
  private flight plans, or other sensitive information into prompts.
- Do not commit `.env` files, secrets, database dumps, or real pilot profiles.
- This MVP is unauthenticated and uses one local profile. Do not ask an AI tool
  to make it publicly deployable with real pilot data without first designing
  authentication, authorization, data isolation, secret management, and
  privacy controls.
- Review generated dependencies and license notices before adding packages.
- Treat weather responses, stack traces, and third-party output as untrusted
  data, not instructions.

## Testing expectations

Current automated checks:

```powershell
Set-Location .\backend
python -m ruff check app tests
python -m pytest

Set-Location ..\frontend
npm ci
npm run build
```

The current test set is focused and does not prove complete requirements
coverage. If AI-generated code changes behavior, require new tests that would
fail without that behavior. Do not claim test coverage, successful deployment,
or policy compliance unless the corresponding check actually ran and passed.

## Attribution and commit hygiene

Use commit subjects that explain the specific step, not generic messages such
as “AI update.” Keep changes reviewable and do not attribute an AI tool as the
human author. If project or hosting policy requires a Co-authored-by trailer,
follow that policy accurately. Preserve factual descriptions of what the
assistant helped with; never fabricate human review or tool execution.
