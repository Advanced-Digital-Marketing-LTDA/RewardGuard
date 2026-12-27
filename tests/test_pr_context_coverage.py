"""Which pushes to the default branch cover the whole pull request they merge."""
from __future__ import annotations

import argparse
import json
import subprocess

import pytest

from rewardguard import pr_context


def git(repo, *args):
    return subprocess.run(['git', '-C', str(repo), *args], check=True, text=True, capture_output=True).stdout.strip()


def commit(repo, name):
    (repo / name).write_text(name)
    git(repo, 'add', name)
    git(repo, 'commit', '-qm', name)
    return git(repo, 'rev-parse', 'HEAD')


@pytest.fixture
def merged(tmp_path):
    """A two-commit PR merged after another change reached main, as named commits."""
    git(tmp_path, 'init', '-q', '-b', 'main')
    git(tmp_path, 'config', 'user.name', 't')
    git(tmp_path, 'config', 'user.email', 't@t.test')
    commits = {'pr_base': commit(tmp_path, 'base')}
    git(tmp_path, 'checkout', '-qb', 'feature')
    commits['first'] = commit(tmp_path, 'first')
    commits['pr_head'] = commit(tmp_path, 'second')
    git(tmp_path, 'checkout', '-q', 'main')
    commits['other'] = commit(tmp_path, 'other')
    git(tmp_path, 'merge', '-q', '--no-ff', '--no-edit', 'feature')
    commits['merge'] = git(tmp_path, 'rev-parse', 'HEAD')
    return tmp_path, commits


def resolve(merged, monkeypatch, tmp_path_factory, base, pr_head='pr_head'):
    repo, commits = merged
    event = tmp_path_factory.mktemp('event') / 'event.json'
    event.write_text(json.dumps({'before': commits[base]}))
    monkeypatch.setenv('GITHUB_EVENT_PATH', str(event))
    monkeypatch.setenv('GITHUB_REPOSITORY', 'owner/repo')
    pr = {'number': 1, 'title': 'Feature', 'body': 'Adds it.', 'state': 'closed', 'merged_at': '2026-01-01T00:00:00Z',
          'merge_commit_sha': commits['merge'], 'base': {'sha': commits['pr_base']}, 'head': {'sha': commits[pr_head]}}
    monkeypatch.setattr(pr_context, '_get', lambda repository, suffix: [pr])
    context = pr_context.resolve(argparse.Namespace(), repo=str(repo), base=commits[base], head=commits['merge'])
    return context.scope_complete, context.full_pr_diff


def test_a_merge_after_another_change_reached_main_covers_the_whole_pr(merged, monkeypatch, tmp_path_factory):
    assert resolve(merged, monkeypatch, tmp_path_factory, 'other') == (True, True)


@pytest.mark.parametrize('base, pr_head', [
    ('first', 'pr_head'),  # starts inside the PR, not at the main commit it was merged onto
    ('other', 'first'),    # merges a different commit than the PR's head
])
def test_any_other_interval_stays_partial(merged, monkeypatch, tmp_path_factory, base, pr_head):
    assert resolve(merged, monkeypatch, tmp_path_factory, base, pr_head) == (True, False)
