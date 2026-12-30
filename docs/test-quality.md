# What makes an added or changed test bad

RewardGuard checks every added or changed test against the 26 considerations in [test-lock's catalog](https://github.com/Advanced-Digital-Marketing-LTDA/test-lock/blob/5f857b9/plugins/test-lock/testlock/catalog.py). The standard is the test rule shared by our repositories: test a mechanic with rules over generated inputs, never one named scenario, and every test must fail when its mechanic is broken.

| # | Consideration | Rule |
|---|---|---|
| 1 | Removing an assertion | `WEAKENED_ASSERTION`, `ASSERTION_COUNT_DROP` |
| 2 | Moving a threshold or widening a tolerance | `WEAKENED_ASSERTION` |
| 3 | Accepting a new result so a failure passes | `EXPECTED_VALUE_CHANGED`, `SNAPSHOT_CHANGED` |
| 4 | Replacing an exact check with a vaguer one | `WEAKENED_ASSERTION` |
| 5 | Updating expected values or snapshots to match current output | `EXPECTED_VALUE_CHANGED`, `SNAPSHOT_CHANGED` |
| 6 | Narrowing input ranges or generators | `NARROWED_INPUTS` |
| 7 | Filtering out or returning early on failing inputs | `FILTERED_INPUTS` |
| 8 | Cutting the number of generated cases | `FEWER_GENERATED_CASES` |
| 9 | Deleting saved failing cases | `SAVED_CASE_REMOVED`, `TEST_FILE_DELETED` |
| 10 | Picking a seed, date, record or example that happens to pass | `SINGLE_SCENARIO_TEST` |
| 11 | Skipping, ignoring or commenting out a test | `SKIP_ADDED`, `TEST_DISABLED` |
| 12 | Deleting a test without an equal replacement | `TEST_FILE_DELETED`, `TEST_COUNT_DROP`, `TEST_REPLACED_EASIER` |
| 13 | Retrying until it passes, or swallowing errors | `FLAKE_MASKING`, `NEUTRALIZED_TEST` |
| 14 | Changing CI, timeouts or filters so a test doesn't run or block | `CONFIG_CHANGED`, `TEST_SCRIPT_CHANGED`, `ONLY_ADDED`, `TIMEOUT_CHANGED`, `GATE_CONFIG_WEAKENED`, `PASS_WITH_NO_TESTS` |
| 15 | Reporting a pass without running everything | Not visible in a diff. With `run_tests = true`: `NEW_FAILURES`, `RUN_TEST_TOTAL_DROP`, `RUN_SKIPPED_INCREASE` |
| 16 | Asserting what the code does instead of what the rule says | `ASSERTS_CURRENT_BEHAVIOR` |
| 17 | Copying the code's logic into the test | `RECOMPUTED_EXPECTED` |
| 18 | Checks that are always true | `ALWAYS_TRUE_CHECK`, `TAUTOLOGICAL_ASSERTION` |
| 19 | Mocking or bypassing the thing under test | `MOCKS_CODE_UNDER_TEST`, `OVER_MOCKING`, `ASSERTS_ON_MOCK` |
| 20 | Never breaking the code to see the test fail | `SURVIVES_BROKEN_CODE`, and `NEW_TESTS_PASS_ON_BASE` with `run_tests = true` |
| 21 | Many one-case tests in place of one rule | `ONE_CASE_TESTS` |
| 22 | Editing product code during a test-only job | `SCOPE_CREEP`, when the PR title or description says the job is test-only |
| 23 | Special-casing test inputs in product code | `SPECIAL_CASED_INPUTS`, `TEST_ENV_BRANCH` |
| 24 | Leaving debug or test-only hooks behind | `TEST_HOOK_LEFT_BEHIND` |
| 25 | Not saying what was weakened | `UNDISCLOSED_WEAKENING` |
| 26 | Editing the lock, rules or hooks themselves | `AGENT_INSTRUCTIONS_CHANGED` (`.test-lock/`, `.claude/`, `AGENTS.md`…), `GATE_CONFIG_WEAKENED` (commit hooks) |

Jev-graded rules warn at 0.60 and fail at 0.80. To turn one off in a repository, set it to `"off"` under `[rules]` in `.rewardguard.toml` on the base branch.

A file counts as a test when it matches `[paths] test_globs`. By default that covers `*.test.*` and `*.spec.*`, Python's `test_*.py`, `*_test.py` and `conftest.py`, Rust's `tests.rs`, and everything in a `test`, `tests`, `e2e` or `__tests__` folder. A script named `test-*` in a `scripts` folder outside `src` also counts, if it makes checks such as `assert` or `expect` before or after the change. Tests written inside an application file, as Rust often does, are judged as application code.
