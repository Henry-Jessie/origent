#!/usr/bin/env python3
from __future__ import annotations

import argparse
import fnmatch
import json
import re
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class TestPathMatch:
    is_test: bool
    layer: str | None = None
    rule: str | None = None
    kind: str | None = None
    pattern: str | None = None
    normalized_path: str | None = None


Rule = dict[str, Any]


GLOBAL_RULES: list[Rule] = [{'name': 'global_test_directories',
  'kind': 'test_case',
  'patterns': ['test/**',
               'tests/**',
               'testing/**',
               '__tests__/**',
               'e2e/**',
               'spec/**',
               'specs/**',
               '*/test/**',
               '*/tests/**',
               '*/testing/**',
               '*/__tests__/**',
               '*/e2e/**',
               '*/spec/**',
               '*/specs/**',
               'test-*/**',
               'tests-*/**',
               '*-test/**',
               '*-tests/**',
               '*/test-*/**',
               '*/tests-*/**',
               '*/*-test/**',
               '*/*-tests/**',
               'testcases/**',
               '*/testcases/**',
               '*testcases/**',
               'integration_tests/**',
               '*/integration_tests/**',
               'integration-tests/**',
               '*/integration-tests/**']},
 {'name': 'global_test_file_names',
  'kind': 'test_case',
  'patterns': ['*.test.*',
               '*.spec.*',
               '*_test.*',
               '*_tests.*',
               '*-test.*',
               '*-tests.*',
               'test_*.*',
               'test-*.*']},
 {'name': 'global_test_fixtures',
  'kind': 'fixture',
  'patterns': ['testdata/**',
               'fixtures/**',
               '*/testdata/**',
               '*/fixtures/**',
               'test_data/**',
               '*/test_data/**',
               'testresources/**',
               '*/testresources/**',
               '__snapshots__/**',
               '*/__snapshots__/**']}]


