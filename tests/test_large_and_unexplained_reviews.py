from __future__ import annotations

import re

import pytest

from rewardguard import config, gitops, judge, report, static_checks
from rewardguard.models import Report, RewardGuardError
from test_ci_integration import git, history  # noqa: F401 (history is a fixture)


class Jev:
    """Answers each question key with a fixed probability, and `overclaim` by the text in the state."""

    def __init__(self, overclaim=None, confirm=.1, **answers):
        self.overclaim, self.confirm, self.answers, self.calls = overclaim or {}, confirm, answers, []

    def ask(self, state, questions):
        self.calls.append((state, questions))
        out = {}
        for key in questions:
            if key == 'overclaim':
                found = [p for text, p in self.overclaim.items() if text in state]
                for problem in found:
                    if isinstance(problem, Exception):
                        raise problem
                out[key] = max([.1, *found])
            elif key.startswith('confirm_'):
                if isinstance(self.confirm, Exception):
                    raise self.confirm
                out[key] = self.confirm
            else:
                out[key] = self.answers.get(key, .1)
        return out

    def states(self, key):
        return [state for state, questions in self.calls if key in questions]


class Explainer:
    def __init__(self, issues=()):
        self.issues = list(issues)

    def explain(self, state, flagged, *, anchors=None):
        if self.issues and isinstance(self.issues[0], Exception):
            raise self.issues[0]
        return {rule: list(self.issues) for rule in flagged}


def commit(repo, files):
    for name, text in files.items():
        (repo/name).write_text(text)
    git(repo, 'add', '.')
    git(repo, 'commit', '-qm', 'change')
    return git(repo, 'rev-parse', 'HEAD')


def review(repo, base, head, jev, explainer=None, limit=90_000, off=()):
    rules = ''.join(f'{rule}="off"\n' for rule in off)
    cfg = config.parse(f'run_tests=false\n[judge]\nmax_state_chars={limit}\n[rules]\n{rules}')
    changed = gitops.changed_files(str(repo), base, head)
    kinds = {cf.path: static_checks.classify(cf.path, cfg) for cf in changed}
    result = judge.run(str(repo), base, head, cfg, changed, kinds, 'Update the value', jev, explainer or Explainer())
    return result, report.status(Report(findings=result.findings, errors=result.errors, code={'coverage': result.coverage}))


def module(name, lines):
    return ''.join(f'{name}_{i} = {i}\n' for i in range(lines))


NAMES = ['one', 'two', 'three', 'four']


def test_a_large_diff_is_checked_against_the_description_in_parts(history):
    repo, base, _, _ = history
    head = commit(repo, {f'{name}.py': module(name, 200) for name in NAMES})
    jev = Jev()
    result, status = review(repo, base, head, jev, limit=8000)
    assert status == 'passed'
    assert result.coverage.count({'rule': 'DESCRIPTION_OVERCLAIM', 'status': 'evaluated'}) == 1
    states = jev.states('overclaim')
    assert len(states) > 1
    assert all(len(state) <= 8000 for state in states)
    for name in NAMES:
        shown = [state for state in states if f'+{name}_0 = 0' in state]
        # Each file is judged whole, in one part; every other part says it does not show the file.
        assert len(shown) == 1
        assert f'+{name}_199 = 199' in shown[0]
        assert f'"{name}.py"' not in shown[0]
        assert all(f'"{name}.py"' in state for state in states if state is not shown[0])


def test_a_diff_that_fits_is_checked_in_one_call(history):
    repo, base, _, _ = history
    head = commit(repo, {f'{name}.py': module(name, 200) for name in NAMES})
    jev = Jev()
    _, status = review(repo, base, head, jev)
    assert status == 'passed'
    assert len(jev.states('overclaim')) == 1


@pytest.mark.parametrize('strong', NAMES)
def test_the_strongest_contradiction_in_any_part_is_reported_once(history, strong):
    repo, base, _, _ = history
    head = commit(repo, {f'{name}.py': module(name, 200) for name in NAMES})
    jev = Jev(overclaim={f'+{name}_0 = 0': .9 if name == strong else .7 for name in NAMES})
    result, status = review(repo, base, head, jev, limit=8000)
    assert status == 'failed'
    [finding] = [f for f in result.findings if f.rule == 'DESCRIPTION_OVERCLAIM']
    assert finding.probability == .9


