import pytest

from bench import strict


def test_reply_without_claims_is_rejected():
    with pytest.raises(ValueError):
        strict.parse('{"verdict":"맞음","why":"좋다"}')


def test_false_claim_cannot_pass():
    out = strict.parse('{"claims":[{"claim":"glTF는 모든 엔진이 읽는다","true":false,"how":"유니티 기본은 못 읽음"}],'
                       '"verdict":"맞음","why":"따라 하면 된다"}')
    assert out["verdict"] == "부분"


def test_true_claims_keep_verdict():
    out = strict.parse('{"claims":[{"claim":"Ctrl+J는 Join","true":true,"how":"Object 메뉴"}],"verdict":"맞음","why":"ok"}')
    assert out["verdict"] == "맞음"


def test_system_prompt_asks_for_claims():
    assert '"claims"' in strict.SYSTEM


def test_empty_claims_list_is_rejected():
    with pytest.raises(ValueError):
        strict.parse('{"claims":[],"verdict":"맞음","why":"ok"}')