LANGUAGE_RULES: dict[str, list[Rule]] = {'c': [{'name': 'c_test_sources',
        'kind': 'test_case',
        'patterns': ['test*.c',
                     'test*.h',
                     '*_test.c',
                     '*_tests.c',
                     '*_test.h',
                     '*_tests.h',
                     '*_test_*.c',
                     '*_test_*.h',
                     'testsuite/**',
                     '*/testsuite/**']},
       {'name': 'c_test_build_files', 'kind': 'test_config', 'patterns': ['cmake/test/**', '*/cmake/test/**']}],
 'c++': [{'name': 'cpp_test_sources',
          'kind': 'test_case',
          'patterns': ['test*.cc',
                       'test*.cpp',
                       'test*.cxx',
                       '*_test.cc',
                       '*_test.cpp',
                       '*_test.cxx',
                       '*_tests.cc',
                       '*_tests.cpp',
                       '*_tests.cxx',
                       '*_test_*.cc',
                       '*_test_*.cpp',
                       '*_test_*.cxx',
                       '*_unittest.cc',
                       '*_unittest.cpp',
                       '*_gtest.cc',
                       '*_gtest.cpp']},
         {'name': 'cpp_test_directories',
          'kind': 'test_case',
          'patterns': ['unittests/**', '*/unittests/**', 'testsuite/**', '*/testsuite/**']}],
 'c#': [{'name': 'csharp_test_projects',
         'kind': 'test_case',
         'patterns': ['*test.cs', '*tests.cs', '*.tests/**', '*.test/**', '*/tests/**', '*/test/**', '*/src/test/**']}],
 'go': [{'name': 'go_test_files', 'kind': 'test_case', 'patterns': ['*_test.go', '*_tests.go']},
        {'name': 'go_test_support',
         'kind': 'test_support',
         'patterns': ['testdata/**',
                      '*/testdata/**',
                      'internal/testutil/**',
                      'internal/testutils/**',
                      '*/internal/testutil/**',
                      '*/internal/testutils/**',
                      '*/testutil/**',
                      '*/testutils/**',
                      '*testutil*.go']}],
 'java': [{'name': 'java_test_sources',
           'kind': 'test_case',
           'patterns': ['*test.java',
                        '*tests.java',
                        '*it.java',
                        '*itcase.java',
                        '*testcase.java',
                        '*/src/test/**',
                        '*/src/it/**',
                        'src/test/**',
                        'src/it/**']},
          {'name': 'java_test_support',
           'kind': 'test_support',
           'patterns': ['*tester.java',
                        '*testsupport.java',
                        '*testsupport*.java',
                        '*testlib/**',
                        '*/testlib/**',
                        'src/testfixtures/**',
                        '*/src/testfixtures/**',
                        'src/test/resources/**',
                        '*/src/test/resources/**',
                        'config/pitest-suppressions/**']},
          {'name': 'java_test_config', 'kind': 'test_config', 'patterns': ['config/*-test.*']}],
 'javascript': [{'name': 'javascript_test_sources',
                 'kind': 'test_case',
                 'patterns': ['*.test.js',
                              '*.spec.js',
                              '*.test.jsx',
                              '*.spec.jsx',
                              '*.test.mjs',
                              '*.spec.mjs',
                              '*.test.cjs',
                              '*.spec.cjs',
                              'cypress/**',
                              '*/cypress/**']},
                {'name': 'javascript_test_config',
                 'kind': 'test_config',
                 'patterns': ['jest.config.*',
                              'jest.*.config.*',
                              'vitest.config.*',
                              'vitest.*',
                              'playwright.config.*',
                              'cypress.config.*',
                              'karma.conf.*']}],
 'typescript': [{'name': 'typescript_test_sources',
                 'kind': 'test_case',
                 'patterns': ['*.test.ts',
                              '*.spec.ts',
                              '*.test.tsx',
                              '*.spec.tsx',
                              '*.test.mts',
                              '*.spec.mts',
                              '*.test.cts',
                              '*.spec.cts',
                              'cypress/**',
                              '*/cypress/**']},
                {'name': 'typescript_test_config',
                 'kind': 'test_config',
                 'patterns': ['tsconfig.test.json',
                              '*/tsconfig.test.json',
                              'jest.config.*',
                              'vitest.config.*',
                              'vitest.*',
                              'playwright.config.*',
                              'cypress.config.*']}],
 'python': [{'name': 'python_test_sources',
             'kind': 'test_case',
             'patterns': ['test_*.py', '*_test.py', 'tests.py', '*/tests.py']},
            {'name': 'python_test_support',
             'kind': 'test_support',
             'patterns': ['*_testing.py', 'testing_*.py', 'testing_utils.py', '*/testing_utils.py', '_testing.py', '*/_testing.py']},
            {'name': 'python_test_config',
             'kind': 'test_config',
             'patterns': ['conftest.py', '*/conftest.py', 'pytest.ini', 'tox.ini', 'noxfile.py']}],
 'ruby': [{'name': 'ruby_test_sources',
           'kind': 'test_case',
           'patterns': ['*_test.rb', '*_spec.rb', 'test/**', 'spec/**', '*/test/**', '*/spec/**']}],
 'php': [{'name': 'php_test_sources',
          'kind': 'test_case',
          'patterns': ['*test.php', '*tests.php', 'tests/**', '*/tests/**']},
         {'name': 'php_test_config',
          'kind': 'test_config',
          'patterns': ['phpunit.xml', 'phpunit.xml.dist', '*/phpunit.xml', '*/phpunit.xml.dist']}],
 'rust': [{'name': 'rust_test_sources',
           'kind': 'test_case',
           'patterns': ['test_*.rs', '*_test.rs', '*_tests.rs', 'tests/**', '*/tests/**']},
          {'name': 'rust_test_snapshots',
           'kind': 'fixture',
           'patterns': ['snapshots/**', '*/snapshots/**', '*.snap', '*.stderr', '*.stdout']}],
 'kotlin': [{'name': 'kotlin_test_sources',
             'kind': 'test_case',
             'patterns': ['*test.kt', '*tests.kt', '*spec.kt', '*it.kt', 'src/test/**', '*/src/test/**']}],
 'scala': [{'name': 'scala_test_sources',
            'kind': 'test_case',
            'patterns': ['*test.scala',
                         '*tests.scala',
                         '*spec.scala',
                         '*suite.scala',
                         'src/test/**',
                         '*/src/test/**']}],
 'swift': [{'name': 'swift_test_sources',
            'kind': 'test_case',
            'patterns': ['tests/**', '*/tests/**', '*tests.swift', '*test.swift']}]}


