"""Downloaded answers are size-capped (security audit 2026-12-07). Nothing is downloaded: a fake answer is served."""

import io

from cleartogo.online import nat_fetch, taf_fetch
from cleartogo.online.nat_fetch import fetch_nat as REAL_FETCH_NAT  # before the conftest offline stubs
from cleartogo.online.taf_fetch import fetch_metars as REAL_FETCH_METARS
from cleartogo.online.taf_fetch import fetch_tafs as REAL_FETCH_TAFS


class Answer(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def test_a_huge_answer_is_refused():
    """A hostile or broken server cannot fill the memory with a huge answer."""
    big = b"[" + b" " * (taf_fetch.MAX_BYTES + 10) + b"]"
    res = REAL_FETCH_TAFS(["XAAA"], opener=lambda req, timeout: Answer(big))
    assert not res.tafs and any("too large" in e for e in res.errors)
    res = REAL_FETCH_METARS(["XAAA"], opener=lambda req, timeout: Answer(big))
    assert any("too large" in e for e in res.errors)
    big = b"[" + b" " * (nat_fetch.MAX_BYTES + 10) + b"]"
    res = REAL_FETCH_NAT(opener=lambda req, timeout: Answer(big))
    assert not res.items and any("too large" in e for e in res.errors)


def test_a_normal_answer_still_works():
    res = REAL_FETCH_TAFS(["XAAA"], opener=lambda req, timeout: Answer(b"[]"))
    assert not any("too large" in e for e in res.errors)
