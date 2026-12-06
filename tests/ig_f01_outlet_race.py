"""inkgrind-01 · 争用失败测：两名研磨员同时点同一出料口却都成功。

主链路「细度未达标禁放研磨出料」。同一批次的出料口同一时刻只许一路放行：
两笔并发出料，正式出料行（board_audit 看板移栏）只能落一笔；
刮板不到线的批次，两路都必须吃 422 —— 出料口保持关闭。
"""

import threading

import pytest
from fastapi import HTTPException

import backend.lot_board as lot_board
import backend.sqlite_boot as boot


def _make_releasable_lot(client, headers, lot_code):
    r = client.post(
        "/api/lots",
        headers=headers,
        json={"lot_code": lot_code, "hue_name": "琥珀金", "kettle_no": 2},
    )
    assert r.status_code == 200
    lot_id = r.json()["id"]
    fin = client.post(f"/api/lots/{lot_id}/fineness", headers=headers, json={"hegman": 7.5})
    assert fin.status_code == 200
    assert fin.json()["fineness_pass"] is True
    return lot_id


def _release_row_count(db, lot_id):
    row = db.conn.execute(
        "SELECT COUNT(*) AS c FROM board_audit WHERE lot_id=? AND detail='看板移栏'",
        (lot_id,),
    ).fetchone()
    return row["c"]


def _duel(lot_id, barrier=None):
    """两名研磨员同时点同一出料口：并发调用出料写口。"""
    db = boot.get_database()
    real_gate = lot_board.assert_fineness_before_release

    def rendezvous_gate(lot, target_column):
        if barrier is not None:
            try:
                barrier.wait(timeout=1.0)
            except threading.BrokenBarrierError:
                pass
        return real_gate(lot, target_column)

    if barrier is not None:
        lot_board.assert_fineness_before_release = rendezvous_gate
    try:
        statuses = []

        def worker():
            try:
                lot_board.advance_lot(lot_id, None, {"username": "mixer01"}, db)
                statuses.append(200)
            except HTTPException as exc:
                statuses.append(exc.status_code)

        t1 = threading.Thread(target=worker)
        t2 = threading.Thread(target=worker)
        t1.start()
        t2.start()
        t1.join()
        t2.join()
        return sorted(statuses)
    finally:
        lot_board.assert_fineness_before_release = real_gate


def test_outlet_duel_lets_exactly_one_discharge_through(client, auth_headers):
    """细度过线批次：两路并发出料只许一路成功，正式出料行只落一笔。

    屏障卡在细度闸上，保证两路都在对方落账前读到「研磨中」——
    没有原子放行时两路必然都成功。
    """
    lot_id = _make_releasable_lot(client, auth_headers, "IG-DUEL-01")
    db = boot.get_database()
    before = _release_row_count(db, lot_id)

    statuses = _duel(lot_id, barrier=threading.Barrier(2))

    assert statuses.count(200) == 1, f"两路同点出料口却都成功: {statuses}"
    assert _release_row_count(db, lot_id) == before + 1
    card = lot_board.lot_card(db.conn, lot_id)
    assert card["board_column"] == "待色样比对"  # 只走一栏，不得连跳


def test_outlet_duel_subline_scrape_keeps_outlet_closed(client, auth_headers):
    """刮板停在 5.5 的批次：两路并发出料都必须吃 422，正式出料行零增。"""
    lot_id = 1  # 种子琥珀金 · 研磨中 · Hegman 5.5
    db = boot.get_database()
    before = _release_row_count(db, lot_id)

    statuses = _duel(lot_id, barrier=threading.Barrier(2))

    assert statuses == [422, 422]
    assert _release_row_count(db, lot_id) == before
    card = lot_board.lot_card(db.conn, lot_id)
    assert card["board_column"] == "研磨中"


@pytest.fixture(autouse=True)
def _restore_gate():
    yield
    # 防屏障包装泄漏到其它用例
    from backend.cut_stubs.fineness_block_release import assert_fineness_before_release

    lot_board.assert_fineness_before_release = assert_fineness_before_release
