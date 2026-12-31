from guard.triage import ReviewQueue, policies, replay, compare_orders
from guard.replay_audit import validate, metrics
import pytest


def test_priority_uses_only_seen_information():
    queue = ReviewQueue()

    def review(claim, value):
        return queue.reason(claim, dict(route="visual", label="match", number=value))

    assert review("甲 4 V 下电流为 1 A。", "1.0") == "视觉一致仍需核原页"
    assert review("甲 6 V 下电流为 2 A。", "2") == "视觉一致仍需核原页"
    assert review("甲 4 V 下电流为 2 A。", "2") == "同一字段多值获通过"
    assert review("乙 转速为 80 转/分钟。", "10000000") == "一致但数值矛盾"
    assert review("无法解析", "99") == "无法核对数值"
    assert review("甲 电流为 1 A。", "") == "无法核对数值"


def test_public_replay_and_duplicate_integrity():
    rows = [r for r in validate() if r["arm"] == "desk"]
    desk = replay(rows)
    assert len(desk) == 288
    assert metrics(desk)["false_pass"] == 43
    assert [(len(q), metrics(q)["false_pass"]) for q in policies(desk).values()] == [
        (22, 21),
        (40, 33),
        (66, 43),
        (204, 43),
    ]
    plans = policies(desk)
    pool = plans["全部视觉一致"]
    assert compare_orders(pool, plans["矛盾或多值等"]) == dict(
        n=40, errors=33, forward=17, reverse=31, expected=26.06
    )
    assert compare_orders(pool, [])["reverse"] == 0
    assert compare_orders([], [])["expected"] == 0
    with pytest.raises(ValueError, match="inconsistent repeat"):
        replay(rows + [dict(rows[0], number="changed")])


def test_local_output_has_review_reason_without_changing_answers(monkeypatch, tmp_path):
    from guard import reuse_review as cli

    path = tmp_path / "sample"
    path.write_bytes(b"test")
    monkeypatch.setattr(cli.kb, "api", lambda *a, **kw: {"capabilities": ["vision"]})
    monkeypatch.setattr("guard.reuse.visual", lambda path: ("sample", ["page"]))
    answer = dict(label="match", number="1")
    monkeypatch.setattr("guard.reuse.infer", lambda *args: ([answer], {}))
    result = cli.run(path, "sample", "direct", [["转速为 2 转/分钟。"]])
    batch = result["batches"][0]
    assert batch["review_required"]
    assert batch["answers"][0]["review_reason"] == "一致但数值矛盾"
    assert "review_reason" not in answer