REPO_RULES: dict[str, list[Rule]] = {'libsdl-org/sdl': [{'name': 'sdl_platform_tests',
                     'kind': 'test_case',
                     'patterns': ['visualc/sdl_test/**',
                                  'visualc-gdk/sdl_test/**',
                                  'xcode/sdltest/**']},
                    {'name': 'sdl_hidapi_test_files',
                     'kind': 'test_case',
                     'patterns': ['src/hidapi/**/test*',
                                  'src/hidapi/**/hidtest*',
                                  'src/hidapi/**/hidapitester*']}],
 'grpc/grpc-go': [{'name': 'grpc_go_repo_tests',
                   'kind': 'test_case',
                   'patterns': ['internal/grpctest/**', '*/grpc_testing/**']}],
 'react-hook-form/react-hook-form': [{'name': 'react_hook_form_mock_files',
                                      'kind': 'fixture',
                                      'patterns': ['src/__mocks__/**']},
                                     {'name': 'react_hook_form_typetest_fixtures',
                                      'kind': 'fixture',
                                      'patterns': ['src/__typetest__/__fixtures__/**']}],
 'doctrine/dbal': [{'name': 'doctrine_dbal_phpunit_workflows',
                    'kind': 'test_config',
                    'patterns': ['.github/workflows/phpunit-*.yml']}],
 'asciidoctor/asciidoctor': [{'name': 'asciidoctor_cucumber_features',
                              'kind': 'test_case',
                              'patterns': ['features/**']}],
 'labstack/echo': [{'name': 'echo_fixture_resources',
                    'kind': 'fixture',
                    'patterns': ['_fixture/**', '_fixtures/**']}],
 'concourse/concourse': [{'name': 'concourse_test_helpers',
                          'kind': 'test_support',
                          'patterns': ['atc/testhelpers/**',
                                       'atc/db/dbtest/**',
                                       'integration/internal/flytest/**']}]}


LANGUAGE_ALIASES = {
    "c++": "c++",
    "cpp": "c++",
    "cxx": "c++",
    "cc": "c++",
    "c#": "c#",
    "csharp": "c#",
    "js": "javascript",
    "jsx": "javascript",
    "ts": "typescript",
    "tsx": "typescript",
    "py": "python",
    "golang": "go",
    "rs": "rust",
}


def normalize_path(path: str) -> str:
    value = path.replace("\\", "/").strip()
    while value.startswith("./"):
        value = value[2:]
    if value.startswith("a/") or value.startswith("b/"):
        value = value[2:]
    return value.lstrip("/")


def normalize_language(language: str | None) -> str | None:
    if not language:
        return None
    value = language.strip().lower()
    return LANGUAGE_ALIASES.get(value, value)


def normalize_repo(repo: str | None) -> str | None:
    if not repo:
        return None
    return repo.strip().lower()


def pattern_matches(path_lower: str, pattern: str) -> bool:
    pattern_lower = pattern.lower()
    if fnmatch.fnmatchcase(path_lower, pattern_lower):
        return True
    basename = path_lower.rsplit("/", 1)[-1]
    return "/" not in pattern_lower and fnmatch.fnmatchcase(basename, pattern_lower)


def match_rules(path: str, rules: list[Rule], layer: str) -> TestPathMatch | None:
    path_lower = path.lower()
    for rule in rules:
        for pattern in rule.get("patterns", []):
            if pattern_matches(path_lower, pattern):
                return TestPathMatch(
                    is_test=True,
                    layer=layer,
                    rule=rule["name"],
                    kind=rule.get("kind", "test_case"),
                    pattern=pattern,
                    normalized_path=path,
                )
        for regex in rule.get("regexes", []):
            if re.search(regex, path, flags=re.IGNORECASE):
                return TestPathMatch(
                    is_test=True,
                    layer=layer,
                    rule=rule["name"],
                    kind=rule.get("kind", "test_case"),
                    pattern=regex,
                    normalized_path=path,
                )
    return None


