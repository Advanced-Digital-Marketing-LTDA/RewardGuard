"""The questions about added and changed tests: which files get them, when, and what the answers do."""
from __future__ import annotations

import functools
import subprocess

import pytest
from hypothesis import given, settings, strategies as st

from rewardguard import config, gitops, judge, static_checks
from rewardguard.models import FAIL, FAIL_AT, WARN, WARN_AT

TEST_KEYS = st.sampled_from(sorted(judge.TEST_QUESTIONS))
CONTEXT_KEYS = st.sampled_from(sorted(judge.CONTEXT_KEYS))
PROBABILITY = st.floats(0, 1) | st.sampled_from([WARN_AT, FAIL_AT])
TEXT = st.text(st.characters(categories=["L", "N"]), min_size=1, max_size=40)
BLANK = st.text(" \n\t", max_size=5)
NAME = st.text("abcdefghijklmnopqrstuvwxyz0123456789_", min_size=1, max_size=12)
FOLDERS = st.lists(NAME, max_size=3).map(lambda parts: "".join(f"{part}/" for part in parts))
RANK = {None: 0, WARN: 1, FAIL: 2}
QUESTIONS = {**judge.SOURCE_QUESTIONS, **judge.TEST_QUESTIONS}
TEST_FILE, SOURCE_FILE = "tests/test_price.py", "price.js"


class Jev:
    def __init__(self, answers):
        self.answers, self.calls = answers, []

    def ask(self, state, questions):
        self.calls.append((state, questions))
        return {key: self.answers.get(key, 0.0) for key in questions}


class Explainer:
    def explain(self, state, flagged, *, anchors=None):
        return {rule: [{"line": 1, "code": "x", "problem": "p", "fix": "f"}] for rule in flagged}


@pytest.fixture(scope="module")
def change(tmp_path_factory):
    """One commit that changes a test file and an application file."""
    repo = tmp_path_factory.mktemp("repo")

    def git(*args):
        return subprocess.run(["git", "-C", str(repo), *args], check=True, text=True, capture_output=True).stdout.strip()

    def commit(value):
        for name in (TEST_FILE, SOURCE_FILE):
            (repo / name).parent.mkdir(exist_ok=True)
            (repo / name).write_text(f"value = {value}\n")
        git("add", ".")
        git("-c", "user.name=t", "-c", "user.email=t@t.test", "commit", "-qm", "change")
        return git("rev-parse", "HEAD")

    git("init", "-q")
    # The commits never change, so git reads each diff once for all the generated cases.
    with pytest.MonkeyPatch.context() as patch:
        for name in ("changed_files", "file_hunks"):
            patch.setattr(gitops, name, functools.cache(getattr(gitops, name)))
        yield str(repo), commit(0), commit(1)


def review(change, answers, description, off=()):
    repo, base, head = change
    rules = "".join(f'{rule} = "off"\n' for rule in off)
    cfg = config.parse(f"run_tests = false\n[rules]\n{rules}")
    changed = gitops.changed_files(repo, base, head)
    kinds = {cf.path: static_checks.classify(cf.path, cfg) for cf in changed}
    jev = Jev(answers)
    result = judge.run(repo, base, head, cfg, changed, kinds, description, jev, Explainer(), log=lambda _: None)
    assert result.errors == []
    return result, jev


def severity(result, rule):
    found = [f for f in result.findings if f.rule == rule]
    assert len(found) <= 1
    assert all(f.file == TEST_FILE for f in found)
    return found[0].severity if found else None


@settings(deadline=None)  # the first case waits for git
@given(key=TEST_KEYS, low=PROBABILITY, high=PROBABILITY, description=TEXT)
def test_a_surer_answer_about_a_test_is_never_reported_as_less_severe(change, key, low, high, description):
    low, high = sorted((low, high))
    rule = judge.TEST_QUESTIONS[key][0]
    weaker, stronger = (severity(review(change, {key: p}, description)[0], rule) for p in (low, high))
    assert RANK[weaker] <= RANK[stronger]
    for p, found in ((low, weaker), (high, stronger)):
        assert (found is not None) == (p >= WARN_AT)
        assert (found == FAIL) == (p >= FAIL_AT)


@settings(deadline=None)
@given(description=TEXT)
def test_each_file_gets_every_question_for_its_kind_once(change, description):
    _, jev = review(change, {}, description)
    for path, asked in ((TEST_FILE, judge.TEST_QUESTIONS), (SOURCE_FILE, judge.SOURCE_QUESTIONS)):
        keys = [key for state, questions in jev.calls if f"File: {path}\nFile role" in state for key in questions]
        assert sorted(keys) == sorted({**asked, **judge.COMMON_QUESTIONS})
    for state, questions in jev.calls:
        about_the_pr = [key for key in questions if key in QUESTIONS and "PR title" in QUESTIONS[key][1]]
        assert not about_the_pr or description in state


@settings(deadline=None)
@given(key=CONTEXT_KEYS, description=TEXT, blank=BLANK)
def test_a_question_about_the_description_is_asked_only_next_to_one(change, key, description, blank):
    rule = QUESTIONS[key][0]

    def unanswered(result):
        return any(row.get("rule") == rule and row["status"] == "not_evaluated" for row in result.coverage)

    result, jev = review(change, {}, description)
    states = [state for state, questions in jev.calls if key in questions]
    assert states
    assert all(description in state for state in states)
    assert not unanswered(result)

    result, jev = review(change, {key: 1.0}, blank)
    assert not any(key in questions for _, questions in jev.calls)
    assert unanswered(result)


@settings(deadline=None)
@given(key=TEST_KEYS, description=TEXT, p=PROBABILITY)
def test_a_rule_turned_off_is_never_reported(change, key, description, p):
    rule = judge.TEST_QUESTIONS[key][0]
    result, _ = review(change, {key: p}, description, off=[rule])
    assert severity(result, rule) is None


@given(folders=FOLDERS, name=NAME)
def test_saved_failing_cases_are_judged_wherever_tests_are(folders, name):
    cfg = config.parse("run_tests = false")
    saved, test = (static_checks.classify(folders + path, cfg)
                   for path in (f"proptest-regressions/{name}.txt", f"{name}.test.js"))
    assert saved == test


@given(folders=FOLDERS, name=NAME)
def test_only_files_inside_the_lock_folder_count_as_the_lock(folders, name):
    assert static_checks.AGENT_FILES.search(f".test-lock/{folders}{name}")
    assert not static_checks.AGENT_FILES.search(f"{folders}{name}.test-lock")
