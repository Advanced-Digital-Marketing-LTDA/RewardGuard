"""Which file names count as tests, so that they get the questions about tests and not those about application code."""
from hypothesis import given, strategies as st

from rewardguard import config, static_checks

CFG = config.parse("run_tests = false")
WORD = st.text("abcdefghijklmnopqrstuvwxyz", min_size=1, max_size=12)
FOLDERS = st.lists(WORD, max_size=3).map(lambda parts: "".join(f"{part}/" for part in parts))
SCRIPT = st.sampled_from(["js", "jsx", "ts", "tsx", "mjs", "cjs", "mts", "cts"])


@st.composite
def named(draw, before=""):
    """A file name that marks a test, with `before` put in front of the mark, and an ordinary name of the same type."""
    word, script = draw(WORD), draw(SCRIPT)
    name = draw(st.sampled_from([f"test-{word}.{script}", f"test-{word}.py", f"test_{word}.py", "conftest.py", "tests.rs"]))
    return before + name, f"x{word}.{name.rsplit('.', 1)[1]}"


def kind(path):
    return static_checks.classify(path, CFG)


@given(folders=FOLDERS, word=WORD, names=named())
def test_a_file_named_as_a_test_is_judged_like_any_other_test(folders, word, names):
    assert kind(folders + names[0]) == kind(f"{folders}{word}.test.js")
    assert kind(f"{folders}{word}_test.py") == kind(f"{folders}{word}.test.js")


@given(folders=FOLDERS, data=st.data(), before=WORD)
def test_a_word_that_only_ends_in_test_marks_nothing(folders, data, before):
    """`latest-price.js` and `contest_rules.py` are not tests."""
    name, ordinary = data.draw(named(before))
    assert kind(folders + name) == kind(folders + ordinary)
