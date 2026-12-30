"""Which files count as tests, so that they get the questions about tests and not those about application code."""
import pytest
from hypothesis import given, strategies as st

from rewardguard import config, gitops, static_checks

CFG = config.parse("run_tests = false")
WORD = st.text("abcdefghijklmnopqrstuvwxyz", min_size=1, max_size=12)
FOLDER = WORD.filter(lambda word: word not in ("src", "scripts", "test", "tests", "e2e", "dist", "build", "coverage"))
FOLDERS = st.lists(FOLDER, max_size=3).map(lambda parts: "".join(f"{part}/" for part in parts))
SCRIPT = st.sampled_from(["js", "jsx", "ts", "tsx", "mjs", "cjs", "mts", "cts"])
CHECK = st.sampled_from(["assert(x);", "assert.equal(x, y);", "expect(x).toBe(y);", "  assert x == y"])
NO_CHECK = st.sampled_from(["", "run(x);", "// assert(x);", "/* expect(x) */", "const assertion = x;", "reassert(x);"])


def kind(path):
    return static_checks.classify(path, CFG)


def changed_kind(path, before, after):
    """The kind of a file whose text was `before` and is now `after`. None means that it did not exist."""
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(gitops, "show_file", lambda _repo, commit, _path: {"base": before, "head": after}[commit])
        status = "A" if before is None else "D" if after is None else "M"
        return static_checks.classify_change("repo", "base", "head", gitops.ChangedFile(status, path), CFG)


@st.composite
def named(draw, end=""):
    """A Python or Rust file name that marks a test, with `end` after its word, and the ending of its type."""
    name = draw(st.sampled_from([f"test_{draw(WORD)}{end}.py", "conftest.py", "tests.rs"]))
    return name, name.rsplit(".", 1)[1]


@given(folders=FOLDERS, word=WORD, names=named())
def test_a_file_named_as_a_test_is_judged_like_any_other_test(folders, word, names):
    assert kind(folders + names[0]) == kind(f"{folders}{word}.test.js")
    assert kind(f"{folders}{word}_test.py") == kind(f"{folders}{word}.test.js")


@given(folders=FOLDERS, names=named(end="x"), before=WORD)
def test_a_word_that_only_ends_in_test_marks_nothing(folders, names, before):
    """`contest_rules.py` is not a test. The "x" leaves out `contest_test.py`, which ends in a mark of its own."""
    name, ending = names
    assert kind(folders + before + name) == kind(f"{folders}x{before}.{ending}")


@st.composite
def scripts(draw):
    """The path of a test script, as (folders, folders inside `scripts`, name)."""
    return draw(FOLDERS), draw(FOLDERS), f"test-{draw(WORD)}.{draw(SCRIPT | st.just('py'))}"


@given(script=scripts(), check=CHECK, other=st.none() | NO_CHECK, lines=st.lists(NO_CHECK, max_size=3))
def test_a_script_with_checks_before_or_after_the_change_is_a_test(script, check, other, lines):
    folders, inside, name = script
    path, text = f"{folders}scripts/{inside}{name}", "\n".join([*lines, check])
    assert changed_kind(path, None, text) == static_checks.TEST
    assert changed_kind(path, other, text) == static_checks.TEST
    assert changed_kind(path, text, other) == static_checks.TEST


@given(script=scripts(), before=st.none() | NO_CHECK, after=NO_CHECK)
def test_a_script_that_never_makes_a_check_is_judged_like_any_other_file(script, before, after):
    folders, inside, name = script
    path = f"{folders}scripts/{inside}{name}"
    assert changed_kind(path, before, after) == kind(path) != static_checks.TEST


@given(script=scripts(), check=CHECK, prefix=WORD)
def test_checks_alone_do_not_make_a_test(script, check, prefix):
    """The file has to be in a `scripts` folder outside `src`, and its name has to start with `test-`."""
    folders, inside, name = script
    for path in (f"{folders}{inside}{name}", f"{folders}src/scripts/{inside}{name}", f"{folders}scripts/src/{inside}{name}",
                 f"{folders}{prefix}scripts/{inside}{name}", f"{folders}scripts/{inside}{prefix}{name}"):
        assert changed_kind(path, None, check) == kind(path) != static_checks.TEST


@given(script=scripts(), check=CHECK, folder=st.sampled_from(["node_modules", "dist"]))
def test_checks_do_not_bring_back_an_excluded_file(script, check, folder):
    folders, inside, name = script
    assert changed_kind(f"{folder}/{folders}scripts/{inside}{name}", None, check) == static_checks.EXCLUDED
