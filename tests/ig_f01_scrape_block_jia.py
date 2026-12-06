"""inkgrind-01 · 失败测甲：研磨看板服务在五点五时仍插入正式出料。

主链路「细度未达标禁放研磨出料」。甲写法口径：出料放行与刮板细度戳核验
收进同一数据库事务，细度不够则正式出料行（board_audit 看板移栏）零增，
且只承认看板出料写口这一条写径 —— 色样实验室不得另开一路把批次涂出研磨列。
"""

import backend.sqlite_boot as boot

AMBER_ID = 1  # 种子批次 IG-2401-A · 琥珀金 · 研磨中 · Hegman 5.5 未过线


def _lot(client, headers, lot_id=AMBER_ID):
    r = client.get(f"/api/lots/{lot_id}", headers=headers)
    assert r.status_code == 200
    return r.json()


def _release_rows(card):
    """正式出料行：看板移栏审计。"""
    return [a for a in card.get("audit", []) if a["detail"] == "看板移栏"]


def test_direct_outlet_closed_at_five_five(client, auth_headers):
    """刮板停在 5.5：直点出料口吃 422，批次留在研磨中，正式出料行零增。"""
    lot = _lot(client, auth_headers)
    assert lot["lot_code"] == "IG-2401-A"
    assert lot["board_column"] == "研磨中"
    assert lot["fineness_hegman"] == 5.5
    assert lot["fineness_pass"] is False
    before = len(_release_rows(lot))

    r = client.post(f"/api/lots/{AMBER_ID}/advance", headers=auth_headers, json={})
    assert r.status_code == 422

    after = _lot(client, auth_headers)
    assert after["board_column"] == "研磨中"
    assert len(_release_rows(after)) == before


def test_swatch_cannot_smuggle_subline_lot_out_of_grind(client, auth_headers):
    """第二写径封死：5.5 未过线批次不得在色样实验室生成比对卡，
    更不得被比对动作涂出研磨列（正确性口径只承认看板出料写口一条写径）。"""
    r = client.post(
        "/api/lab/swatch",
        headers=auth_headers,
        json={
            "lot_id": AMBER_ID,
            "target_l": 72.0,
            "target_a": 8.0,
            "target_b": 48.0,
            "measured_l": 72.1,
            "measured_a": 8.1,
            "measured_b": 47.9,
        },
    )
    assert r.status_code == 422

    after = _lot(client, auth_headers)
    assert after["board_column"] == "研磨中"  # 出料灯不得被点亮
    assert after["swatch"] is None  # 不应出现的比对卡
    assert _release_rows(after) == []


def test_board_outlet_still_closed_when_lot_smuggled_past_grind(client, auth_headers):
    """即便批次被夹带出研磨列，看板出料写口在 5.5 时仍不得插入正式出料：
    细度闸管的是「放研磨出料」这条主链路，不是只管研磨中一栏。"""
    db = boot.get_database()
    db.conn.execute("UPDATE ink_lots SET board_column='待色样比对' WHERE id=?", (AMBER_ID,))
    db.conn.execute(
        """
        INSERT INTO swatch_board(
            lot_id,target_l,target_a,target_b,measured_l,measured_a,measured_b,
            delta_e,compared_at,approved
        ) VALUES(?,?,?,?,?,?,?,?,?,?)
        """,
        (AMBER_ID, 72.0, 8.0, 48.0, 72.1, 8.1, 47.9, 0.17, "2026-12-06T06:00:00+00:00", 1),
    )
    db.conn.commit()

    lot = _lot(client, auth_headers)
    assert lot["board_column"] == "待色样比对"
    assert lot["fineness_pass"] is False
    before = len(_release_rows(lot))

    r = client.post(f"/api/lots/{AMBER_ID}/advance", headers=auth_headers, json={})
    assert r.status_code == 422

    after = _lot(client, auth_headers)
    assert after["board_column"] == "待色样比对"
    assert len(_release_rows(after)) == before  # 正式出料行零增