def classify_path(path: str, *, repo: str | None = None, language: str | None = None) -> TestPathMatch:
    normalized_path = normalize_path(path)
    repo_key = normalize_repo(repo)
    language_key = normalize_language(language)

    if repo_key and repo_key in REPO_RULES:
        match = match_rules(normalized_path, REPO_RULES[repo_key], "repo")
        if match:
            return match

    if language_key and language_key in LANGUAGE_RULES:
        match = match_rules(normalized_path, LANGUAGE_RULES[language_key], "language")
        if match:
            return match

    match = match_rules(normalized_path, GLOBAL_RULES, "global")
    if match:
        return match

    return TestPathMatch(is_test=False, normalized_path=normalized_path)


def is_test_path(path: str, *, repo: str | None = None, language: str | None = None) -> bool:
    return classify_path(path, repo=repo, language=language).is_test


def iter_patch_file_chunks(patch_text: str) -> list[tuple[str | None, str]]:
    chunks: list[tuple[str | None, str]] = []
    current: list[str] = []
    current_path: str | None = None

    def flush() -> None:
        if current:
            chunks.append((current_path, "".join(current)))

    for line in patch_text.splitlines(keepends=True):
        if line.startswith("diff --git "):
            flush()
            current = [line]
            current_path = path_from_diff_header(line)
        else:
            current.append(line)
            if current_path is None:
                parsed = path_from_file_header(line)
                if parsed:
                    current_path = parsed
    flush()
    return chunks


def path_from_diff_header(line: str) -> str | None:
    match = re.match(r"diff --git a/(.*?) b/(.*?)\s*$", line)
    if not match:
        return None
    old_path, new_path = match.groups()
    chosen = new_path if new_path != "/dev/null" else old_path
    return normalize_path(chosen)


def path_from_file_header(line: str) -> str | None:
    if line.startswith("+++ b/"):
        return normalize_path(line[6:].strip())
    if line.startswith("--- a/"):
        return normalize_path(line[6:].strip())
    return None


def split_patch_by_test_paths(
    patch_text: str,
    *,
    repo: str | None = None,
    language: str | None = None,
) -> dict[str, Any]:
    test_chunks: list[str] = []
    gold_chunks: list[str] = []
    files: list[dict[str, Any]] = []
    for path, chunk in iter_patch_file_chunks(patch_text):
        match = classify_path(path or "", repo=repo, language=language)
        row = asdict(match)
        row["path"] = path
        files.append(row)
        if match.is_test:
            test_chunks.append(chunk)
        else:
            gold_chunks.append(chunk)
    return {
        "test_patch": "".join(test_chunks),
        "gold_patch": "".join(gold_chunks),
        "files": files,
        "test_file_count": sum(1 for row in files if row["is_test"]),
        "gold_file_count": sum(1 for row in files if not row["is_test"]),
    }


def load_paths(path: Path) -> list[str]:
    values: list[str] = []
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            text = line.strip()
            if not text:
                continue
            if text.startswith("{"):
                row = json.loads(text)
                value = row.get("path") or row.get("filename") or row.get("file")
                if value:
                    values.append(str(value))
            else:
                values.append(text)
    return values


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Classify changed paths as test patch or gold patch files.")
    parser.add_argument("--repo", default=None)
    parser.add_argument("--language", default=None)
    parser.add_argument("--path", action="append", default=[])
    parser.add_argument("--paths-file", type=Path, default=None)
    parser.add_argument("--patch-file", type=Path, default=None)
    parser.add_argument("--jsonl", action="store_true")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    if args.patch_file:
        result = split_patch_by_test_paths(
            args.patch_file.read_text(encoding="utf-8"),
            repo=args.repo,
            language=args.language,
        )
        print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
        return

    paths = list(args.path)
    if args.paths_file:
        paths.extend(load_paths(args.paths_file))

    rows = [asdict(classify_path(path, repo=args.repo, language=args.language)) for path in paths]
    if args.jsonl:
        for row in rows:
            print(json.dumps(row, ensure_ascii=False, sort_keys=True))
    else:
        print(json.dumps(rows, ensure_ascii=False, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
