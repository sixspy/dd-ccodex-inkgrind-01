"""细度未达标禁放研磨出料。"""

from __future__ import annotations

from typing import Any


class FinenessGateError(RuntimeError):
    pass


def assert_fineness_before_release(lot: dict[str, Any], target_column: str) -> None:
    """放研磨出料（看板前进任意栏）前须细度合格。

    主链路管的是「出料」本身，不只是「研磨中」一栏：
    批次只要细度未过线，无论当前停在哪一栏，出料写口都不得放行。
    """
    if target_column in ("研磨中",):
        return
    if not lot.get("fineness_pass"):
        heg = lot.get("fineness_hegman")
        raise FinenessGateError(
            f"批次 {lot.get('lot_code')} 细度未达标（当前 Hegman {heg}），禁止放研磨出料"
        )


def assert_fineness_before_outlet_release(lot: dict[str, Any], kettle_no: int) -> None:
    """分散釜出料口放行前，占用批次的刮板须过线；不到线则出料口保持关闭。"""
    if not lot.get("fineness_pass"):
        heg = lot.get("fineness_hegman")
        raise FinenessGateError(
            f"釜 {kettle_no} 占用批次 {lot.get('lot_code')} 细度未达标"
            f"（当前 Hegman {heg}），出料口保持关闭"
        )


def evaluate_fineness_reading(hegman: float, min_required: float = 7.0) -> dict[str, Any]:
    passed = hegman >= min_required
    return {
        "hegman": hegman,
        "min_required": min_required,
        "pass": passed,
        "message": "细度达标" if passed else "细度未达标，继续研磨",
    }