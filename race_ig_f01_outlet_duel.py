#!/usr/bin/env python3
"""inkgrind-01 · 并发双请求脚本：两名研磨员同时点同一出料口。

对运行中的油墨研磨配色台（默认 http://127.0.0.1:13511，可用 INKGRIND_URL 覆盖）
同一批次同时提交两笔出料（POST /api/lots/{id}/advance），校验：

1. 细度过线批次：两笔出料只有一笔能放正式出料（另一笔 4xx），
   正式出料行（board_audit 看板移栏）只落一笔，批次只走一栏。
2. 刮板不到线（Hegman 5.5）批次：两笔都必须吃 422，正式出料行零增 ——
   出料口保持关闭。

用法：
    INKGRIND_URL=http://127.0.0.1:13511 python race_ig_f01_outlet_duel.py
退出码：0 = 口径正确；1 = 复现出双成功/未过线放行。
"""

from __future__ import annotations

import os
import sys
import threading
import time

import httpx

BASE = os.environ.get("INKGRIND_URL", "http://127.0.0.1:13511").rstrip("/")
USER = os.environ.get("INKGRIND_USER", "mixer01")
PASSWORD = os.environ.get("INKGRIND_PASSWORD", "mixer01")


def login(client: httpx.Client) -> dict[str, str]:
    r = client.post("/api/auth/login", json={"username": USER, "password": PASSWORD})
    r.raise_for_status()
    return {"Authorization": f"Bearer {r.json()['token']}"}


def make_lot(client: httpx.Client, headers: dict[str, str], code: str, hegman: float) -> int:
    r = client.post(
        "/api/lots",
        headers=headers,
        json={"lot_code": code, "hue_name": "琥珀金", "kettle_no": 2},
    )
    r.raise_for_status()
    lot_id = r.json()["id"]
    fin = client.post(f"/api/lots/{lot_id}/fineness", headers=headers, json={"hegman": hegman})
    fin.raise_for_status()
    return lot_id


def release_rows(client: httpx.Client, headers: dict[str, str], lot_id: int) -> list[dict]:
    r = client.get(f"/api/lots/{lot_id}", headers=headers)
    r.raise_for_status()
    card = r.json()
    return [a for a in card.get("audit", []) if a["detail"] == "看板移栏"], card


def duel(client: httpx.Client, headers: dict[str, str], lot_id: int) -> list[int]:
    """两名研磨员同时点同一出料口。"""
    statuses: list[int] = []
    barrier = threading.Barrier(2)

    def worker() -> None:
        barrier.wait()
        r = client.post(f"/api/lots/{lot_id}/advance", headers=headers, json={})
        statuses.append(r.status_code)

    t1 = threading.Thread(target=worker)
    t2 = threading.Thread(target=worker)
    t1.start()
    t2.start()
    t1.join()
    t2.join()
    return sorted(statuses)


def main() -> int:
    ok = True
    stamp = int(time.time())
    with httpx.Client(base_url=BASE, timeout=10.0) as client:
        headers = login(client)

        print(f"== 对决一：细度过线批次（Hegman 7.5）双路同点出料口 @ {BASE}")
        lot_id = make_lot(client, headers, f"IG-DUEL-P{stamp}", 7.5)
        before, _ = release_rows(client, headers, lot_id)
        statuses = duel(client, headers, lot_id)
        after, card = release_rows(client, headers, lot_id)
        gained = len(after) - len(before)
        print(f"   两路响应: {statuses} · 新增正式出料行: {gained} · 落栏: {card['board_column']}")
        if statuses.count(200) == 1 and gained == 1 and card["board_column"] == "待色样比对":
            print("   判定: 通过 —— 同一出料口只放一路")
        else:
            print("   判定: 失败 —— 两名研磨员同时点同一出料口却都成功")
            ok = False

        print("== 对决二：刮板不到线批次（Hegman 5.5）双路同点出料口")
        lot_id = make_lot(client, headers, f"IG-DUEL-F{stamp}", 5.5)
        before, _ = release_rows(client, headers, lot_id)
        statuses = duel(client, headers, lot_id)
        after, card = release_rows(client, headers, lot_id)
        gained = len(after) - len(before)
        print(f"   两路响应: {statuses} · 新增正式出料行: {gained} · 落栏: {card['board_column']}")
        if statuses == [422, 422] and gained == 0 and card["board_column"] == "研磨中":
            print("   判定: 通过 —— 刮板不到线，出料口保持关闭")
        else:
            print("   判定: 失败 —— 细度未达标仍放研磨出料")
            ok = False

    print("总结:", "口径正确" if ok else "主链路被击穿")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
