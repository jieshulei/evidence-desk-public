from guard.specs import facts, review


def indexed(text):
    return list(facts({"rows": [{"page": 1, "text": text}]}))


def test_conditions_and_units():
    rows = indexed(
        "Music playtime with BT on and ANC off: Up to 60 hrs\nMusic playtime with BT on and ANC on: Up to 38 hrs\nWeight: 209 g\nCharging time: 1.5 hrs"
    )
    assert (
        review(rows, "蓝牙开启、降噪开启时音乐播放最长 60 小时")["label"] == "conflict"
    )
    assert review(rows, "音乐播放最长 60 小时")["label"] == "unknown"
    assert review(rows, "重量 0.209 kg")["label"] == "match"
    assert review(rows, "充电时间 90 分钟")["label"] == "match"
    assert review(rows, "充电时间 90 kg")["label"] == "unknown"
    assert review(rows, "包装重量 209 g")["label"] == "unknown"
    assert review(rows, "重量 209 g 且充电时间 90 分钟")["label"] == "unknown"


def test_reject_ambiguity():
    assert (
        review(indexed("Weight: 198 g\nWeight: 204 g"), "重量 198 g")["label"]
        == "unknown"
    )
    assert review(indexed("Weight: 1..3 g"), "重量 1 g")["label"] == "unknown"
    rows = indexed(
        "Electrical impedance: 450 Ohms\nRecommended load impedance: 1600 Ohms"
    )
    assert review(rows, "推荐负载阻抗是 450 Ω")["label"] == "conflict"
    assert review(rows, "推荐负载阻抗 450 Ω")["label"] == "conflict"
    assert review(rows, "阻抗 450 Ω")["label"] == "unknown"


def test_pair_fields_and_capacity():
    rows = indexed(
        "Form factor\nM.2 2230\nSequential read/write\n512GB – 2,400/1,300MB/s 1TB – 2,700/2,100MB/s"
    )
    assert review(rows, "M.2 2230 版 512GB 顺序写入 1300 MB/s")["label"] == "match"
    assert review(rows, "M.2 2230 版 512GB 顺序写入 2400 MB/s")["label"] == "conflict"
    assert review(rows, "M.2 2280 版 512GB 顺序写入 1300 MB/s")["label"] == "unknown"
    assert review(rows, "M.2 2230 版 512GB 顺序写入 1300 Mbps")["label"] == "unknown"


def test_wireless():
    rows = indexed(
        "Wireless: 2010 Mbps (5 GHz) + 280 Mbps (2.4 GHz)\n1× Gigabit WAN Port + 3 × Gigabit LAN Ports"
    )
    assert review(rows, "5 GHz 频段标称无线速率 280 Mbps")["label"] == "conflict"
    assert review(rows, "配有 3 个千兆 LAN 口")["label"] == "match"
    assert review(rows, "配有 3 个千兆 WAN 口")["label"] == "conflict"