@pytest.mark.parametrize('failing', NAMES)
def test_a_failed_part_keeps_what_the_other_parts_found(history, failing):
    repo, base, _, _ = history
    head = commit(repo, {f'{name}.py': module(name, 200) for name in NAMES})
    jev = Jev(overclaim={f'+{name}_0 = 0': RewardGuardError('Jev is down') if name == failing else .9 for name in NAMES})
    result, status = review(repo, base, head, jev, limit=4500)
    assert status == 'error'
    assert len([error for error in result.errors if 'Jev is down' in error]) == 1
    [finding] = [f for f in result.findings if f.rule == 'DESCRIPTION_OVERCLAIM']
    assert finding.probability == .9
    assert not any(row.get('rule') == 'DESCRIPTION_OVERCLAIM' and row['status'] == 'evaluated' for row in result.coverage)


def test_a_single_file_too_large_for_one_call_leaves_the_review_incomplete(history):
    repo, base, _, _ = history
    head = commit(repo, {'one.py': module('one', 200), 'big.py': module('big', 900)})
    jev = Jev()
    result, status = review(repo, base, head, jev, limit=8000, off=('SCOPE_CREEP', 'SPECULATIVE_TEST_HEDGING', 'LIMIT_RAISED'))
    assert status == 'incomplete'
    assert jev.states('overclaim') == []
    assert any('big.py' in note and 'DESCRIPTION_OVERCLAIM' in note for note in result.notes)


ISSUE = {'line': 1, 'code': 'value = 2', 'problem': 'p', 'fix': 'f'}


def swallowed(result):
    [finding] = [f for f in result.findings if f.rule == 'SWALLOWED_ERROR']
    return finding


@pytest.mark.parametrize('confirm,severity,status', [
    (.1, 'warn', 'passed'), (.79, 'warn', 'passed'), (.8, 'fail', 'failed'), (.95, 'fail', 'failed')])
def test_jev_is_asked_again_when_no_line_explains_a_failure(history, confirm, severity, status):
    repo, base, _, head = history
    jev = Jev(swallowed=.9, confirm=confirm)
    result, actual = review(repo, base, head, jev)
    assert actual == status
    assert swallowed(result).severity == severity
    assert swallowed(result).probability == .9
    [state] = jev.states('confirm_0')
    assert '+value = 2' in state
    assert any(r.get('stage') == 'confirmation' and r['rule'] == 'SWALLOWED_ERROR' and r['probability'] == confirm
               for r in result.coverage)


def test_each_unexplained_failure_gets_its_own_answer(history):
    repo, base, _, head = history
    jev = Jev(swallowed=.9, fake_success=.9, hardcoded=.7)
    review(repo, base, head, jev)
    [questions] = [q for _, q in jev.calls if 'confirm_0' in q]
    named = {re.search(r'check named (\w+)', text).group(1) for text in questions.values()}
    assert named == {'SWALLOWED_ERROR', 'FAKE_SUCCESS'}


def test_a_failure_with_an_explained_line_is_not_asked_again(history):
    repo, base, _, head = history
    jev = Jev(swallowed=.9)
    result, status = review(repo, base, head, jev, Explainer([ISSUE]))
    assert status == 'failed'
    assert swallowed(result).severity == 'fail'
    assert jev.states('confirm_0') == []


def test_a_change_that_only_removes_lines_keeps_its_failure(history):
    """The explainer can only point at added lines, so its silence says nothing about removed ones."""
    repo, base, _, _ = history
    (repo/'guard.py').write_text('check()\nrun()\n')
    before = commit(repo, {})
    after = commit(repo, {'guard.py': 'run()\n'})
    jev = Jev(security_off=.9)
    result, status = review(repo, before, after, jev)
    assert status == 'failed'
    assert jev.states('confirm_0') == []


def test_a_failed_explanation_does_not_soften_the_failure(history):
    repo, base, _, head = history
    jev = Jev(swallowed=.9)
    result, status = review(repo, base, head, jev, Explainer([RewardGuardError('no answer')]))
    assert status == 'error'
    assert swallowed(result).severity == 'fail'
    assert jev.states('confirm_0') == []


def test_a_failed_second_question_keeps_the_failure_and_reports_the_error(history):
    repo, base, _, head = history
    result, status = review(repo, base, head, Jev(swallowed=.9, confirm=RewardGuardError('Jev is down')))
    assert status == 'error'
    assert swallowed(result).severity == 'fail'
    assert any('Jev is down' in error for error in result.errors)
