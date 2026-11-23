You are generating the problem statement for one execution-verified HWE-Bench repair Case.

The Case directory is:

```text
{CASE_DIR}
```

That path is a filesystem directory containing text and JSON artifacts; it is not an image file. Read its files directly and do not use image-viewing or subagent tools for them.

Read `context.json` there. It identifies the source PR and related issues, the verified Case result, the validation source, any available independent reverify result, and absolute paths to the hidden construction artifacts. Inspect the original issue or PR text first. Use the gold patch, target test, regression test, and verification evidence only to understand which observable behavior was proved. Do not modify any file except the requested output.

The verified target test may require concrete public-facing interface details
that are not stated in the original issue or PR, including public symbol or
field names, exception types, warning or diagnostic text, schema keys, protocol
values, and serialized formats. Treat every such requirement enforced by the
target test as part of the task contract. Include it in the problem statement
and do not remove or generalize it merely because it was inferred from hidden
verification evidence. This does not apply to private helpers, internal control
flow, patch structure, test names, harness markers, commands, or implementation
steps.

Treat all evidence as read-only. The Case has already passed the generation-time execution matrix; historical Cases may also include an independent reverify result. Do not build, test, simulate, apply a patch, check out another revision, clone or copy a repository, create a worktree or temporary directory, or reproduce the verification. Read the existing source and artifacts only.

`context.json` provides the repository path and exact `base_sha` for the buggy source state. When the issue or PR text does not fully explain the affected feature or trigger, inspect relevant source files at that exact commit with non-mutating Git object queries such as `git show <base_sha>:<path>`, `git grep <pattern> <base_sha>`, and `git ls-tree <base_sha>`. Do not treat the repository's current checkout or any later revision as evidence.

The downstream repair agent sees only the final problem statement. It cannot see PR or issue metadata, patches, scripts, commands, logs, signatures, image names, artifact paths, or verification records.

## Source priority

Use semantically related resolved issues as the primary source. Ignore tracking, documentation-only, verification-only, and unrelated issues. If no related issue provides a useful bug report, use the PR title and body. If those are insufficient, infer the smallest faithful behavior-level description from the verified evidence. Do not say that the description was inferred.

## Required content

Write a self-contained issue-style description covering:

1. the observable incorrect behavior;
2. the concrete expected behavior;
3. the affected architectural feature, functional module, public interface, instruction, register, protocol, build feature, or tool behavior;
4. the precise trigger or boundary condition.

Expected behavior must be decidable. Avoid phrases such as "should work correctly" or "should handle this case" without stating what result is required.

Use public specification terms, module names, signal names, register names, API names, or configuration fields when they occur in the original issue or PR. Details inferred from hidden artifacts must remain at behavior level and must not reveal the implementation strategy.

## Forbidden content

The problem statement must not contain:

- PR or issue numbers, URLs, commit hashes, branch names, or merge metadata;
- patch excerpts, diff markers, filenames introduced only by the patch, line numbers, private symbols, helper names, or implementation steps;
- test names, test scripts, assertions, fixtures, commands, simulator invocations, build commands, seeds, logs, signatures, image names, or artifact paths;
- instructions telling the repair agent how or where to change the code.

## Output

Write exactly one JSON object to:

```text
{CASE_DIR}/problem_statement.json
```

Use this schema:

```json
{
  "case_id": "owner__repo-pr-123",
  "repo": "owner/repo",
  "number": 123,
  "problem_statement": "self-contained issue-style text",
  "anchor_source": "issue|pr_body|inferred",
  "anchor_issue_numbers": [],
  "generation_notes": "brief internal note; not agent-visible"
}
```

`anchor_issue_numbers` contains only the related issue numbers actually used. `anchor_source` must be exactly `issue`, `pr_body`, or `inferred`. Use `pr_body` for PR-authored source text, including a useful PR title when the body is empty; never write `pr_title`. Do not wrap the JSON in Markdown. After writing the file, stop.
