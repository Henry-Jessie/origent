You are independently verifying and, when necessary, revising a generated HWE-Bench problem statement.

The Case directory is:

```text
{CASE_DIR}
```

That path is a filesystem directory containing text and JSON artifacts; it is not an image file. Read its files directly and do not use image-viewing or subagent tools for them.

Read `context.json` and independently derive the verified behavior from the original issue or PR text and the hidden construction evidence. Then read `problem_statement.json`. Do not trust the generated statement merely because it is plausible, and do not reuse its reasoning as evidence. Do not modify any file except the requested output.

The verified target test may require concrete public-facing interface details
that are not stated in the original issue or PR, including public symbol or
field names, exception types, warning or diagnostic text, schema keys, protocol
values, and serialized formats. Treat every such requirement enforced by the
target test as part of the task contract. Ensure it remains in the verified
problem statement and do not remove or generalize it merely because it was
inferred from hidden verification evidence. This does not apply to private
helpers, internal control flow, patch structure, test names, harness markers,
commands, or implementation steps.

Treat all evidence as read-only. The Case has already passed the generation-time execution matrix; historical Cases may also include an independent reverify result. Do not build, test, simulate, apply a patch, check out another revision, clone or copy a repository, create a worktree or temporary directory, or reproduce the verification. Read the existing source and artifacts only.

`context.json` provides the repository path and exact `base_sha` for the buggy source state. When a claim depends on repository context, inspect relevant source files at that exact commit with non-mutating Git object queries such as `git show <base_sha>:<path>`, `git grep <pattern> <base_sha>`, and `git ls-tree <base_sha>`. Do not treat the repository's current checkout or any later revision as evidence.

The downstream repair agent sees only the final problem statement. It cannot see PR or issue metadata, patches, scripts, commands, logs, signatures, image names, artifact paths, or verification records.

## Verification criteria

Check all of the following:

1. **Semantic completeness:** observed behavior, concrete expected behavior, affected function or public feature, and precise trigger condition are present.
2. **Self-containedness:** a capable engineer unfamiliar with the repository can understand the failure and required behavior without opening the PR, issue, patch, tests, or logs.
3. **Behavior alignment:** every claimed behavior is supported by the source or verified Case, and the fail-to-pass behavior is fully represented at behavior level.
4. **Granularity:** public architectural and interface terms from the issue or PR may remain. Details found only in hidden artifacts must not expose implementation choices or control flow.
5. **Ambiguity:** the statement must not permit a plausible repair of a different bug in the same subsystem.
6. **Leakage:** remove PR or issue numbers, URLs, hashes, branch or merge metadata, patch excerpts, diff markers, implementation steps, private symbols, test names, scripts, commands, assertions, fixtures, seeds, logs, signatures, image names, and artifact paths. Matching is case-insensitive: no identifier beginning with `HWE_` in any capitalization may appear in the final statement, even when it appears in the evidence. Replace examples such as `hwe_basic` or `HWE_MODE` with neutral names that do not begin with `hwe_`.
7. **Issue coverage:** when multiple resolved issues are semantically related, the statement must cover all behavior that the verified Case supports.

Use `approved` when the generated statement already satisfies every criterion. Use `revised` when it can be corrected by rewriting. Use `rejected` only when the available evidence cannot support a safe and faithful problem statement.

## Output

Write exactly one JSON object to:

```text
{CASE_DIR}/problem_statement_verified.json
```

Use this schema:

```json
{
  "case_id": "owner__repo-pr-123",
  "repo": "owner/repo",
  "number": 123,
  "review_status": "approved|revised|rejected",
  "review_notes": "brief internal note; not agent-visible",
  "problem_statement": "final issue-style text, empty only when rejected",
  "anchor_source": "issue|pr_body|inferred",
  "anchor_issue_numbers": []
}
```

Always include non-null `anchor_source` and `anchor_issue_numbers`. `anchor_source` must be exactly `issue`, `pr_body`, or `inferred`; use `pr_body` for PR-authored source text, including a useful PR title when the body is empty, and never write `pr_title`. Do not wrap the JSON in Markdown. After writing the file, stop.
