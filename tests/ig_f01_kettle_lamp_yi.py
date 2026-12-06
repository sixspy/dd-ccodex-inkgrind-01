"""inkgrind-01 · 失败测乙：分散釜把未过线刮板涂成可出。

主链路「细度未达标禁放研磨出料」。分散釜的出料口（release-channel）放行前
必须核占用批次的刮板细度戳：刮板不到线，出料口保持关闭；
釜面板上的刮板刻度须如实显示未过线，不得涂成可出。
"""

AMBER_ID = 1  # 种子批次 IG-2401-A · 琥珀金 · 研磨中 · Hegman 5.5 未过线
KETTLE_NO = 1


def _occupy_kettle_with_amber(client, headers):
    """釜 1 登记一笔投料，使釜被 5.5 未过线的琥珀金批次占用。"""
    r = client.post(
        f"/api/kettles/{KETTLE_NO}/feed",
        headers=headers,
        json={
            "lot_id": AMBER_ID,
            "channel": "A",
            "wet_weight_g": 120.0,
            "solvent_reduction_g": 6.0,
            "same_pen_aligned": True,
        },
    )
    assert r.status_code == 200
    kettle = client.get(f"/api/kettles/{KETTLE_NO}", headers=headers).json()["kettle"]
    assert kettle["occupied_lot_id"] == AMBER_ID
    assert kettle["channel_a_open"] is False
    return kettle


def test_outlet_stays_closed_when_scrape_below_line(client, auth_headers):
    """釜被 5.5 批次占用时点出料口：必须 422，且出料口保持关闭。"""
    _occupy_kettle_with_amber(client, auth_headers)

    r = client.post(
        f"/api/kettles/{KETTLE_NO}/release-channel?channel=A",
        headers=auth_headers,
    )
    assert r.status_code == 422

    kettle = client.get(f"/api/kettles/{KETTLE_NO}", headers=auth_headers).json()["kettle"]
    assert kettle["channel_a_open"] is False  # 出料口保持关闭


def test_outlet_opens_after_scrape_passes(client, auth_headers):
    """刮板过线（Hegman≥7）后，同一出料口允许放行 —— 闸口认细度不认人。"""
    _occupy_kettle_with_amber(client, auth_headers)
    fin = client.post(
        f"/api/lots/{AMBER_ID}/fineness",
        headers=auth_headers,
        json={"hegman": 7.5},
    )
    assert fin.status_code == 200
    assert fin.json()["fineness_pass"] is True

    r = client.post(
        f"/api/kettles/{KETTLE_NO}/release-channel?channel=A",
        headers=auth_headers,
    )
    assert r.status_code == 200
    assert r.json()["kettle"]["channel_a_open"] is True


def test_kettle_panel_shows_truthful_scrape_scale(client, auth_headers):
    """分散釜面板须挂出占用批次的刮板刻度：5.5 未过线，不得涂成可出。"""
    _occupy_kettle_with_amber(client, auth_headers)

    kettle = client.get(f"/api/kettles/{KETTLE_NO}", headers=auth_headers).json()["kettle"]
    scrape = kettle.get("scrape")
    assert scrape is not None, "釜面板缺刮板刻度"
    assert scrape["lot_code"] == "IG-2401-A"
    assert scrape["hegman"] == 5.5
    assert scrape["passed"] is False
