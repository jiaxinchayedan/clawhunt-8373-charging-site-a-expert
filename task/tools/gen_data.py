#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""生成合成案例数据：02-inputs/cases.csv 与 03-reference/assets/cases.js。

数据全部由本脚本按固定种子生成，不含任何真实客户或项目数据。
随机数用脚本内的 32 位线性同余发生器，不依赖 Python 版本，输出逐字节可复现。

用法（当前目录任意）：
    python tools/gen_data.py              # 写回 task/ 下的两个文件
    python tools/gen_data.py --out DIR    # 写到 DIR/02-inputs/cases.csv 与 DIR/03-reference/assets/cases.js
"""
from __future__ import annotations

import argparse
from pathlib import Path

SEED = 20266180  # 写死的种子：同一份脚本永远生成同一份 40 个案例

TASK_DIR = Path(__file__).resolve().parents[1]

# 行业与代号；每个行业 8 个案例，合计 40 个
INDUSTRIES = (("物流园", "L"), ("产业园", "P"), ("医院", "H"), ("高校", "U"), ("商场", "M"))
POWERS = (120, 180, 240, 300)  # 功率档（kW）

# 各行业的车位与日均时长取值区间（本单自定的区间；区间内按三角分布取值，峰值在区间中点）
SPACE_RANGE = {
    "物流园": (40, 180),
    "产业园": (28, 140),
    "医院": (32, 130),
    "高校": (44, 160),
    "商场": (28, 120),
}
HOURS_RANGE = {
    "物流园": (2.5, 9.0),
    "产业园": (2.5, 8.0),
    "医院": (3.0, 9.0),
    "高校": (2.5, 7.5),
    "商场": (2.5, 8.5),
}
PAYBACK_RANGE = (12.0, 60.0)  # 回收期（月）落点；超出则重抽利用率与价差
# 单桩造价基准（万元/根），按功率档
UNIT_WAN = {120: 5.8, 180: 8.2, 240: 10.8, 300: 13.5}

COLUMNS = (
    "case_id",
    "industry",
    "power_kw",
    "pile_count",
    "parking_spaces",
    "daily_hours",
    "invest_cents",
    "monthly_saving_cents",
)


class Lcg:
    """32 位线性同余发生器（Numerical Recipes 参数）。"""

    def __init__(self, seed: int) -> None:
        self.state = seed & 0xFFFFFFFF

    def next(self) -> int:
        self.state = (1664525 * self.state + 1013904223) & 0xFFFFFFFF
        return self.state

    def below(self, n: int) -> int:
        return self.next() % n

    def between(self, lo: int, hi: int) -> int:
        return lo + self.below(hi - lo + 1)

    def unit(self) -> float:
        return self.next() / 4294967296.0

    def tri(self, lo: float, hi: float) -> float:
        """三角分布：两个均匀数取平均，峰值在区间中点。"""
        return lo + (hi - lo) * (self.unit() + self.unit()) / 2.0

    def shuffle(self, items: list) -> list:
        for i in range(len(items) - 1, 0, -1):
            j = self.below(i + 1)
            items[i], items[j] = items[j], items[i]
        return items


def build_cases(seed: int = SEED) -> list[dict]:
    rng = Lcg(seed)
    rows: list[dict] = []
    for industry, code in INDUSTRIES:
        space_lo, space_hi = SPACE_RANGE[industry]
        hours_lo, hours_hi = HOURS_RANGE[industry]
        # 每个行业 8 个案例，四档功率各 2 个，顺序由种子打乱
        powers = rng.shuffle(list(POWERS) * 2)
        if industry == "物流园":
            # 合同验收用的组合（物流园 / 120 kW / 车位 80 / 日均 6 小时）保证至少匹配一条：
            # 把第一个 120 kW 案例放在 L01，并让它落在该组合的区间内
            first = powers.index(120)
            powers[0], powers[first] = powers[first], powers[0]
        for k in range(1, 9):
            power = powers[k - 1]
            if industry == "物流园" and k == 1:
                spaces = 2 * rng.between(32, 48)  # 64–96
                hours = 4.8 + 0.1 * rng.between(0, 24)  # 4.8–7.2
            else:
                spaces = 2 * int(round(rng.tri(space_lo, space_hi) / 2.0))
                hours = round(rng.tri(hours_lo, hours_hi), 1)
            ratio = 3.6 + 2.0 * rng.unit()  # 每个桩覆盖的车位数
            piles = max(4, min(40, int(round(spaces / ratio))))
            unit_wan = UNIT_WAN[power] * (0.92 + 0.16 * rng.unit())
            site_wan = 5.0 + 0.07 * spaces * (0.8 + 0.4 * rng.unit())
            invest = int(round((piles * unit_wan + site_wan) * 1e6 / 100.0)) * 100
            while True:
                utilisation = 0.10 + 0.20 * rng.unit()  # 日均利用率
                margin = 0.35 + 0.15 * rng.unit()  # 每度电服务费净收益（元）
                saving = int(round(piles * power * hours * 30 * utilisation * margin)) * 100
                payback = invest / saving
                if PAYBACK_RANGE[0] <= payback <= PAYBACK_RANGE[1]:
                    break
            rows.append(
                {
                    "case_id": "SA-%s%02d" % (code, k),
                    "industry": industry,
                    "power_kw": power,
                    "pile_count": piles,
                    "parking_spaces": spaces,
                    "daily_hours": round(hours, 1),
                    "invest_cents": invest,
                    "monthly_saving_cents": saving,
                }
            )
    return rows


def csv_text(rows: list[dict]) -> str:
    lines = [",".join(COLUMNS)]
    for row in rows:
        lines.append(
            "%s,%s,%d,%d,%d,%.1f,%d,%d"
            % (
                row["case_id"],
                row["industry"],
                row["power_kw"],
                row["pile_count"],
                row["parking_spaces"],
                row["daily_hours"],
                row["invest_cents"],
                row["monthly_saving_cents"],
            )
        )
    return "\n".join(lines) + "\n"


def js_text(rows: list[dict]) -> str:
    lines = ["/* 与 02-inputs/cases.csv 由 tools/gen_data.py 同时写出；请勿手改。 */", "window.SA_CASES = ["]
    body = []
    for row in rows:
        body.append(
            '  {"case_id": "%s", "industry": "%s", "power_kw": %d, "pile_count": %d, "parking_spaces": %d, '
            '"daily_hours": %.1f, "invest_cents": %d, "monthly_saving_cents": %d}'
            % (
                row["case_id"],
                row["industry"],
                row["power_kw"],
                row["pile_count"],
                row["parking_spaces"],
                row["daily_hours"],
                row["invest_cents"],
                row["monthly_saving_cents"],
            )
        )
    lines.append(",\n".join(body))
    lines.append("];")
    return "\n".join(lines) + "\n"


def write_outputs(out_root: Path, rows: list[dict]) -> tuple[Path, Path]:
    csv_path = out_root / "02-inputs" / "cases.csv"
    js_path = out_root / "03-reference" / "assets" / "cases.js"
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    js_path.parent.mkdir(parents=True, exist_ok=True)
    csv_path.write_bytes(csv_text(rows).encode("utf-8"))
    js_path.write_bytes(js_text(rows).encode("utf-8"))
    return csv_path, js_path


def main() -> int:
    parser = argparse.ArgumentParser(description="生成合成案例数据")
    parser.add_argument("--out", type=Path, default=TASK_DIR, help="输出根目录（默认 task/）")
    args = parser.parse_args()
    rows = build_cases()
    csv_path, js_path = write_outputs(args.out, rows)
    print("wrote %d cases: %s, %s" % (len(rows), csv_path.name, js_path.name))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
