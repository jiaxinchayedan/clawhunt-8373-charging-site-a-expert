#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""04-rubric/check.py —— 霜岸电桩官网参考成品的自动判定。

用法（当前目录任意）：
    python 04-rubric/check.py              # 在 task/ 目录里
    python task/04-rubric/check.py         # 在仓库根目录里
    python 04-rubric/check.py --shots DIR  # 另存关键状态截图，不影响输出

退出码：0 全部 PASS；1 有 FAIL；2 缺依赖或页面打不开（打印 SKIP，不算通过）。
输出只含相对路径与实测值，不含时间、端口与绝对路径，同一份仓库在任何目录跑出的输出逐字节相同。
"""
from __future__ import annotations

import argparse
import base64
import csv
import json
import os
import re
import socket
import stat
import subprocess
import sys
import tempfile
import threading
import time
import xml.etree.ElementTree as ET
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

TASK = Path(__file__).resolve().parents[1]
REPO = TASK.parent
REF = TASK / "03-reference"

CONTRACT_FILES = (
    "01-brief/需求原文.md",
    "02-inputs/cases.csv",
    "02-inputs/参考图-案例库.svg",
    "03-reference/index.html",
    "03-reference/cases.html",
    "03-reference/case.html",
    "03-reference/contact.html",
    "03-reference/assets/theme.css",
    "03-reference/assets/cases.js",
    "03-reference/assets/app.js",
    "03-reference/README.md",
    "04-rubric/rubric.md",
    "04-rubric/check.py",
    "05-licenses/来源与授权.md",
    "tools/gen_data.py",
)
REQUIRED_DIRS = ("01-brief", "02-inputs", "03-reference", "04-rubric", "05-licenses", "tools")
IGNORE_DIRS = {".git", "__pycache__", ".idea", ".vscode", ".svn", ".hg"}
CSV_COLUMNS = (
    "case_id",
    "industry",
    "power_kw",
    "pile_count",
    "parking_spaces",
    "daily_hours",
    "invest_cents",
    "monthly_saving_cents",
)
PAGES = ("index.html", "cases.html", "case.html", "contact.html")

ACCEPT_IDS = ("A1", "A2", "A3", "A4", "A5")
RUBRIC_IDS = ("V1", "V2", "V3", "V4", "F1", "F2", "F3", "F4", "F5", "F6", "F7", "F8", "Q1", "Q2", "Q3", "Q4", "Q5")
TITLES = {
    "A1": "目录与文件清单",
    "A2": "运行与数据",
    "A3": "rubric 结构",
    "A4": "来源登记",
    "A5": "场景与题型",
    "V1": "首屏构图与页面骨架",
    "V2": "版式规范",
    "V3": "文字可读性",
    "V4": "色板纪律",
    "F1": "五控件联动",
    "F2": "行业与功率档",
    "F3": "车位与时长匹配",
    "F4": "排序",
    "F5": "读数联动",
    "F6": "空状态与钳制",
    "F7": "案例页与咨询单",
    "F8": "合作咨询页",
    "Q1": "匹配案例数",
    "Q2": "最短回收期",
    "Q3": "平均单桩投资",
    "Q4": "案例页派生指标",
    "Q5": "首页读数与数据文件",
}
BROWSER_IDS = ("A2", "V1", "V2", "V3", "V4", "F1", "F2", "F3", "F4", "F5", "F6", "F7", "F8", "Q1", "Q2", "Q3", "Q4", "Q5")
HEADER = "== 霜岸电桩官网参考成品自检 =="

VIEWPORTS = ((1440, 900), (1280, 800))
EDGE_PAD = 14.0
OVERLAP_MAX = 0.32
LUMA_STD_MIN = 4.5
BLUE_PURPLE_MAX = 0.12
NEUTRAL_SAT_MAX = 0.12
MIN_FONT_PX = 13.0
GLYPH_RATIO = 0.98
DUR_MIN_MS = 120.0
DUR_MAX_MS = 280.0
DEFAULT_SPACES = 80
DEFAULT_HOURS10 = 60
SCENE_LINE = "【本单场景】企业官网；难度：专家。"

# 绝对路径与密钥的匹配式：分段拼出来，避免脚本自己的源码被当成命中
WIN_ABS = re.compile(r"(?<![A-Za-z0-9])[A-Za-z]:" + r"[\\/]")
POSIX_ABS = re.compile(r"(?<![A-Za-z0-9_.])/" + r"(?:Users|home|root|tmp|var|opt|mnt|srv|etc)/")
LOOPBACK = "127." + "0.0.1"
SECRET_PATTERNS = (
    re.compile(r"sk-[A-Za-z0-9]{16,}"),
    re.compile(r"ghp_[A-Za-z0-9]{20,}"),
    re.compile(r"github_pat_[A-Za-z0-9_]{20,}"),
    re.compile(r"AKIA[0-9A-Z]{12,}"),
    re.compile(r"xox[baprs]-"),
    re.compile(r"AIza[0-9A-Za-z_-]{20,}"),
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
)
COLOR_LITERAL = re.compile(r"#(?:[0-9A-Fa-f]{8}|[0-9A-Fa-f]{6}|[0-9A-Fa-f]{4}|[0-9A-Fa-f]{3})(?![\w-])")

SPEC_ITEMS = {
    "细线": {"sel": ".card", "props": ("borderTopWidth",)},
    "关键线": {"sel": '.nav__link[aria-current="page"]', "props": (), "pseudo": "::after"},
    "网格间距": {"sel": ".grid", "props": ("columnGap", "rowGap")},
    "卡片内边距": {"sel": ".card", "props": ("paddingTop", "paddingRight", "paddingBottom", "paddingLeft")},
    "页面左右留白": {"sel": ".stage", "props": ("paddingLeft", "paddingRight")},
    "卡片圆角": {"sel": ".card", "props": ("borderTopLeftRadius",)},
    "控件圆角": {"sel": ".ctrl", "props": ("borderTopLeftRadius",)},
    "强调色": {"sel": ".btn--primary", "props": ("backgroundColor",)},
}


class PageOpenError(Exception):
    """页面打不开：按 SKIP 处理，不算通过。"""


class Acc:
    def __init__(self):
        self.problems = {}
        self.notes = {}
        self.skipped = {}
        self.browser_checked = set()

    def bad(self, cid, message):
        self.problems.setdefault(cid, []).append(message)

    def note(self, cid, text):
        self.notes.setdefault(cid, []).append(text)

    def many(self, cid, messages):
        for m in messages:
            self.bad(cid, m)

    def skip(self, cid, reason):
        self.skipped[cid] = reason

    def status(self, cid):
        if cid in self.problems:
            return "FAIL"
        if cid in self.skipped:
            return "SKIP"
        return "PASS"


def short(exc):
    text = str(exc).strip().splitlines()
    first = text[0] if text else ""
    return "%s: %s" % (type(exc).__name__, first[:140])


# --------------------------------------------------------------------------- 数据与口径

def load_csv():
    path = TASK / "02-inputs" / "cases.csv"
    with open(path, encoding="utf-8", newline="") as fh:
        reader = csv.DictReader(fh)
        header = tuple(reader.fieldnames or ())
        rows = []
        for r in reader:
            rows.append(
                {
                    "case_id": r["case_id"],
                    "industry": r["industry"],
                    "power_kw": int(r["power_kw"]),
                    "pile_count": int(r["pile_count"]),
                    "parking_spaces": int(r["parking_spaces"]),
                    "daily_hours": float(r["daily_hours"]),
                    "invest_cents": int(r["invest_cents"]),
                    "monthly_saving_cents": int(r["monthly_saving_cents"]),
                }
            )
    return header, rows


def hours10(row):
    return int(round(row["daily_hours"] * 10))


def payback10(row):
    return (2 * row["invest_cents"] * 10 + row["monthly_saving_cents"]) // (2 * row["monthly_saving_cents"])


def per_pile100(row):
    d = row["pile_count"] * 10000
    return (2 * row["invest_cents"] + d) // (2 * d)


def wan100(cents):
    return (2 * cents + 10000) // 20000


def fmt_months(v):
    return "%d.%d" % (v // 10, v % 10)


def fmt_wan(v):
    return "%d.%02d" % (v // 100, v % 100)


def fmt_hours(v):
    return "%d.%d" % (v // 10, v % 10)


def case_name(row):
    return "%s %s 站" % (row["industry"], row["case_id"][3:])


def matches(row, industry="ALL", power="ALL", spaces=DEFAULT_SPACES, h10=DEFAULT_HOURS10):
    if industry != "ALL" and row["industry"] != industry:
        return False
    if power != "ALL" and row["power_kw"] != power:
        return False
    if abs(row["parking_spaces"] - spaces) * 5 > spaces:
        return False
    if abs(hours10(row) - h10) * 5 > h10:
        return False
    return True


SORT_KEYS = {
    "id": lambda r: (r["case_id"],),
    "payback": lambda r: (payback10(r), r["case_id"]),
    "perpile": lambda r: (per_pile100(r), r["case_id"]),
    "piles": lambda r: (-r["pile_count"], r["case_id"]),
}


def expected_rows(rows, industry="ALL", power="ALL", sort="id", spaces=DEFAULT_SPACES, h10=DEFAULT_HOURS10):
    out = [r for r in rows if matches(r, industry, power, spaces, h10)]
    return sorted(out, key=SORT_KEYS[sort])


def readouts_of(rows):
    if not rows:
        return {"count": 0, "payback": None, "perpile": None}
    sum_invest = sum(r["invest_cents"] for r in rows)
    sum_piles = sum(r["pile_count"] for r in rows)
    d = sum_piles * 10000
    return {
        "count": len(rows),
        "payback": min(payback10(r) for r in rows),
        "perpile": (2 * sum_invest + d) // (2 * d),
    }


def card_expect(row):
    return {
        "title": case_name(row),
        "meta": "%s · %d kW · %d 根桩" % (row["industry"], row["power_kw"], row["pile_count"]),
        "metrics": {
            "车位": "%d 个" % row["parking_spaces"],
            "日均时长": fmt_hours(hours10(row)) + " 小时",
            "回收期": fmt_months(payback10(row)) + " 个月",
            "单桩投资": fmt_wan(per_pile100(row)) + " 万元",
        },
    }


def readout_problems(ro, exp, label):
    out = []
    if ro["count"]["num"] != str(exp["count"]):
        out.append("%s：匹配案例数页面 %s，CSV 重算 %d" % (label, ro["count"]["num"], exp["count"]))
    if exp["count"] == 0:
        for key, name in (("payback", "最短回收期"), ("perpile", "平均单桩投资")):
            if ro[key]["num"] != "—":
                out.append("%s：%s 应显示「—」，页面 %s" % (label, name, ro[key]["num"]))
    else:
        if ro["payback"]["num"] != fmt_months(exp["payback"]) or ro["payback"]["unit"] != "个月":
            out.append(
                "%s：最短回收期页面 %s %s，CSV 重算 %s 个月"
                % (label, ro["payback"]["num"], ro["payback"]["unit"], fmt_months(exp["payback"]))
            )
        if ro["perpile"]["num"] != fmt_wan(exp["perpile"]) or ro["perpile"]["unit"] != "万元":
            out.append(
                "%s：平均单桩投资页面 %s %s，CSV 重算 %s 万元"
                % (label, ro["perpile"]["num"], ro["perpile"]["unit"], fmt_wan(exp["perpile"]))
            )
    return out


def compare_state(cards, ro, rows, industry, power, sort, spaces, h10, label):
    exp_rows = expected_rows(rows, industry, power, sort, spaces, h10)
    exp = readouts_of(exp_rows)
    problems = []
    ids = [c["id"] for c in cards]
    exp_ids = [r["case_id"] for r in exp_rows]
    if ids != exp_ids:
        problems.append("%s：案例卡 %s，CSV 重算 %s" % (label, "、".join(ids) or "（空）", "、".join(exp_ids) or "（空）"))
    for c, r in zip(cards, exp_rows):
        e = card_expect(r)
        if c["title"] != e["title"]:
            problems.append("%s：%s 的标题页面「%s」，CSV 重算「%s」" % (label, r["case_id"], c["title"], e["title"]))
        if c["meta"] != e["meta"]:
            problems.append("%s：%s 的行业/功率/桩数页面「%s」，CSV 重算「%s」" % (label, r["case_id"], c["meta"], e["meta"]))
        for k, v in e["metrics"].items():
            if c["metrics"].get(k) != v:
                problems.append("%s：%s 的「%s」页面 %s，CSV 重算 %s" % (label, r["case_id"], k, c["metrics"].get(k), v))
    problems.extend(readout_problems(ro, exp, label))
    return problems, exp_rows, exp


# --------------------------------------------------------------------------- 需求原文的规范表

def parse_md_tables(text):
    sections = {}
    current = None
    lines = text.splitlines()
    i = 0
    while i < len(lines):
        line = lines[i]
        m = re.match(r"^### (.+)$", line)
        if m:
            current = m.group(1).strip()
            sections.setdefault(current, [])
            i += 1
            continue
        if current and line.startswith("|") and i + 1 < len(lines) and re.match(r"^\|[\s:|-]+\|$", lines[i + 1]):
            header = [c.strip() for c in line.strip().strip("|").split("|")]
            i += 2
            while i < len(lines) and lines[i].startswith("|"):
                cells = [c.strip() for c in lines[i].strip().strip("|").split("|")]
                row = dict(zip(header, cells))
                sections[current].append(row)
                i += 1
            continue
        i += 1
    return sections


def hex_to_rgba(text):
    t = text.strip()
    m = re.fullmatch(r"#([0-9A-Fa-f]{6})", t)
    if m:
        v = m.group(1)
        return (int(v[0:2], 16), int(v[2:4], 16), int(v[4:6], 16), 1.0)
    m = re.fullmatch(r"#([0-9A-Fa-f]{3})", t)
    if m:
        v = m.group(1)
        return (int(v[0] * 2, 16), int(v[1] * 2, 16), int(v[2] * 2, 16), 1.0)
    m = re.fullmatch(r"rgba?\(([^)]+)\)", t)
    if m:
        p = [x.strip() for x in re.split(r"[,\s/]+", m.group(1)) if x.strip()]
        return (float(p[0]), float(p[1]), float(p[2]), float(p[3]) if len(p) > 3 else 1.0)
    return None


def load_spec():
    brief = (TASK / "01-brief" / "需求原文.md").read_text(encoding="utf-8")
    tables = parse_md_tables(brief)
    problems = []
    fonts = {}
    for row in tables.get("字号层级", []):
        try:
            page, sel = row["代表元素"].split(" ", 1)
            size_px = float(row["字号"].replace("px", ""))
            floor = float(row["渲染字高下限"].replace("px", ""))
            fonts[row["层级"]] = {
                "page": page.strip(),
                "sel": sel.strip(),
                "size": row["字号"],
                "lh": row["行高"],
                "weight": row["字重"],
                "floor": floor,
            }
            if abs(floor - 0.85 * size_px) > 1.0:
                problems.append("字号层级「%s」的渲染字高下限 %s 应约为字号的 0.85 倍（与字体无关）" % (row["层级"], row["渲染字高下限"]))
        except (KeyError, ValueError):
            problems.append("字号层级表有缺列或格式不对：" + " | ".join(row.values()))
    extra_fonts = {}
    for row in tables.get("其它字号档", []):
        try:
            page, sel = row["代表元素"].split(" ", 1)
            extra_fonts[row["用途"]] = {
                "page": page.strip(),
                "sel": sel.strip(),
                "size": row["字号"],
                "lh": row["行高"],
                "weight": row["字重"],
            }
        except (KeyError, ValueError):
            problems.append("其它字号档表有缺列或格式不对：" + " | ".join(row.values()))
    combos = set()
    for line in brief.splitlines():
        if line.startswith("字号档只允许"):
            for m in re.finditer(r"(\d+)px/(\d+)px/(\d+)", line):
                combos.add((int(m.group(1)), int(m.group(2)), int(m.group(3))))
    if len(combos) != 10:
        problems.append("需求原文应以「字号档只允许」开头写明十种字号/行高/字重组合，实际解析到 %d 种" % len(combos))
    for level, row in fonts.items():
        triple = (int(row["size"].replace("px", "")), int(row["lh"].replace("px", "")), int(row["weight"]))
        if triple not in combos:
            problems.append("字号层级「%s」的 %s/%s/%s 不在十种组合里" % (level, row["size"], row["lh"], row["weight"]))
    for name, row in extra_fonts.items():
        triple = (int(row["size"].replace("px", "")), int(row["lh"].replace("px", "")), int(row["weight"]))
        if triple not in combos:
            problems.append("其它字号档「%s」的 %s/%s/%s 不在十种组合里" % (name, row["size"], row["lh"], row["weight"]))
    lines = {}
    for row in tables.get("线条、间距、圆角与强调色", []):
        try:
            lines[row["项目"]] = {"value": row["取值"], "page": row["代表元素"].split(" ", 1)[0]}
        except (KeyError, ValueError):
            problems.append("线条间距表有缺列或格式不对：" + " | ".join(row.values()))
    palette = {}
    for row in tables.get("色板", []):
        try:
            palette[row["变量"]] = row["取值"]
        except KeyError:
            problems.append("色板表有缺列：" + " | ".join(row.values()))
    if len(fonts) != 6:
        problems.append("字号层级应有 6 行，实际 %d 行" % len(fonts))
    if len(extra_fonts) != 2:
        problems.append("其它字号档应有 2 行，实际 %d 行" % len(extra_fonts))
    if set(lines) != set(SPEC_ITEMS):
        problems.append("线条间距表的项目应与 check.py 的 SPEC_ITEMS 一致")
    if len(palette) != 12:
        problems.append("色板表应有 12 行，实际 %d 行" % len(palette))
    for level, row in fonts.items():
        if row["page"] not in PAGES:
            problems.append("字号层级「%s」的代表元素写了未知页面 %s" % (level, row["page"]))
    for name, row in lines.items():
        if row["page"] not in PAGES:
            problems.append("「%s」的代表元素写了未知页面 %s" % (name, row["page"]))
    return {"fonts": fonts, "extra_fonts": extra_fonts, "combos": combos, "lines": lines, "palette": palette, "problems": problems}


def expected_css(value):
    if value.startswith("#"):
        rgba = hex_to_rgba(value)
        return "rgb(%d, %d, %d)" % rgba[:3]
    return value


# --------------------------------------------------------------------------- 静态检查

def iter_files(root):
    for p in sorted(root.rglob("*")):
        rel = p.relative_to(root)
        if any(part in IGNORE_DIRS for part in rel.parts):
            continue
        if p.is_file():
            yield rel.as_posix(), p


def output_targets():
    """判定脚本自己的输出目标（重定向到文件时的 (st_dev, st_ino)）；接管道或控制台时取不到就跳过。"""
    out = []
    for stream in (sys.stdout, sys.stderr):
        try:
            st = os.fstat(stream.fileno())
        except Exception:
            continue
        out.append((st.st_dev, st.st_ino))
    return out


def is_output_file(path, targets):
    try:
        st = path.stat()
    except OSError:
        return False
    return (st.st_dev, st.st_ino) in targets


def first_nonempty_line(path):
    try:
        data = path.read_bytes()
    except OSError:
        return None
    for enc in ("utf-8", "utf-16", "gbk"):
        try:
            text = data.decode(enc)
        except (UnicodeDecodeError, LookupError):
            continue
        for line in text.splitlines():
            if line.strip():
                return line.strip()
    return None


def looks_like_output(path, wait=False):
    """内容识别：首个非空行等于判定脚本表头的文件，算判定脚本自己的输出。

    PowerShell 的 `>` 是管道，按 inode 认不出来，只能按内容认；wait=True 时轮询几秒，
    等管道另一头把表头写进文件。
    """
    tries = 20 if wait else 1
    for i in range(tries):
        if first_nonempty_line(path) == HEADER:
            return True
        if i + 1 < tries:
            time.sleep(0.15)
    return False


def check_files(acc, spec):
    problems = []
    targets = output_targets()
    ignored = []
    for d in REQUIRED_DIRS:
        if not (TASK / d).is_dir():
            problems.append("缺目录 " + d)
    for p in sorted(TASK.rglob("*")):
        if is_output_file(p, targets) or (p.is_file() and looks_like_output(p)):
            ignored.append(p.relative_to(REPO).as_posix())
            continue
        rel = p.relative_to(TASK).as_posix()
        if p.is_dir() and p.name == "__pycache__":
            problems.append("含 __pycache__ 目录：" + rel)
        elif p.is_file() and p.suffix == ".pyc":
            problems.append("含 .pyc 文件：" + rel)
    actual = []
    for rel, p in iter_files(TASK):
        if is_output_file(p, targets) or looks_like_output(p):
            ignored.append("task/" + rel)
            continue
        actual.append(rel)
    missing = [f for f in CONTRACT_FILES if f not in actual]
    extra = [f for f in actual if f not in CONTRACT_FILES]
    for f in list(extra):
        if looks_like_output(TASK / f, wait=True):
            ignored.append("task/" + f)
            actual.remove(f)
    extra = [f for f in actual if f not in CONTRACT_FILES]
    if missing:
        problems.append("缺文件 " + "、".join(missing))
    if extra:
        problems.append("清单外文件 " + "、".join(extra))
    root_entries = []
    for p in REPO.iterdir():
        if p.name in IGNORE_DIRS:
            continue
        if p.name not in (".gitattributes", "task") and p.is_file() and (is_output_file(p, targets) or looks_like_output(p, wait=True)):
            ignored.append(p.name)
            continue
        if is_output_file(p, targets):
            ignored.append(p.relative_to(REPO).as_posix())
            continue
        root_entries.append(p.name)
    root_entries.sort()
    if root_entries != [".gitattributes", "task"]:
        problems.append("仓库根目录应为 .gitattributes 与 task，实际 " + "、".join(root_entries))
    ga = REPO / ".gitattributes"
    if not ga.is_file():
        problems.append("仓库根目录缺 .gitattributes")
    elif ga.read_text(encoding="utf-8").strip() != "* text=auto eol=lf":
        problems.append(".gitattributes 内容不是 * text=auto eol=lf")

    ignored_set = set(ignored)
    scan = [(rel, p) for rel, p in iter_files(TASK) if ("task/" + rel) not in ignored_set]
    if ga.is_file():
        scan.append((".gitattributes", ga))
    bad_enc, crlf, bom, abs_paths, secrets, loopback = [], [], [], [], [], []
    for rel, p in scan:
        data = p.read_bytes()
        if data.startswith(b"\xef\xbb\xbf"):
            bom.append(rel)
        if b"\r" in data:
            crlf.append(rel)
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            bad_enc.append(rel)
            continue
        if WIN_ABS.search(text) or POSIX_ABS.search(text):
            abs_paths.append(rel)
        if any(pat.search(text) for pat in SECRET_PATTERNS):
            secrets.append(rel)
        if LOOPBACK in text:
            loopback.append(rel)
    if bad_enc:
        problems.append("不是 UTF-8 文本：" + "、".join(bad_enc))
    if bom:
        problems.append("带 BOM：" + "、".join(bom))
    if crlf:
        problems.append("含 CR（应为 LF）：" + "、".join(crlf))
    if abs_paths:
        problems.append("含绝对路径：" + "、".join(abs_paths))
    if secrets:
        problems.append("疑似密钥：" + "、".join(secrets))
    if loopback:
        problems.append("含本机回环地址：" + "、".join(loopback))

    # 参考图：自绘、无外部引用、颜色在色板里
    palette_hex = {v.upper() for v in spec["palette"].values()}
    svg_path = TASK / "02-inputs" / "参考图-案例库.svg"
    if svg_path.is_file():
        try:
            root = ET.fromstring(svg_path.read_text(encoding="utf-8"))
            for el in root.iter():
                tag = el.tag.split("}")[-1]
                if tag in ("image", "script", "foreignObject", "use"):
                    problems.append("参考图含 <%s>" % tag)
                for k, v in el.attrib.items():
                    if k.split("}")[-1] == "href" and not v.startswith("#"):
                        problems.append("参考图引用了外部资源 " + v)
                    if k in ("fill", "stroke") and v.startswith("#") and v.upper() not in palette_hex:
                        problems.append("参考图用了色板外的颜色 " + v)
        except ET.ParseError as exc:
            problems.append("参考图不是合法 XML：" + short(exc))

    acc.many("A1", problems)
    acc.note("A1", "task/ 下 %d 个文件（清单 %d 个，清单外 %d 个）；文本文件 %d 个均为 UTF-8 无 BOM、LF" % (len(actual), len(CONTRACT_FILES), len(extra), len(scan)))
    if ignored:
        acc.note("A1", "已忽略判定输出文件 " + "、".join(sorted(set(ignored))))


def check_rubric(acc):
    problems = []
    text = (TASK / "04-rubric" / "rubric.md").read_text(encoding="utf-8")
    groups, items, order = {}, {}, []
    group, cur = None, None
    for line in text.splitlines():
        m = re.match(r"^## (视觉|功能|定量)（(\d+) 条）", line)
        if m:
            group = m.group(1)
            groups[group] = {"declared": int(m.group(2)), "ids": []}
            cur = None
            continue
        m = re.match(r"^### ([VFQ]\d+) (.+)$", line)
        if m and group:
            cur = {"id": m.group(1), "method": False, "line": False, "assertion": []}
            items[cur["id"]] = cur
            groups[group]["ids"].append(cur["id"])
            order.append(cur["id"])
            continue
        if cur is not None:
            if line.startswith("- 判定办法：") and len(line) > len("- 判定办法："):
                cur["method"] = True
            elif line.startswith("- 达标线：是——"):
                cur["line"] = True
            elif line.startswith("- check.py 断言："):
                cur["assertion"] = re.findall(r"`([^`]+)`", line)
    for g, n in (("视觉", 4), ("功能", 8), ("定量", 5)):
        if g not in groups:
            problems.append("rubric.md 缺分组 " + g)
        elif groups[g]["declared"] != n or len(groups[g]["ids"]) != n:
            problems.append("%s应为 %d 条，实际 %d 条" % (g, n, len(groups[g]["ids"])))
    if order != list(RUBRIC_IDS):
        problems.append("条号应依次为 " + " ".join(RUBRIC_IDS))
    for cid, it in items.items():
        if not it["method"]:
            problems.append("%s 缺判定办法" % cid)
        if not it["line"]:
            problems.append("%s 缺达标线（是——…）" % cid)
        if it["assertion"] != [cid]:
            problems.append("%s 的断言编号应等于条号" % cid)
    mapping = dict(re.findall(r"^\| (R\d+) [^|]* \| ([^|]+) \|$", text, re.M))
    for i in range(1, 11):
        key = "R%d" % i
        if key not in mapping:
            problems.append("rubric.md 缺 %s 的对应" % key)
            continue
        for ref in [x.strip() for x in re.split(r"[、,，]", mapping[key])]:
            if ref not in items and ref not in ACCEPT_IDS:
                problems.append("%s 对应了不存在的判据 %s" % (key, ref))
    brief = (TASK / "01-brief" / "需求原文.md").read_text(encoding="utf-8")
    for i in range(1, 11):
        if not re.search(r"^### R%d " % i, brief, re.M):
            problems.append("需求原文缺 R%d" % i)
    acc.many("A3", problems)
    acc.note("A3", "视觉 %d 条、功能 %d 条、定量 %d 条，各有判定办法、达标线与断言" % (len(groups.get("视觉", {}).get("ids", [])), len(groups.get("功能", {}).get("ids", [])), len(groups.get("定量", {}).get("ids", []))))
    return not problems


def check_licenses(acc):
    problems = []
    text = (TASK / "05-licenses" / "来源与授权.md").read_text(encoding="utf-8")
    registered = 0
    for folder in ("02-inputs", "03-reference"):
        for rel, _ in iter_files(TASK / folder):
            full = folder + "/" + rel
            if full not in text:
                problems.append("%s 未登记在来源与授权.md" % full)
            else:
                registered += 1
    for token in ("训练", "评测", "改写"):
        if token not in text:
            problems.append("来源与授权.md 未写明「%s」" % token)
    acc.many("A4", problems)
    acc.note("A4", "02-inputs/ 与 03-reference/ 共 %d 个文件全部登记" % registered)


def check_scene(acc):
    problems = []
    brief = (TASK / "01-brief" / "需求原文.md").read_text(encoding="utf-8")
    if SCENE_LINE not in brief:
        problems.append("需求原文缺「%s」" % SCENE_LINE)
    if "自拟委托，不是真实委托脱敏" not in brief:
        problems.append("需求原文未写明自拟委托")
    for name in PAGES:
        html = (REF / name).read_text(encoding="utf-8")
        m = re.search(r"<title>(.*?)</title>", html, re.S)
        title = m.group(1).strip() if m else ""
        for token in ("企业官网", "Visual Coding 网站开发", "专家"):
            if token not in title:
                problems.append("%s 的标题缺「%s」" % (name, token))
    acc.many("A5", problems)
    acc.note("A5", "需求原文含场景与难度原句；四页标题都写明企业官网、Visual Coding 网站开发、专家")


def check_data_files(acc, header, rows):
    problems = []
    if header != CSV_COLUMNS:
        problems.append("cases.csv 列名应为 %s" % ",".join(CSV_COLUMNS))
    if len(rows) != 40:
        problems.append("cases.csv 应有 40 行，实际 %d 行" % len(rows))
    if len({r["case_id"] for r in rows}) != len(rows):
        problems.append("cases.csv 的 case_id 有重复")
    js_text = (REF / "assets" / "cases.js").read_text(encoding="utf-8")
    m = re.search(r"window\.SA_CASES\s*=\s*(\[.*\]);", js_text, re.S)
    js_rows = []
    if not m:
        problems.append("assets/cases.js 里找不到 window.SA_CASES")
    else:
        try:
            js_rows = json.loads(m.group(1))
        except ValueError as exc:
            problems.append("assets/cases.js 不是合法 JSON：" + short(exc))
    if js_rows != rows:
        problems.append("assets/cases.js 与 cases.csv 不一致")
    with tempfile.TemporaryDirectory() as td:
        proc = subprocess.run(
            [sys.executable, str(TASK / "tools" / "gen_data.py"), "--out", td],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        if proc.returncode != 0:
            problems.append("tools/gen_data.py 运行失败：" + (proc.stderr.strip().splitlines() or [""])[-1][:120])
        else:
            for rel in ("02-inputs/cases.csv", "03-reference/assets/cases.js"):
                a = (Path(td) / rel).read_bytes()
                b = (TASK / rel).read_bytes()
                if a != b:
                    problems.append("gen_data.py 重跑的 %s 与仓库文件不一致" % rel)
    acc.many("Q5", problems)
    acc.note("Q5", "cases.csv %d 行；cases.js 与 CSV 一致；gen_data.py 重跑逐字节一致" % len(rows))


def check_theme_palette(acc, spec):
    problems = []
    css = (REF / "assets" / "theme.css").read_text(encoding="utf-8")
    m = re.search(r":root\s*\{(.*?)\n\}", css, re.S)
    if not m:
        problems.append("theme.css 找不到 :root 变量块")
        acc.many("V4", problems)
        return
    body = m.group(1)
    rest = css[: m.start()] + css[m.end():]
    declared = {}
    for decl in re.finditer(r"(--[A-Za-z0-9-]+)\s*:\s*([^;]+);", body):
        declared[decl.group(1)] = decl.group(2).strip()
    color_vars = {k: v for k, v in declared.items() if v.startswith("#") or v.startswith("rgb")}
    brief = {k: v for k, v in spec["palette"].items()}
    if set(color_vars) != set(brief):
        problems.append("theme.css 的颜色变量与需求原文色板表不一致：" + "、".join(sorted(set(color_vars) ^ set(brief))))
    for k in sorted(set(color_vars) & set(brief)):
        if color_vars[k].upper() != brief[k].upper():
            problems.append("变量 %s：theme.css %s，需求原文 %s" % (k, color_vars[k], brief[k]))
    for hit in COLOR_LITERAL.finditer(rest):
        problems.append("theme.css 在 :root 之外写了颜色 %s" % hit.group(0))
    for fn in ("rgb(", "rgba(", "hsl(", "hsla(", "gradient("):
        if fn in rest:
            problems.append("theme.css 在 :root 之外用了 %s" % fn)
    acc.many("V4", problems)
    acc.note("V4", "theme.css 声明 %d 个颜色变量，与需求原文色板表一致；:root 之外无颜色字面量" % len(color_vars))


def run_static(acc, header, rows, spec):
    check_files(acc, spec)
    acc.many("A1", spec["problems"])
    ok = check_rubric(acc)
    check_licenses(acc)
    check_scene(acc)
    check_data_files(acc, header, rows)
    check_theme_palette(acc, spec)
    return ok


# --------------------------------------------------------------------------- 页面内脚本

JS_CARDS = r"""() => Array.from(document.querySelectorAll('#grid .card')).map((el) => {
  const metrics = {};
  el.querySelectorAll('.metric').forEach((m) => {
    metrics[m.querySelector('.metric__k').textContent.trim()] = m.querySelector('.metric__v').textContent.trim();
  });
  const link = el.querySelector('.card__title a');
  return {
    id: el.getAttribute('data-case-id'),
    title: link.textContent.trim(),
    href: link.getAttribute('href'),
    meta: el.querySelector('.card__meta').textContent.trim(),
    metrics: metrics
  };
})"""

JS_READOUTS = r"""() => {
  const one = (id) => {
    const el = document.getElementById(id);
    const num = el.querySelector('.readout__num');
    const unit = el.querySelector('.readout__unit');
    return {
      label: el.querySelector('.readout__label').textContent.trim(),
      num: num ? num.textContent.trim() : null,
      unit: unit ? unit.textContent.trim() : null
    };
  };
  return { count: one('readout-count'), payback: one('readout-payback'), perpile: one('readout-perpile') };
}"""

JS_CONTROLS = r"""() => {
  const hint = document.getElementById('f-hint');
  return {
    industry: document.getElementById('f-industry').value,
    power: document.getElementById('f-power').value,
    sort: document.getElementById('f-sort').value,
    spaces: document.getElementById('f-spaces').value,
    hours: document.getElementById('f-hours').value,
    hint: hint.textContent.trim(),
    hintWarn: hint.classList.contains('is-warn'),
    empty: !!document.getElementById('empty-state'),
    industryOptions: Array.from(document.getElementById('f-industry').options).map((o) => o.textContent.trim()),
    powerOptions: Array.from(document.getElementById('f-power').options).map((o) => o.textContent.trim()),
    sortOptions: Array.from(document.getElementById('f-sort').options).map((o) => o.textContent.trim())
  };
}"""

JS_NAV = r"""() => {
  const brand = document.querySelector('.brand');
  const cta = document.querySelector('.footer .btn');
  const count = document.getElementById('nav-count');
  return {
    page: document.body.getAttribute('data-page'),
    title: document.title,
    brand: brand ? brand.textContent.trim() : null,
    links: Array.from(document.querySelectorAll('.nav__link')).map((a) => ({
      text: a.textContent.trim(),
      href: a.getAttribute('href'),
      current: a.getAttribute('aria-current')
    })),
    count: count ? count.textContent.trim() : null,
    footerCta: cta ? { text: cta.textContent.trim(), href: cta.getAttribute('href') } : null
  };
}"""

JS_BOXES = r"""() => {
  const rect = (el) => { const r = el.getBoundingClientRect(); return { x0: r.left, y0: r.top, x1: r.right, y1: r.bottom }; };
  const vw = document.documentElement.clientWidth, vh = document.documentElement.clientHeight;
  const controls = ['f-industry', 'f-power', 'f-sort', 'f-spaces', 'f-hours'].map((id) => Object.assign({ id: id }, rect(document.getElementById(id))));
  const readouts = Object.assign({ id: 'readouts' }, rect(document.getElementById('readouts')));
  const cards = Array.from(document.querySelectorAll('#grid .card')).map((el) => Object.assign({ id: el.getAttribute('data-case-id') }, rect(el)));
  const inView = cards.filter((c) => c.x0 >= 0 && c.y0 >= 0 && c.x1 <= vw && c.y1 <= vh);
  return { vw: vw, vh: vh, scrollW: document.documentElement.scrollWidth, scrollY: window.scrollY, controls: controls, readouts: readouts, inView: inView };
}"""

JS_COLLECT = r"""() => {
  const parse = (s) => {
    const m = s && s.match(/rgba?\(([^)]+)\)/);
    if (!m) return null;
    const p = m[1].split(/[,\s\/]+/).filter(Boolean).map(Number);
    return { r: p[0], g: p[1], b: p[2], a: p.length > 3 ? p[3] : 1 };
  };
  const over = (fg, bg) => ({ r: fg.r * fg.a + bg.r * (1 - fg.a), g: fg.g * fg.a + bg.g * (1 - fg.a), b: fg.b * fg.a + bg.b * (1 - fg.a), a: 1 });
  const lum = (c) => {
    const f = (v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); };
    return 0.2126 * f(c.r) + 0.7152 * f(c.g) + 0.0722 * f(c.b);
  };
  const ratio = (a, b) => { const l1 = lum(a), l2 = lum(b); return (Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05); };
  const vw = document.documentElement.clientWidth, vh = document.documentElement.clientHeight;
  const sw = document.documentElement.scrollWidth, sh = document.documentElement.scrollHeight;
  const items = [];
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  let node;
  while ((node = walker.nextNode())) {
    const text = node.nodeValue.replace(/\s+/g, ' ').trim();
    if (!text) continue;
    const el = node.parentElement;
    if (!el || el.closest('[aria-hidden="true"], [data-bleed], script, style, noscript, template')) continue;
    const cs = getComputedStyle(el);
    if (cs.visibility !== 'visible') continue;
    let op = 1, bgImage = false;
    const stack = [];
    for (let e = el; e && e.nodeType === 1; e = e.parentElement) {
      const s = getComputedStyle(e);
      op *= parseFloat(s.opacity);
      if (s.backgroundImage && s.backgroundImage !== 'none') bgImage = true;
      stack.push(parse(s.backgroundColor));
    }
    if (op < 0.55) continue;
    const range = document.createRange();
    range.selectNodeContents(node);
    const rects = Array.from(range.getClientRects()).filter((r) => r.width > 0.5 && r.height > 0.5);
    if (!rects.length) continue;
    let bg = { r: 255, g: 255, b: 255, a: 1 };
    for (let i = stack.length - 1; i >= 0; i--) { const c = stack[i]; if (c && c.a > 0) bg = over(c, bg); }
    const isSvg = el instanceof SVGElement;
    const col = isSvg && cs.fill && cs.fill !== 'none' ? parse(cs.fill) : parse(cs.color);
    if (!col) continue;
    const eff = over({ r: col.r, g: col.g, b: col.b, a: col.a * op }, bg);
    const size = parseFloat(cs.fontSize);
    const weight = parseInt(cs.fontWeight, 10) || 400;
    const cr = ratio(eff, bg);
    const need = (size >= 24 || (size >= 18.66 && weight >= 700)) ? 3 : 4.5;
    items.push({ el: el, text: text.slice(0, 20), rects: rects, size: size, lh: cs.lineHeight, weight: weight, cr: cr, need: need, bgImage: bgImage });
  }
  const boxes = [];
  items.forEach((it, i) => it.rects.forEach((r) => boxes.push({ i: i, x0: r.left, y0: r.top, x1: r.right, y1: r.bottom, text: it.text })));
  let minEdge = null, minEdgeText = '', minDoc = null, minDocText = '', maxOv = 0, ovPair = '';
  boxes.forEach((b) => {
    const inView = b.x1 > 0 && b.x0 < vw && b.y1 > 0 && b.y0 < vh;
    if (inView) {
      const d = Math.min(b.x0, vw - b.x1, b.y0, vh - b.y1);
      if (minEdge === null || d < minEdge) { minEdge = d; minEdgeText = b.text; }
    }
    const dd = Math.min(b.x0, sw - b.x1, b.y0, sh - b.y1);
    if (minDoc === null || dd < minDoc) { minDoc = dd; minDocText = b.text; }
  });
  for (let a = 0; a < boxes.length; a++) {
    for (let b = a + 1; b < boxes.length; b++) {
      const A = boxes[a], B = boxes[b];
      if (A.i === B.i) continue;
      if (items[A.i].el.contains(items[B.i].el) || items[B.i].el.contains(items[A.i].el)) continue;
      const iw = Math.min(A.x1, B.x1) - Math.max(A.x0, B.x0);
      const ih = Math.min(A.y1, B.y1) - Math.max(A.y0, B.y0);
      if (iw <= 0 || ih <= 0) continue;
      const small = Math.min((A.x1 - A.x0) * (A.y1 - A.y0), (B.x1 - B.x0) * (B.y1 - B.y0));
      const rr = (iw * ih) / Math.max(1, small);
      if (rr > maxOv) { maxOv = rr; ovPair = A.text + ' × ' + B.text; }
    }
  }
  let minSize = null, minCr = null;
  const textProblems = [];
  const triples = {};
  items.forEach((it) => {
    const key = it.size + 'px/' + it.lh + '/' + it.weight;
    triples[key] = (triples[key] || 0) + 1;
    if (minSize === null || it.size < minSize) minSize = it.size;
    if (minCr === null || it.cr < minCr) minCr = it.cr;
    if (it.size < 13) textProblems.push('「' + it.text + '」字号 ' + it.size + 'px 小于 13px');
    if (it.cr < it.need) textProblems.push('「' + it.text + '」对比度 ' + it.cr.toFixed(2) + ' 低于 ' + it.need);
    if (it.bgImage) textProblems.push('「' + it.text + '」的背景含图片或渐变');
  });
  return {
    vw: vw, vh: vh, scrollW: sw, scrollH: sh, scrollY: window.scrollY,
    nTexts: items.length, nBoxes: boxes.length,
    minEdge: minEdge, minEdgeText: minEdgeText, minDoc: minDoc, minDocText: minDocText,
    maxOv: maxOv, ovPair: ovPair, minSize: minSize, minCr: minCr,
    triples: Object.keys(triples),
    textProblems: textProblems.slice(0, 6), nTextProblems: textProblems.length
  };
}"""

JS_PALETTE = r"""(arg) => {
  const parse = (s) => {
    const m = s && s.match(/rgba?\(([^)]+)\)/);
    if (!m) return null;
    const p = m[1].split(/[,\s\/]+/).filter(Boolean).map(Number);
    return { r: p[0], g: p[1], b: p[2], a: p.length > 3 ? p[3] : 1 };
  };
  const eq = (c, list) => list.some((x) => Math.abs(x[0] - c.r) <= 1 && Math.abs(x[1] - c.g) <= 1 && Math.abs(x[2] - c.b) <= 1 && Math.abs((x.length > 3 ? x[3] : 1) - c.a) <= 0.01);
  const neutral = (c) => { const mx = Math.max(c.r, c.g, c.b), mn = Math.min(c.r, c.g, c.b); return mx === 0 || (mx - mn) / mx <= arg.neutralMax; };
  const name = (el) => el.tagName.toLowerCase() + (el.className ? '.' + String(el.className.baseVal !== undefined ? el.className.baseVal : el.className).split(' ')[0] : '');
  const out = { checked: 0, byVar: 0, byNeutral: 0, bad: [], accent: 0, accentCarriers: {}, accentBad: [] };
  const consider = (el, prop, value, pseudo) => {
    const c = parse(value);
    if (!c || c.a <= 0) return;
    out.checked++;
    if (eq(c, arg.colors)) out.byVar++;
    else if (neutral(c)) out.byNeutral++;
    else { if (out.bad.length < 8) out.bad.push(name(el) + (pseudo ? '::' + pseudo : '') + ' 的 ' + prop + ' = ' + value); return; }
    if (eq(c, arg.accent)) {
      const carrier = el.closest('[data-accent], .btn--primary, [aria-current="page"]');
      const kind = carrier ? (carrier.getAttribute('data-accent') || (carrier.classList.contains('btn--primary') ? 'primary' : 'current')) : null;
      out.accent++;
      if (kind) out.accentCarriers[kind] = (out.accentCarriers[kind] || 0) + 1;
      else if (out.accentBad.length < 6) out.accentBad.push(name(el) + (pseudo ? '::' + pseudo : '') + ' 的 ' + prop);
    }
  };
  const els = Array.from(document.querySelectorAll('body *'));
  for (const el of els) {
    if (!el.getClientRects().length) continue;
    const cs = getComputedStyle(el);
    if (cs.visibility !== 'visible') continue;
    let op = 1;
    for (let e = el; e && e.nodeType === 1; e = e.parentElement) op *= parseFloat(getComputedStyle(e).opacity);
    if (op <= 0) continue;
    consider(el, 'color', cs.color, '');
    consider(el, 'background-color', cs.backgroundColor, '');
    ['top', 'right', 'bottom', 'left'].forEach((side) => {
      if (cs['border-' + side + '-style'] !== 'none' && parseFloat(cs['border-' + side + '-width']) > 0) consider(el, 'border-' + side + '-color', cs['border-' + side + '-color'], '');
    });
    if (cs.outlineStyle !== 'none' && parseFloat(cs.outlineWidth) > 0) consider(el, 'outline-color', cs.outlineColor, '');
    if (cs.textDecorationLine && cs.textDecorationLine !== 'none') consider(el, 'text-decoration-color', cs.textDecorationColor, '');
    if (el instanceof SVGElement) {
      if (cs.fill && cs.fill !== 'none' && cs.fill.indexOf('url(') !== 0) consider(el, 'fill', cs.fill, '');
      if (cs.stroke && cs.stroke !== 'none' && cs.stroke.indexOf('url(') !== 0) consider(el, 'stroke', cs.stroke, '');
    }
    if (cs.boxShadow && cs.boxShadow !== 'none') (cs.boxShadow.match(/rgba?\([^)]+\)/g) || []).forEach((c) => consider(el, 'box-shadow', c, ''));
    ['before', 'after'].forEach((p) => {
      const ps = getComputedStyle(el, '::' + p);
      if (ps.content && ps.content !== 'none' && ps.content !== 'normal') {
        consider(el, 'background-color', ps.backgroundColor, p);
        consider(el, 'color', ps.color, p);
      }
    });
  }
  return out;
}"""

JS_TIMING = r"""() => {
  const out = { total: 0, linear: [], outOfRange: [] };
  const parseDur = (s) => s.split(',').map((x) => { x = x.trim(); return x.endsWith('ms') ? parseFloat(x) : parseFloat(x) * 1000; });
  const name = (el) => el.tagName.toLowerCase() + (el.className ? '.' + String(el.className.baseVal !== undefined ? el.className.baseVal : el.className).split(' ')[0] : '');
  document.querySelectorAll('body *').forEach((el) => {
    const cs = getComputedStyle(el);
    const td = parseDur(cs.transitionDuration);
    const tf = cs.transitionTimingFunction.split(',').map((x) => x.trim());
    const tp = cs.transitionProperty.split(',').map((x) => x.trim());
    td.forEach((d, i) => {
      if (!(d > 0) || tp[i % tp.length] === 'none') return;
      const fn = tf[i % tf.length];
      out.total++;
      if (fn === 'linear') out.linear.push(name(el) + ' 的过渡是 linear');
      if (d < 120 || d > 280) out.outOfRange.push(name(el) + ' 的过渡时长 ' + d + 'ms');
    });
    const an = cs.animationName.split(',').map((x) => x.trim());
    const ad = parseDur(cs.animationDuration);
    const af = cs.animationTimingFunction.split(',').map((x) => x.trim());
    an.forEach((nm, i) => {
      if (nm === 'none') return;
      const d = ad[i % ad.length];
      if (!(d > 0)) return;
      const fn = af[i % af.length];
      out.total++;
      if (fn === 'linear') out.linear.push(name(el) + ' 的动画 ' + nm + ' 是 linear');
      if (d < 120 || d > 280) out.outOfRange.push(name(el) + ' 的动画 ' + nm + ' 时长 ' + d + 'ms');
    });
  });
  return out;
}"""

JS_PROBE = r"""(sel) => {
  const el = document.querySelector(sel);
  if (!el) return null;
  const walker = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
  let node = null;
  while ((walker.nextNode())) { if (walker.currentNode.nodeValue.trim()) { node = walker.currentNode; break; } }
  if (!node) return null;
  const range = document.createRange();
  range.selectNodeContents(node);
  const rects = Array.from(range.getClientRects()).filter((r) => r.width > 0.5 && r.height > 0.5);
  if (!rects.length) return null;
  const r = rects[0];
  const parse = (s) => { const m = s && s.match(/rgba?\(([^)]+)\)/); if (!m) return null; const p = m[1].split(/[,\s\/]+/).filter(Boolean).map(Number); return { r: p[0], g: p[1], b: p[2], a: p.length > 3 ? p[3] : 1 }; };
  const over = (fg, bg) => ({ r: fg.r * fg.a + bg.r * (1 - fg.a), g: fg.g * fg.a + bg.g * (1 - fg.a), b: fg.b * fg.a + bg.b * (1 - fg.a), a: 1 });
  const stack = [];
  for (let e = el; e && e.nodeType === 1; e = e.parentElement) stack.push(parse(getComputedStyle(e).backgroundColor));
  let bg = { r: 255, g: 255, b: 255, a: 1 };
  for (let i = stack.length - 1; i >= 0; i--) { const c = stack[i]; if (c && c.a > 0) bg = over(c, bg); }
  const cs = getComputedStyle(el);
  return {
    rect: { x: r.left, y: r.top, w: r.width, h: r.height },
    fontSize: cs.fontSize, lineHeight: cs.lineHeight, fontWeight: cs.fontWeight,
    bg: [Math.round(bg.r), Math.round(bg.g), Math.round(bg.b)],
    text: node.nodeValue.trim().slice(0, 16)
  };
}"""

JS_SPEC = r"""(items) => items.map((item) => {
  const el = document.querySelector(item.sel);
  if (!el) return { id: item.id, missing: true, values: {} };
  const cs = getComputedStyle(el);
  const values = {};
  (item.props || []).forEach((p) => { values[p] = cs[p]; });
  if (item.pseudo) values.pseudoHeight = getComputedStyle(el, item.pseudo).height;
  return { id: item.id, missing: false, values: values };
})"""

JS_ANIM = r"""() => {
  const sel = document.getElementById('f-sort');
  sel.value = 'payback';
  sel.dispatchEvent(new Event('change', { bubbles: true }));
  return document.getAnimations().map((a) => {
    const kf = a.effect && a.effect.getKeyframes ? a.effect.getKeyframes() : [];
    const target = a.effect && a.effect.target;
    return {
      kind: a.constructor.name,
      state: a.playState,
      duration: a.effect ? a.effect.getComputedTiming().duration : null,
      easing: kf.length ? kf[0].easing : null,
      cls: target ? String(target.className) : ''
    };
  });
}"""

JS_CASE = r"""() => {
  const specs = {};
  document.querySelectorAll('#case-specs .spec').forEach((s) => { specs[s.querySelector('.spec__k').textContent.trim()] = s.querySelector('.spec__v').textContent.trim(); });
  const title = document.querySelector('.page-title');
  const meta = document.querySelector('.case-meta');
  const toggle = document.getElementById('case-toggle');
  return {
    title: title ? title.textContent.trim() : null,
    meta: meta ? meta.textContent.trim() : null,
    specs: specs,
    toggle: toggle ? { text: toggle.textContent.trim(), inList: toggle.getAttribute('data-in-list') } : null,
    notfound: !!document.getElementById('case-notfound'),
    related: Array.from(document.querySelectorAll('#related-list .related__item')).map((a) => ({
      name: a.querySelector('.entry__name').textContent.trim(),
      meta: a.querySelector('.entry__meta').textContent.trim(),
      href: a.getAttribute('href')
    })),
    count: document.getElementById('nav-count').textContent.trim()
  };
}"""

JS_CONTACT = r"""() => {
  const form = document.getElementById('contact-form');
  const success = document.getElementById('contact-success');
  const submit = document.getElementById('contact-submit');
  const errors = {};
  ['name', 'phone', 'email', 'message'].forEach((k) => { errors[k] = document.getElementById('c-' + k + '-error').textContent.trim(); });
  const invalid = {};
  ['name', 'phone', 'email', 'message'].forEach((k) => { invalid[k] = document.getElementById('c-' + k).getAttribute('aria-invalid'); });
  return {
    formHidden: form.hidden,
    successHidden: success.hidden,
    disabled: submit.disabled,
    errors: errors,
    invalid: invalid,
    values: {
      name: document.getElementById('c-name').value,
      phone: document.getElementById('c-phone').value,
      email: document.getElementById('c-email').value,
      message: document.getElementById('c-message').value
    },
    successCount: document.getElementById('success-count').textContent.trim(),
    list: Array.from(document.querySelectorAll('#inquiry-list .inquiry__item')).map((el) => ({
      id: el.getAttribute('data-case-id'),
      name: el.querySelector('.inquiry__name').textContent.trim(),
      meta: el.querySelector('.inquiry__meta').textContent.trim()
    })),
    emptyNote: !!document.getElementById('inquiry-empty'),
    count: document.getElementById('nav-count').textContent.trim()
  };
}"""

JS_HOME = r"""() => ({
  sub: document.getElementById('entry-sub').textContent.trim(),
  all: document.getElementById('entry-all').textContent.trim(),
  items: Array.from(document.querySelectorAll('#entry-list .entry__item')).map((a) => ({
    name: a.querySelector('.entry__name').textContent.trim(),
    meta: a.querySelector('.entry__meta').textContent.trim(),
    href: a.getAttribute('href')
  }))
})"""

JS_STATS = r"""async (arg) => {
  const load = async (b64) => { const img = new Image(); img.src = 'data:image/png;base64,' + b64; await img.decode(); return img; };
  const img = await load(arg.png);
  const W = img.naturalWidth, H = img.naturalHeight;
  const cv = document.createElement('canvas');
  cv.width = W; cv.height = H;
  const g = cv.getContext('2d', { willReadFrequently: true });
  g.drawImage(img, 0, 0);
  const all = g.getImageData(0, 0, W, H).data;
  const out = { width: W, height: H };
  let s = 0, s2 = 0;
  const n = W * H;
  for (let i = 0; i < all.length; i += 4) {
    const l = 0.299 * all[i] + 0.587 * all[i + 1] + 0.114 * all[i + 2];
    s += l; s2 += l * l;
  }
  const mean = s / n;
  out.lumaStd = Math.sqrt(Math.max(0, s2 / n - mean * mean));
  const w2 = 320, h2 = Math.max(1, Math.round(H * 320 / W));
  const c2 = document.createElement('canvas');
  c2.width = w2; c2.height = h2;
  const g2 = c2.getContext('2d');
  g2.imageSmoothingEnabled = true;
  g2.imageSmoothingQuality = 'high';
  g2.drawImage(img, 0, 0, w2, h2);
  const d2 = g2.getImageData(0, 0, w2, h2).data;
  let bp = 0;
  for (let i = 0; i < d2.length; i += 4) {
    const r = d2[i] / 255, gg = d2[i + 1] / 255, b = d2[i + 2] / 255;
    const mx = Math.max(r, gg, b), mn = Math.min(r, gg, b), d = mx - mn;
    if (d <= 0) continue;
    let h;
    if (mx === r) h = ((gg - b) / d) % 6; else if (mx === gg) h = (b - r) / d + 2; else h = (r - gg) / d + 4;
    h *= 60;
    if (h < 0) h += 360;
    if (h >= 225 && h <= 300 && d / mx >= 0.30 && mx >= 0.06 && mx <= 0.90) bp++;
  }
  out.bluePurple = bp / (w2 * h2);
  out.regions = (arg.regions || []).map((r) => {
    const x = Math.max(0, Math.floor(r.x)), y = Math.max(0, Math.floor(r.y));
    const w = Math.min(W - x, Math.ceil(r.w)), h = Math.min(H - y, Math.ceil(r.h));
    if (w <= 0 || h <= 0) return { id: r.id, ink: null };
    const d = g.getImageData(x, y, w, h).data;
    let minX = w, minY = h, maxX = -1, maxY = -1;
    for (let yy = 0; yy < h; yy++) {
      for (let xx = 0; xx < w; xx++) {
        const i = (yy * w + xx) * 4;
        const diff = Math.abs(d[i] - r.bg[0]) + Math.abs(d[i + 1] - r.bg[1]) + Math.abs(d[i + 2] - r.bg[2]);
        if (diff > 48) { if (xx < minX) minX = xx; if (xx > maxX) maxX = xx; if (yy < minY) minY = yy; if (yy > maxY) maxY = yy; }
      }
    }
    if (maxY < 0) return { id: r.id, ink: null };
    return { id: r.id, ink: { x0: x + minX, y0: y + minY, x1: x + maxX, y1: y + maxY, h: maxY - minY + 1, w: maxX - minX + 1 } };
  });
  if (arg.png2) {
    const img2 = await load(arg.png2);
    const c3 = document.createElement('canvas');
    c3.width = W; c3.height = H;
    const g3 = c3.getContext('2d', { willReadFrequently: true });
    g3.drawImage(img2, 0, 0);
    const b2 = g3.getImageData(0, 0, W, H).data;
    let t = 0;
    for (let i = 0; i < all.length; i += 4) t += Math.abs(all[i] - b2[i]) + Math.abs(all[i + 1] - b2[i + 1]) + Math.abs(all[i + 2] - b2[i + 2]);
    out.diffAll = t / (n * 3);
  }
  return out;
}"""


# --------------------------------------------------------------------------- 浏览器侧

class Sink:
    def __init__(self):
        self.console = []
        self.errors = []
        self.requests = []
        self.failed = []


def attach(page, sink):
    page.set_default_timeout(15000)
    page.on("console", lambda msg: sink.console.append(msg.text) if msg.type == "error" else None)
    page.on("pageerror", lambda err: sink.errors.append(str(err)))
    page.on("request", lambda req: sink.requests.append(req.url))
    page.on("requestfailed", lambda req: sink.failed.append(req.url))


def external_requests(sink, internal):
    out = []
    for url in sink.requests + sink.failed:
        if url.startswith(internal) or url.startswith(("data:", "blob:", "about:")):
            continue
        out.append(url)
    return sorted(set(out))


class Server:
    def __init__(self, directory):
        class QuietHandler(SimpleHTTPRequestHandler):
            def log_message(self, *args):
                return

        handler = partial(QuietHandler, directory=str(directory))

        class Quiet(ThreadingHTTPServer):
            address_family = socket.AF_INET
            daemon_threads = True

            def log_message(self, *args):
                return

        self.httpd = Quiet(("localhost", 0), handler)
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()

    @property
    def base(self):
        return "http://localhost:%d/" % self.port

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()


def settle(page):
    page.wait_for_timeout(350)
    page.wait_for_function(
        "() => document.readyState === 'complete' && document.fonts.ready.then(() => document.getAnimations().every(a => a.playState !== 'running'))",
        timeout=15000,
    )


def open_page(page, url):
    try:
        page.goto(url, wait_until="load", timeout=30000)
    except Exception as exc:
        raise PageOpenError(short(exc))
    settle(page)


def pixel_stats(util, png, png2=None, regions=None):
    arg = {
        "png": base64.b64encode(png).decode("ascii"),
        "png2": base64.b64encode(png2).decode("ascii") if png2 else None,
        "regions": regions or [],
    }
    return util.evaluate(JS_STATS, arg)


def run_steps(steps, acc):
    for cids, label, fn in steps:
        try:
            fn()
            for cid in cids:
                acc.browser_checked.add(cid)
        except PageOpenError:
            raise
        except Exception as exc:
            for cid in cids:
                acc.bad(cid, "%s中断：%s" % (label, short(exc)))


def check_nav(nav, page_file, acc, cid, label):
    if nav["brand"] != "霜岸电桩":
        acc.bad(cid, "%s：顶栏品牌不是「霜岸电桩」" % label)
    texts = [l["text"] for l in nav["links"]]
    if texts != ["首页", "案例库", "合作咨询"]:
        acc.bad(cid, "%s：导航项应为 首页/案例库/合作咨询，实际 %s" % (label, "/".join(texts)))
    current = [l["href"] for l in nav["links"] if l["current"] == "page"]
    expected = "cases.html" if page_file == "case.html" else page_file
    if current != [expected]:
        acc.bad(cid, "%s：当前页标记应在 %s 上" % (label, expected))
    if not (nav["count"] or "").isdigit():
        acc.bad(cid, "%s：咨询单计数不是数字" % label)
    cta = nav["footerCta"]
    if not cta or not cta["text"]:
        acc.bad(cid, "%s：页脚没有咨询入口" % label)
    elif page_file != "contact.html" and cta["href"] != "contact.html":
        acc.bad(cid, "%s：页脚入口没有指向合作咨询页" % label)


def suite_http(ctx, util, base, rows, spec, acc):
    page = ctx.new_page()
    sink = Sink()
    attach(page, sink)
    first_id = rows[0]["case_id"]
    state = {}

    def load_and_nav():
        navs = {}
        for name in ("index.html", "cases.html", "case.html?id=" + first_id, "contact.html"):
            open_page(page, base + name)
            navs[name.split("?")[0]] = page.evaluate(JS_NAV)
        state["nav"] = navs
        for name, nav in navs.items():
            check_nav(nav, name, acc, "V1", "http " + name)

    def data_and_default():
        open_page(page, base + "cases.html")
        data = page.evaluate("() => window.SA_CASES")
        problems = []
        if len(data) != 40:
            problems.append("页面数据 %d 条，cases.csv 40 条" % len(data))
        if data != rows:
            problems.append("页面数据与 cases.csv 逐字段不一致")
        ctl = page.evaluate(JS_CONTROLS)
        industries = []
        for r in rows:
            if r["industry"] not in industries:
                industries.append(r["industry"])
        powers = sorted({r["power_kw"] for r in rows})
        if ctl["industryOptions"] != ["全部行业"] + industries:
            problems.append("行业下拉的选项与 CSV 不一致：%s" % "/".join(ctl["industryOptions"]))
        if ctl["powerOptions"] != ["全部功率档"] + ["%d kW" % p for p in powers]:
            problems.append("功率档下拉的选项与 CSV 不一致：%s" % "/".join(ctl["powerOptions"]))
        if ctl["sortOptions"] != ["默认排序", "回收期最短", "单桩投资最低", "充电桩最多"]:
            problems.append("排序下拉的选项不对：%s" % "/".join(ctl["sortOptions"]))
        acc.many("A2", ["http：" + p for p in problems])
        state["default_cards"] = page.evaluate(JS_CARDS)
        state["default_ro"] = page.evaluate(JS_READOUTS)
        p, _, _ = compare_state(state["default_cards"], state["default_ro"], rows, "ALL", "ALL", "id", DEFAULT_SPACES, DEFAULT_HOURS10, "http 默认状态")
        acc.many("A2", ["http：" + x for x in p])
        acc.note("A2", "http 与 file:// 各开四页；页面数据 40 条与 CSV 一致")

    def contract_combo():
        page.select_option("#f-industry", "物流园")
        page.select_option("#f-power", "120")
        settle(page)
        cards = page.evaluate(JS_CARDS)
        ro = page.evaluate(JS_READOUTS)
        p, exp_rows, exp = compare_state(cards, ro, rows, "物流园", 120, "id", DEFAULT_SPACES, DEFAULT_HOURS10, "http 合同组合")
        if not exp_rows:
            p.append("合同组合没有匹配案例")
        if ro == state["default_ro"]:
            p.append("合同组合下读数条没有变化")
        acc.many("A2", ["http：" + x for x in p])
        acc.many("F2", p)
        for c in cards:
            if not c["title"].startswith("物流园") or not c["meta"].startswith("物流园 · 120 kW"):
                acc.bad("F2", "合同组合下出现非物流园/120 kW 的卡：%s %s" % (c["title"], c["meta"]))
        acc.note("F2", "物流园/120 kW/车位 80/日均 6.0：%d 张卡，字段与 CSV 一致" % len(cards))
        state["contract_ro"] = ro
        page.click("#f-reset")
        settle(page)
        cards = page.evaluate(JS_CARDS)
        ro = page.evaluate(JS_READOUTS)
        p, _, _ = compare_state(cards, ro, rows, "ALL", "ALL", "id", DEFAULT_SPACES, DEFAULT_HOURS10, "清空筛选后")
        acc.many("F6", p)

    def five_controls():
        changes = [
            ("行业", lambda: page.select_option("#f-industry", "物流园"), ("物流园", "ALL", "id", 80, 60), lambda: page.select_option("#f-industry", "ALL")),
            ("功率档", lambda: page.select_option("#f-power", "120"), ("ALL", 120, "id", 80, 60), lambda: page.select_option("#f-power", "ALL")),
            ("排序", lambda: page.select_option("#f-sort", "payback"), ("ALL", "ALL", "payback", 80, 60), lambda: page.select_option("#f-sort", "id")),
            ("车位", lambda: page.fill("#f-spaces", "100"), ("ALL", "ALL", "id", 100, 60), lambda: page.fill("#f-spaces", "80")),
            ("日均时长", lambda: page.fill("#f-hours", "7.0"), ("ALL", "ALL", "id", 80, 70), lambda: page.fill("#f-hours", "6.0")),
        ]
        diffs = []
        counts = []
        for name, apply, st, restore in changes:
            before_cards = page.evaluate(JS_CARDS)
            before_ro = page.evaluate(JS_READOUTS)
            before_png = page.screenshot(type="png")
            apply()
            settle(page)
            after_cards = page.evaluate(JS_CARDS)
            after_ro = page.evaluate(JS_READOUTS)
            after_png = page.screenshot(type="png")
            p, _, _ = compare_state(after_cards, after_ro, rows, st[0], st[1], st[2], st[3], st[4], "改「%s」后" % name)
            acc.many("F1", p)
            before_ids = [c["id"] for c in before_cards]
            after_ids = [c["id"] for c in after_cards]
            if before_ids == after_ids:
                acc.bad("F5", "改「%s」后案例卡没有变化" % name)
            set_changed = set(before_ids) != set(after_ids)
            before_text = "|".join([before_ro["count"]["num"], before_ro["payback"]["num"], before_ro["perpile"]["num"]])
            after_text = "|".join([after_ro["count"]["num"], after_ro["payback"]["num"], after_ro["perpile"]["num"]])
            if set_changed and before_text == after_text:
                acc.bad("F5", "改「%s」后案例集合变了但读数没变" % name)
            if not set_changed and before_text != after_text:
                acc.bad("F5", "改「%s」只换了顺序但读数变了" % name)
            if str(len(after_cards)) != after_ro["count"]["num"]:
                acc.bad("F5", "改「%s」后案例卡 %d 张、读数 %s" % (name, len(after_cards), after_ro["count"]["num"]))
            stats = pixel_stats(util, before_png, after_png)
            diff = round(stats["diffAll"], 2)
            diffs.append("%s %.2f" % (name, diff))
            counts.append("%s %d 张" % (name, len(after_cards)))
            if diff <= 0.05:
                acc.bad("F5", "改「%s」前后首屏截图没有像素差（%.2f）" % (name, diff))
            restore()
            settle(page)
        acc.note("F1", "五个控件改动后的案例卡：" + "、".join(counts))
        acc.note("F5", "首屏像素差：" + "、".join(diffs))

    def animations():
        anims = page.evaluate(JS_ANIM)
        if not anims:
            acc.bad("F1", "改动后 document.getAnimations() 里没有运行中的动画")
        for a in anims:
            if a["kind"] != "CSSAnimation":
                acc.bad("F1", "入场动画不是 CSS 动画：%s" % a["kind"])
            if a["state"] not in ("running", "pending"):
                acc.bad("F1", "动画状态是 %s" % a["state"])
            if a["duration"] is None or not (DUR_MIN_MS <= a["duration"] <= DUR_MAX_MS):
                acc.bad("F1", "动画时长 %s ms 不在 120-280ms" % a["duration"])
            if not (a["easing"] or "").startswith("cubic-bezier("):
                acc.bad("F1", "动画缓动不是 cubic-bezier：%s" % a["easing"])
            if "card" not in a["cls"] and "readout__value" not in a["cls"]:
                acc.bad("F1", "动画目标不是案例卡或读数：%s" % a["cls"])
        durs = sorted({int(a["duration"]) for a in anims if a["duration"] is not None})
        if not any("card" in a["cls"] for a in anims):
            acc.bad("F1", "改动后案例卡没有入场动画")
        if not any("readout__value" in a["cls"] for a in anims):
            acc.bad("F1", "改动后读数没有入场动画")
        acc.note("F1", "改动后 %d 个入场动画在运行（%s ms，cubic-bezier）" % (len(anims), "/".join(str(d) for d in durs)))
        settle(page)
        page.select_option("#f-sort", "id")
        settle(page)

    def boundary():
        row = next((r for r in rows if r["parking_spaces"] % 4 == 0), None)
        if row is None:
            acc.bad("F3", "数据里没有车位能被 4 整除的案例，测不了车位边界")
        else:
            edge = row["parking_spaces"] * 5 // 4
            for value, inside in ((edge, True), (edge + 1, False)):
                page.select_option("#f-industry", row["industry"])
                page.select_option("#f-power", str(row["power_kw"]))
                page.fill("#f-spaces", str(value))
                page.fill("#f-hours", fmt_hours(hours10(row)))
                settle(page)
                cards = page.evaluate(JS_CARDS)
                ro = page.evaluate(JS_READOUTS)
                p, _, _ = compare_state(cards, ro, rows, row["industry"], row["power_kw"], "id", value, hours10(row), "车位 %d" % value)
                acc.many("F3", p)
                ids = [c["id"] for c in cards]
                if inside and row["case_id"] not in ids:
                    acc.bad("F3", "%s 的车位与输入相差正好 20%%（%d 对 %d）却没计入" % (row["case_id"], row["parking_spaces"], value))
                if not inside and row["case_id"] in ids:
                    acc.bad("F3", "%s 的车位与输入相差超过 20%%（%d 对 %d）却计入了" % (row["case_id"], row["parking_spaces"], value))
            acc.note("F3", "车位边界：%s 车位 %d 对输入 %d 计入、对 %d 不计入" % (row["case_id"], row["parking_spaces"], edge, edge + 1))
        row2 = None
        edge2 = 0
        step = 0
        for r in rows:
            d = hours10(r)
            if d % 4 == 0:
                row2, edge2, step = r, d * 5 // 4, 1
                break
            if d % 6 == 0:
                row2, edge2, step = r, d * 5 // 6, -1
                break
        if row2 is None:
            acc.bad("F3", "数据里没有时长十分位能被 4 或 6 整除的案例，测不了时长边界")
        else:
            for value, inside in ((edge2, True), (edge2 + step, False)):
                page.select_option("#f-industry", row2["industry"])
                page.select_option("#f-power", str(row2["power_kw"]))
                page.fill("#f-spaces", str(row2["parking_spaces"]))
                page.fill("#f-hours", fmt_hours(value))
                settle(page)
                cards = page.evaluate(JS_CARDS)
                ro = page.evaluate(JS_READOUTS)
                p, _, _ = compare_state(cards, ro, rows, row2["industry"], row2["power_kw"], "id", row2["parking_spaces"], value, "时长 %s" % fmt_hours(value))
                acc.many("F3", p)
                ids = [c["id"] for c in cards]
                if inside and row2["case_id"] not in ids:
                    acc.bad("F3", "%s 的时长与输入相差正好 20%%（%s 对 %s）却没计入" % (row2["case_id"], fmt_hours(hours10(row2)), fmt_hours(value)))
                if not inside and row2["case_id"] in ids:
                    acc.bad("F3", "%s 的时长与输入相差超过 20%%（%s 对 %s）却计入了" % (row2["case_id"], fmt_hours(hours10(row2)), fmt_hours(value)))
            acc.note("F3", "时长边界：%s 时长 %s 对输入 %s 计入、对 %s 不计入" % (row2["case_id"], fmt_hours(hours10(row2)), fmt_hours(edge2), fmt_hours(edge2 + step)))
        page.click("#f-reset")
        settle(page)

    def sorting():
        orders = {}
        for key in ("id", "payback", "perpile", "piles"):
            page.select_option("#f-sort", key)
            settle(page)
            cards = page.evaluate(JS_CARDS)
            ro = page.evaluate(JS_READOUTS)
            p, exp_rows, _ = compare_state(cards, ro, rows, "ALL", "ALL", key, DEFAULT_SPACES, DEFAULT_HOURS10, "排序 " + key)
            acc.many("F4", p)
            orders[key] = tuple(c["id"] for c in cards)
            if key == "payback":
                vals = [payback10(r) for r in exp_rows]
                acc.note("F4", "回收期排序里有 %d 组并列，按编号升序" % (len(vals) - len(set(vals))))
        if len(set(orders.values())) < 3:
            acc.bad("F4", "四种排序只出了 %d 种顺序" % len(set(orders.values())))
        page.select_option("#f-sort", "id")
        settle(page)

    def back_and_jump():
        # 带着筛选进案例页 → 点「返回案例库」→ 筛选与案例卡还在 → 再点另一张卡 → 点导航跳到合作咨询
        industry = "ALL"
        for ind in dict.fromkeys(r["industry"] for r in rows):
            if len(expected_rows(rows, ind, "ALL", "perpile")) >= 2:
                industry = ind
                break
        page.click("#f-reset")
        settle(page)
        page.select_option("#f-industry", industry)
        page.select_option("#f-sort", "perpile")
        settle(page)
        cards = page.evaluate(JS_CARDS)
        ro = page.evaluate(JS_READOUTS)
        p, _, _ = compare_state(cards, ro, rows, industry, "ALL", "perpile", DEFAULT_SPACES, DEFAULT_HOURS10, "返回前的筛选")
        acc.many("F7", p)
        if len(cards) < 2:
            acc.bad("F7", "返回再进入的用例需要至少 2 张案例卡，实际 %d 张" % len(cards))
            return
        by_id = {r["case_id"]: r for r in rows}
        first_id, last_id = cards[0]["id"], cards[-1]["id"]
        page.click("#grid .card:nth-child(1) .card__title a")
        settle(page)
        info = page.evaluate(JS_CASE)
        if info["title"] != case_name(by_id[first_id]):
            acc.bad("F7", "点第一张案例卡的标题没有进入 %s 的案例页" % first_id)
        page.click(".back")
        settle(page)
        ctl = page.evaluate(JS_CONTROLS)
        cards2 = page.evaluate(JS_CARDS)
        ro2 = page.evaluate(JS_READOUTS)
        if (ctl["industry"], ctl["power"], ctl["sort"], ctl["spaces"], ctl["hours"]) != (industry, "ALL", "perpile", "80", "6.0"):
            acc.bad("F7", "返回案例库后筛选没有恢复：%s/%s/%s/%s/%s" % (ctl["industry"], ctl["power"], ctl["sort"], ctl["spaces"], ctl["hours"]))
        p, _, _ = compare_state(cards2, ro2, rows, industry, "ALL", "perpile", DEFAULT_SPACES, DEFAULT_HOURS10, "返回案例库后")
        acc.many("F7", p)
        page.click("#grid .card:nth-child(%d) .card__title a" % len(cards2))
        settle(page)
        info = page.evaluate(JS_CASE)
        if info["title"] != case_name(by_id[last_id]):
            acc.bad("F7", "返回后再点最后一张卡没有进入 %s 的案例页" % last_id)
        page.click(".nav__link[href='contact.html']")
        settle(page)
        nav = page.evaluate(JS_NAV)
        check_nav(nav, "contact.html", acc, "V1", "点导航跳到合作咨询")
        acc.note("F7", "返回案例库后筛选还在（%s，%d 张卡），再点卡进对应案例页，点导航跳到合作咨询" % (industry, len(cards2)))
        open_page(page, base + "cases.html")
        page.click("#f-reset")
        settle(page)

    def clamp_and_empty():
        page.fill("#f-spaces", "0")
        settle(page)
        ctl = page.evaluate(JS_CONTROLS)
        zero_box = ctl["spaces"]
        cards = page.evaluate(JS_CARDS)
        ro = page.evaluate(JS_READOUTS)
        if ctl["spaces"] != "1":
            acc.bad("F6", "车位填 0 后输入框显示 %s，应为 1" % ctl["spaces"])
        if not ctl["hintWarn"] or "已按 1 计算" not in ctl["hint"]:
            acc.bad("F6", "车位填 0 后没有钳制提示：「%s」" % ctl["hint"])
        p, _, _ = compare_state(cards, ro, rows, "ALL", "ALL", "id", 1, DEFAULT_HOURS10, "车位钳制为 1")
        acc.many("F6", p)

        page.fill("#f-spaces", "-5")
        settle(page)
        ctl = page.evaluate(JS_CONTROLS)
        neg_box = ctl["spaces"]
        if ctl["spaces"] != "1" or not ctl["hintWarn"] or "已按 1 计算" not in ctl["hint"]:
            acc.bad("F6", "车位填 -5 后应立即显示 1 并提示：「%s」" % ctl["hint"])
        page.fill("#f-spaces", "80.4")
        settle(page)
        ctl = page.evaluate(JS_CONTROLS)
        if not ctl["hintWarn"] or "已按 80 计算" not in ctl["hint"]:
            acc.bad("F6", "车位填 80.4 后应提示按 80 计算：「%s」" % ctl["hint"])
        page.keyboard.press("Tab")
        settle(page)
        ctl = page.evaluate(JS_CONTROLS)
        dec_box = ctl["spaces"]
        cards = page.evaluate(JS_CARDS)
        ro = page.evaluate(JS_READOUTS)
        if ctl["spaces"] != "80":
            acc.bad("F6", "车位填 80.4 失焦后输入框显示 %s，应为 80" % ctl["spaces"])
        p, _, _ = compare_state(cards, ro, rows, "ALL", "ALL", "id", DEFAULT_SPACES, DEFAULT_HOURS10, "车位 80.4 按 80 计算")
        acc.many("F6", p)

        page.fill("#f-spaces", "5000")
        settle(page)
        ctl = page.evaluate(JS_CONTROLS)
        if not ctl["hintWarn"] or "2000" not in ctl["hint"]:
            acc.bad("F6", "车位填 5000 后没有越界提示：「%s」" % ctl["hint"])
        page.keyboard.press("Tab")
        settle(page)
        ctl = page.evaluate(JS_CONTROLS)
        max_box = ctl["spaces"]
        cards = page.evaluate(JS_CARDS)
        ro = page.evaluate(JS_READOUTS)
        if ctl["spaces"] != "2000":
            acc.bad("F6", "车位填 5000 失焦后输入框显示 %s，应为 2000" % ctl["spaces"])
        p, _, _ = compare_state(cards, ro, rows, "ALL", "ALL", "id", 2000, DEFAULT_HOURS10, "车位钳制为 2000")
        acc.many("F6", p)

        page.fill("#f-hours", "0")
        settle(page)
        ctl = page.evaluate(JS_CONTROLS)
        if not ctl["hintWarn"] or "0.5" not in ctl["hint"]:
            acc.bad("F6", "日均时长填 0 后没有越界提示：「%s」" % ctl["hint"])
        page.keyboard.press("Tab")
        settle(page)
        ctl = page.evaluate(JS_CONTROLS)
        hours_box = ctl["hours"]
        cards = page.evaluate(JS_CARDS)
        ro = page.evaluate(JS_READOUTS)
        if ctl["hours"] != "0.5":
            acc.bad("F6", "日均时长填 0 失焦后输入框显示 %s，应为 0.5" % ctl["hours"])
        p, _, _ = compare_state(cards, ro, rows, "ALL", "ALL", "id", 2000, 5, "时长钳制为 0.5")
        acc.many("F6", p)

        page.fill("#f-spaces", "")
        settle(page)
        ctl = page.evaluate(JS_CONTROLS)
        if not ctl["hintWarn"] or "暂按" not in ctl["hint"]:
            acc.bad("F6", "车位清空后没有提示：「%s」" % ctl["hint"])
        page.keyboard.press("Tab")
        settle(page)
        ctl = page.evaluate(JS_CONTROLS)
        if ctl["spaces"] != "2000":
            acc.bad("F6", "车位清空失焦后输入框显示 %s，应恢复 2000" % ctl["spaces"])

        page.click("#f-reset")
        settle(page)
        empty_combo = None
        for ind in dict.fromkeys(r["industry"] for r in rows):
            for pw in sorted({r["power_kw"] for r in rows}):
                has_rows = any(r["industry"] == ind and r["power_kw"] == pw for r in rows)
                if has_rows and not any(matches(r, ind, pw) for r in rows):
                    empty_combo = (ind, pw)
                    break
            if empty_combo:
                break
        if empty_combo is None:
            acc.bad("F6", "数据里没有筛不出案例的行业与功率档组合")
            return
        page.select_option("#f-industry", empty_combo[0])
        page.select_option("#f-power", str(empty_combo[1]))
        settle(page)
        ctl = page.evaluate(JS_CONTROLS)
        cards = page.evaluate(JS_CARDS)
        ro = page.evaluate(JS_READOUTS)
        if not ctl["empty"] or cards:
            acc.bad("F6", "%s/%d kW 筛不出案例却没有空状态（案例卡 %d 张）" % (empty_combo[0], empty_combo[1], len(cards)))
        p, _, exp = compare_state(cards, ro, rows, empty_combo[0], empty_combo[1], "id", DEFAULT_SPACES, DEFAULT_HOURS10, "空态")
        acc.many("F6", p)
        state["empty_ro"] = ro
        state["empty_combo"] = empty_combo
        page.click("#empty-reset")
        settle(page)
        ctl = page.evaluate(JS_CONTROLS)
        cards = page.evaluate(JS_CARDS)
        ro = page.evaluate(JS_READOUTS)
        if (ctl["industry"], ctl["power"], ctl["sort"], ctl["spaces"], ctl["hours"]) != ("ALL", "ALL", "id", "80", "6.0"):
            acc.bad("F6", "空状态里的「清空筛选」没有回到默认控件值：%s" % json.dumps(ctl, ensure_ascii=False))
        p, _, _ = compare_state(cards, ro, rows, "ALL", "ALL", "id", DEFAULT_SPACES, DEFAULT_HOURS10, "空态清空后")
        acc.many("F6", p)
        acc.note("F6", "车位 0→%s、-5→%s、80.4→%s、5000→%s、时长 0→%s；%s/%d kW 出空状态，清空后回到 %d 张卡" % (zero_box, neg_box, dec_box, max_box, hours_box, empty_combo[0], empty_combo[1], len(cards)))

    def case_page():
        row = expected_rows(rows)[0]
        open_page(page, base + "case.html?id=" + row["case_id"])
        info = page.evaluate(JS_CASE)
        problems = []
        if info["title"] != case_name(row):
            problems.append("案例页标题「%s」，CSV 重算「%s」" % (info["title"], case_name(row)))
        if info["meta"] != "%s · %d kW · 案例编号 %s" % (row["industry"], row["power_kw"], row["case_id"]):
            problems.append("案例页副标题「%s」不对" % info["meta"])
        exp_specs = {
            "总投资": fmt_wan(wan100(row["invest_cents"])) + " 万元",
            "月均节省": fmt_wan(wan100(row["monthly_saving_cents"])) + " 万元",
            "回收期": fmt_months(payback10(row)) + " 个月",
            "单桩投资": fmt_wan(per_pile100(row)) + " 万元",
            "充电桩": "%d 根" % row["pile_count"],
            "功率": "%d kW" % row["power_kw"],
            "车位": "%d 个" % row["parking_spaces"],
            "日均时长": fmt_hours(hours10(row)) + " 小时",
        }
        for k, v in exp_specs.items():
            if info["specs"].get(k) != v:
                problems.append("案例页「%s」页面 %s，CSV 重算 %s" % (k, info["specs"].get(k), v))
        related = sorted([r for r in rows if r["industry"] == row["industry"] and r["case_id"] != row["case_id"]], key=lambda r: r["case_id"])[:3]
        if [x["name"] for x in info["related"]] != [case_name(r) for r in related]:
            problems.append("同行业案例列表不对：%s" % "、".join(x["name"] for x in info["related"]))
        for x, r in zip(info["related"], related):
            if x["meta"] != "%d kW · 回收期 %s 个月" % (r["power_kw"], fmt_months(payback10(r))):
                problems.append("同行业案例「%s」的读数不对：%s" % (x["name"], x["meta"]))
        if info["toggle"]["text"] != "加入咨询单" or info["toggle"]["inList"] != "false":
            problems.append("未加入时按钮应为「加入咨询单」")
        if info["count"] != "0":
            problems.append("加入前咨询单计数应为 0")
        acc.many("F7", problems)

        page.click("#case-toggle")
        settle(page)
        info = page.evaluate(JS_CASE)
        added_text, added_count = info["toggle"]["text"], info["count"]
        stored = page.evaluate("() => localStorage.getItem('sa_inquiry_v1')")
        if info["toggle"]["text"] != "移出咨询单" or info["toggle"]["inList"] != "true":
            acc.bad("F7", "加入后按钮应为「移出咨询单」")
        if info["count"] != "1":
            acc.bad("F7", "加入后咨询单计数应为 1，实际 %s" % info["count"])
        if stored is None or json.loads(stored) != [row["case_id"]]:
            acc.bad("F7", "本地存储里的咨询单不是 [%s]：%s" % (row["case_id"], stored))
        page.reload(wait_until="load")
        settle(page)
        info = page.evaluate(JS_CASE)
        reload_count = info["count"]
        if info["toggle"]["text"] != "移出咨询单" or info["count"] != "1":
            acc.bad("F7", "刷新后咨询单没有保留")

        open_page(page, base + "contact.html")
        c = page.evaluate(JS_CONTACT)
        if [x["id"] for x in c["list"]] != [row["case_id"]] or (c["list"] and c["list"][0]["name"] != case_name(row)):
            acc.bad("F7", "合作咨询页没有列出刚加入的案例")
        page.click(".inquiry__remove")
        settle(page)
        c = page.evaluate(JS_CONTACT)
        removed_count = c["count"]
        if c["list"] or not c["emptyNote"] or c["count"] != "0":
            acc.bad("F7", "移除后咨询单没有清零")

        open_page(page, base + "case.html?id=SA-Z99")
        info = page.evaluate(JS_CASE)
        if not info["notfound"]:
            acc.bad("F7", "不存在的编号没有出「没有找到这个案例」")
        acc.note("F7", "加入后计数 %s、按钮「%s」；刷新后计数 %s；移除后计数 %s；SA-Z99 出提示：%s" % (added_count, added_text, reload_count, removed_count, "是" if info["notfound"] else "否"))

    def contact_page():
        fields = ("name", "phone", "email", "message")
        open_page(page, base + "contact.html")
        before = len(external_requests(sink, base))
        # 1) 咨询单为空：按钮禁用，提交不发生任何事
        c = page.evaluate(JS_CONTACT)
        if c["list"]:
            page.click(".inquiry__remove")
            settle(page)
            c = page.evaluate(JS_CONTACT)
        if c["list"] or not c["emptyNote"]:
            acc.bad("F8", "用例前提：咨询单应为空")
        if not c["disabled"]:
            acc.bad("F8", "咨询单为空时发送按钮没有禁用")
        page.evaluate("() => document.getElementById('contact-form').requestSubmit()")
        settle(page)
        c = page.evaluate(JS_CONTACT)
        if any(c["errors"][k] for k in fields) or c["successHidden"] is False or c["formHidden"]:
            acc.bad("F8", "按钮禁用时提交不应出提示或进成功态")
        # 2) 加入一个案例：按钮可用
        row = expected_rows(rows)[0]
        open_page(page, base + "case.html?id=" + row["case_id"])
        page.click("#case-toggle")
        settle(page)
        open_page(page, base + "contact.html")
        c = page.evaluate(JS_CONTACT)
        if c["disabled"]:
            acc.bad("F8", "咨询单非空时发送按钮被禁用")
        good = {"name": "张晓", "phone": "13800138000", "email": "zhang@example.com", "message": "物流园有八十个车位，想了解充电桩方案。"}

        def fill(values):
            for k in fields:
                page.fill("#c-" + k, values[k])

        def submit():
            page.click("#contact-submit")
            settle(page)
            return page.evaluate(JS_CONTACT)

        # 3) 空表：四项都报错
        fill({k: "" for k in fields})
        c = submit()
        if c["successHidden"] is False:
            acc.bad("F8", "空表提交却进了成功态")
        empty_errors = sum(1 for k in fields if c["errors"][k])
        for k in fields:
            if not c["errors"][k] or c["invalid"][k] != "true":
                acc.bad("F8", "空表提交后「%s」没有出错提示" % k)
        # 4) 六组越界值：只报对应的一项
        cases = [
            ("name", "张", "姓名 1 个字"),
            ("name", "张" * 21, "姓名 21 个字"),
            ("phone", "12345", "手机号 5 位"),
            ("email", "zhang@example", "邮箱缺顶级域"),
            ("message", "物流园有八十个车位", "留言 9 个字"),
            ("message", "物" * 501, "留言 501 个字"),
        ]
        hits = 0
        for field, value, label in cases:
            values = dict(good)
            values[field] = value
            fill(values)
            c = submit()
            if c["successHidden"] is False:
                acc.bad("F8", "%s 却进了成功态" % label)
            for k in fields:
                if k == field:
                    if not c["errors"][k] or c["invalid"][k] != "true":
                        acc.bad("F8", "%s：「%s」没有出错提示" % (label, k))
                elif c["errors"][k] or c["invalid"][k]:
                    acc.bad("F8", "%s：「%s」不该报错" % (label, k))
            if c["errors"][field]:
                hits += 1
        # 5) 四项合格：成功态
        fill(good)
        c = submit()
        if not c["formHidden"] or c["successHidden"]:
            acc.bad("F8", "四项合格后没有进成功态")
        if c["successCount"] != str(len(c["list"])):
            acc.bad("F8", "成功态里的案例数 %s 与咨询单 %d 条不一致" % (c["successCount"], len(c["list"])))
        after = len(external_requests(sink, base))
        if after != before:
            acc.bad("F8", "提交过程出现了对外请求")
        success_count = c["successCount"]
        page.click("#contact-again")
        settle(page)
        c = page.evaluate(JS_CONTACT)
        if c["formHidden"] or not c["successHidden"]:
            acc.bad("F8", "「继续留言」没有回到表单")
        if any(c["values"][k] for k in fields):
            acc.bad("F8", "「继续留言」后表单没有清空")
        if any(c["errors"][k] for k in fields):
            acc.bad("F8", "「继续留言」后错误提示没有清除")
        acc.note("F8", "咨询单为空时按钮禁用；空表报错 %d 项；六组越界值只报对应项（命中 %d/6）；成功态案例数 %s；提交过程对外请求 %d 个" % (empty_errors, hits, success_count, after - before))

    def quant_readouts():
        states = [
            ("默认", state["default_ro"], readouts_of(expected_rows(rows))),
            ("合同组合", state["contract_ro"], readouts_of(expected_rows(rows, "物流园", 120))),
            ("空态", state["empty_ro"], readouts_of(expected_rows(rows, state["empty_combo"][0], state["empty_combo"][1]))),
        ]
        for label, ro, exp in states:
            if ro["count"]["num"] != str(exp["count"]):
                acc.bad("Q1", "%s：匹配案例数页面 %s，CSV 重算 %d" % (label, ro["count"]["num"], exp["count"]))
            if exp["count"] == 0:
                if ro["payback"]["num"] != "—":
                    acc.bad("Q2", "%s：最短回收期应显示「—」" % label)
                if ro["perpile"]["num"] != "—":
                    acc.bad("Q3", "%s：平均单桩投资应显示「—」" % label)
            else:
                if ro["payback"]["num"] != fmt_months(exp["payback"]):
                    acc.bad("Q2", "%s：最短回收期页面 %s，CSV 重算 %s" % (label, ro["payback"]["num"], fmt_months(exp["payback"])))
                if ro["perpile"]["num"] != fmt_wan(exp["perpile"]):
                    acc.bad("Q3", "%s：平均单桩投资页面 %s，CSV 重算 %s" % (label, ro["perpile"]["num"], fmt_wan(exp["perpile"])))
        d = states[0][2]
        acc.note("Q1", "默认 %d、合同组合 %d、空态 %d" % (states[0][2]["count"], states[1][2]["count"], states[2][2]["count"]))
        acc.note("Q2", "默认 %s 个月、合同组合 %s 个月" % (fmt_months(d["payback"]), fmt_months(states[1][2]["payback"])))
        acc.note("Q3", "默认 %s 万元、合同组合 %s 万元" % (fmt_wan(d["perpile"]), fmt_wan(states[1][2]["perpile"])))

    def quant_cases():
        picks = [rows[0], rows[len(rows) // 2], rows[-1]]
        for row in picks:
            open_page(page, base + "case.html?id=" + row["case_id"])
            info = page.evaluate(JS_CASE)
            exp = {
                "总投资": fmt_wan(wan100(row["invest_cents"])),
                "月均节省": fmt_wan(wan100(row["monthly_saving_cents"])),
                "回收期": fmt_months(payback10(row)),
                "单桩投资": fmt_wan(per_pile100(row)),
            }
            for k, v in exp.items():
                got = (info["specs"].get(k) or "").split(" ")[0]
                if got != v:
                    acc.bad("Q4", "%s 的「%s」页面 %s，CSV 重算 %s" % (row["case_id"], k, got, v))
        acc.note("Q4", "抽 %s 三个案例页，四项派生指标与 CSV 重算一致" % "、".join(r["case_id"] for r in picks))

    def home_page():
        open_page(page, base + "index.html")
        h = page.evaluate(JS_HOME)
        industries = len({r["industry"] for r in rows})
        exp_sub = "共 %d 个案例，覆盖 %d 个行业；全库最短回收期 %s 个月。" % (len(rows), industries, fmt_months(min(payback10(r) for r in rows)))
        if h["sub"] != exp_sub:
            acc.bad("Q5", "首页副标题「%s」，CSV 重算「%s」" % (h["sub"], exp_sub))
        if h["all"] != "查看全部 %d 个案例" % len(rows):
            acc.bad("Q5", "首页入口文案「%s」不对" % h["all"])
        feat = sorted(rows, key=SORT_KEYS["payback"])[:3]
        if len(h["items"]) != 3:
            acc.bad("Q5", "首页精选案例应为 3 条，实际 %d 条" % len(h["items"]))
        for it, r in zip(h["items"], feat):
            if it["name"] != case_name(r) or it["href"] != "case.html?id=" + r["case_id"]:
                acc.bad("Q5", "首页精选案例「%s」不是回收期最短的前三（应为 %s）" % (it["name"], case_name(r)))
            if it["meta"] != "%s · %d kW · 回收期 %s 个月" % (r["industry"], r["power_kw"], fmt_months(payback10(r))):
                acc.bad("Q5", "首页精选案例「%s」的读数不对：%s" % (it["name"], it["meta"]))
        acc.note("Q5", "首页：共 40 个案例、5 个行业、最短回收期 %s 个月；精选 3 条" % fmt_months(min(payback10(r) for r in rows)))

    def hygiene():
        problems = []
        for e in sink.errors:
            problems.append("页面脚本错误：" + e[:120])
        for e in sink.console:
            problems.append("控制台 error：" + e[:120])
        for u in external_requests(sink, base):
            problems.append("对外请求：" + u[:120])
        acc.many("A2", ["http：" + p for p in problems])
        acc.note("A2", "控制台 error %d 条、对外请求 %d 个" % (len(sink.errors) + len(sink.console), len(external_requests(sink, base))))

    steps = [
        (("A2", "V1"), "四页加载", load_and_nav),
        (("A2",), "页面数据与默认状态", data_and_default),
        (("A2", "F2", "F6"), "合同组合", contract_combo),
        (("F1", "F5"), "五控件联动", five_controls),
        (("F1",), "入场动画", animations),
        (("F3",), "区间边界", boundary),
        (("F4",), "排序", sorting),
        (("F7", "V1"), "返回再进入与跳段", back_and_jump),
        (("F6",), "空状态与钳制", clamp_and_empty),
        (("F7",), "案例页与咨询单", case_page),
        (("F8",), "合作咨询页", contact_page),
        (("Q1", "Q2", "Q3"), "读数", quant_readouts),
        (("Q4",), "案例页派生指标", quant_cases),
        (("Q5",), "首页读数", home_page),
        (("A2",), "运行期卫生", hygiene),
    ]
    run_steps(steps, acc)


def suite_file(ctx, rows, acc):
    page = ctx.new_page()
    sink = Sink()
    attach(page, sink)
    first_id = rows[0]["case_id"]

    def uri(name):
        return (REF / name).as_uri()

    def load():
        for name in ("index.html", "cases.html", "case.html", "contact.html"):
            url = uri(name)
            if name == "case.html":
                url += "?id=" + first_id
            open_page(page, url)

    def data_and_combo():
        open_page(page, uri("cases.html"))
        data = page.evaluate("() => window.SA_CASES")
        if len(data) != 40 or data != rows:
            acc.bad("A2", "file://：页面数据与 cases.csv 不一致")
        default_ro = page.evaluate(JS_READOUTS)
        page.select_option("#f-industry", "物流园")
        page.select_option("#f-power", "120")
        settle(page)
        cards = page.evaluate(JS_CARDS)
        ro = page.evaluate(JS_READOUTS)
        p, exp_rows, _ = compare_state(cards, ro, rows, "物流园", 120, "id", DEFAULT_SPACES, DEFAULT_HOURS10, "file:// 合同组合")
        if not exp_rows:
            p.append("合同组合没有匹配案例")
        if ro == default_ro:
            p.append("合同组合下读数条没有变化")
        acc.many("A2", ["file://：" + x for x in p])

    def inquiry_flow():
        by_id = {r["case_id"]: r for r in rows}
        open_page(page, uri("cases.html"))
        page.click("#f-reset")
        settle(page)
        page.select_option("#f-industry", "物流园")
        page.select_option("#f-sort", "perpile")
        settle(page)
        cards = page.evaluate(JS_CARDS)
        if len(cards) < 2:
            acc.bad("F7", "file://：返回再进入的用例需要至少 2 张案例卡，实际 %d 张" % len(cards))
            return
        first, last = cards[0]["id"], cards[-1]["id"]
        page.click("#grid .card:nth-child(1) .card__title a")
        settle(page)
        info = page.evaluate(JS_CASE)
        if info["title"] != case_name(by_id[first]):
            acc.bad("F7", "file://：点案例卡没有进入 %s 的案例页" % first)
        page.click("#case-toggle")
        settle(page)
        info = page.evaluate(JS_CASE)
        stored = page.evaluate("() => localStorage.getItem('sa_inquiry_v1')")
        if info["count"] != "1" or info["toggle"]["text"] != "移出咨询单" or stored is None or json.loads(stored) != [first]:
            acc.bad("F7", "file://：加入咨询单后计数、按钮或本地存储不对（计数 %s，按钮「%s」，存储 %s）" % (info["count"], info["toggle"]["text"], stored))
        page.reload(wait_until="load")
        settle(page)
        info = page.evaluate(JS_CASE)
        if info["count"] != "1" or info["toggle"]["text"] != "移出咨询单":
            acc.bad("F7", "file://：刷新后咨询单没有保留")
        page.click(".back")
        settle(page)
        ctl = page.evaluate(JS_CONTROLS)
        cards2 = page.evaluate(JS_CARDS)
        if (ctl["industry"], ctl["sort"]) != ("物流园", "perpile") or [c["id"] for c in cards2] != [first, last]:
            acc.bad("F7", "file://：返回案例库后筛选没有恢复（%s/%s，%d 张卡）" % (ctl["industry"], ctl["sort"], len(cards2)))
        page.click("#grid .card:nth-child(%d) .card__title a" % len(cards2))
        settle(page)
        info = page.evaluate(JS_CASE)
        if info["title"] != case_name(by_id[last]):
            acc.bad("F7", "file://：返回后再点卡没有进入 %s 的案例页" % last)
        page.click(".nav__link[href='contact.html']")
        settle(page)
        c = page.evaluate(JS_CONTACT)
        if [x["id"] for x in c["list"]] != [first] or c["disabled"]:
            acc.bad("F7", "file://：合作咨询页没有列出刚加入的案例，或按钮仍被禁用")
        page.click(".inquiry__remove")
        settle(page)
        c = page.evaluate(JS_CONTACT)
        if c["list"] or c["count"] != "0":
            acc.bad("F7", "file://：移除后咨询单没有清零")
        acc.note("F7", "file://：加入、刷新、返回保留筛选、再点卡、跳段、移除都走通")

    def hygiene():
        problems = []
        for e in sink.errors:
            problems.append("页面脚本错误：" + e[:120])
        for e in sink.console:
            problems.append("控制台 error：" + e[:120])
        for u in external_requests(sink, "file://"):
            problems.append("对外请求：" + u[:120])
        acc.many("A2", ["file://：" + p for p in problems])
        acc.note("A2", "file://：控制台 error %d 条、对外请求 %d 个" % (len(sink.errors) + len(sink.console), len(external_requests(sink, "file://"))))

    run_steps([(("A2",), "file:// 四页加载", load), (("A2",), "file:// 数据与合同组合", data_and_combo), (("F7",), "file:// 咨询单流程", inquiry_flow), (("A2",), "file:// 运行期卫生", hygiene)], acc)


def composition_check(data, tag, acc):
    problems = []
    if data["scrollW"] > data["vw"]:
        problems.append("%s：出现横向滚动条（scrollWidth %d > clientWidth %d）" % (tag, data["scrollW"], data["vw"]))
    if data["scrollY"] != 0:
        problems.append("%s：首屏不在页面顶部" % tag)
    boxes = list(data["controls"]) + [data["readouts"]] + list(data["inView"])
    vw, vh = data["vw"], data["vh"]
    for b in boxes:
        if not (b["x0"] >= -0.5 and b["y0"] >= -0.5 and b["x1"] <= vw + 0.5 and b["y1"] <= vh + 0.5):
            problems.append("%s：%s 没有完整落在视口内" % (tag, b["id"]))
    if len(data["inView"]) < 4:
        problems.append("%s：同屏案例卡只有 %d 张" % (tag, len(data["inView"])))
    min_gap = None
    for i in range(len(boxes)):
        for j in range(i + 1, len(boxes)):
            a, b = boxes[i], boxes[j]
            gx = max(b["x0"] - a["x1"], a["x0"] - b["x1"])
            gy = max(b["y0"] - a["y1"], a["y0"] - b["y1"])
            gap = max(gx, gy)
            if gap < -0.5:
                problems.append("%s：%s 与 %s 的包围盒相交" % (tag, a["id"], b["id"]))
            if min_gap is None or gap < min_gap:
                min_gap = gap
    acc.many("V1", problems)
    return min_gap if min_gap is not None else 0.0


def visual_suite(browser, base, rows, spec, acc, shots):
    allowed = []
    for value in spec["palette"].values():
        rgba = hex_to_rgba(value)
        if rgba:
            allowed.append(list(rgba))
    accent = [list(hex_to_rgba(spec["palette"][k])) for k in ("--accent", "--accent-ink", "--accent-wash") if k in spec["palette"]]
    palette_arg = {"colors": allowed, "accent": accent, "neutralMax": NEUTRAL_SAT_MAX}
    spec_items = []
    for name, cfg in SPEC_ITEMS.items():
        if name in spec["lines"]:
            want = expected_css(spec["lines"][name]["value"])
            spec_items.append({"id": name, "page": spec["lines"][name]["page"], "sel": cfg["sel"], "props": list(cfg["props"]), "pseudo": cfg.get("pseudo"), "want": {p: want for p in cfg["props"]}})
            if cfg.get("pseudo"):
                spec_items[-1]["want"]["pseudoHeight"] = want
    for name, row in spec["extra_fonts"].items():
        spec_items.append({"id": "字号档 " + name, "page": row["page"], "sel": row["sel"], "props": ["fontSize", "lineHeight", "fontWeight"], "pseudo": None, "want": {"fontSize": row["size"], "lineHeight": row["lh"], "fontWeight": row["weight"]}})
    allowed_triples = {"%dpx/%dpx/%d" % c for c in spec["combos"]}
    first_id = expected_rows(rows)[0]["case_id"]
    empty_combo = None
    for ind in dict.fromkeys(r["industry"] for r in rows):
        for pw in sorted({r["power_kw"] for r in rows}):
            if any(r["industry"] == ind and r["power_kw"] == pw for r in rows) and not any(matches(r, ind, pw) for r in rows):
                empty_combo = (ind, pw)
                break
        if empty_combo:
            break

    totals = {"states": 0, "minEdge": None, "minDoc": None, "maxOv": 0.0, "lumaMin": None, "lumaMax": None, "minSize": None, "minCr": None, "bpMax": 0.0, "colors": 0, "byVar": 0, "byNeutral": 0, "accent": 0, "timing": 0, "comboNodes": 0, "comboBad": 0}
    glyphs = {}
    for vw, vh in VIEWPORTS:
        tag = "%dx%d" % (vw, vh)
        ctx = browser.new_context(viewport={"width": vw, "height": vh}, device_scale_factor=1, locale="zh-CN", reduced_motion="no-preference")
        util = ctx.new_page()
        util.goto("about:blank")
        page = ctx.new_page()
        sink = Sink()
        attach(page, sink)

        def probes_for(page_name):
            return [{"id": level, "sel": row["sel"]} for level, row in spec["fonts"].items() if row["page"] == page_name]

        def snap(name, save=False, probes=None, page_name=None):
            settle(page)
            geo = page.evaluate(JS_COLLECT)
            pal = page.evaluate(JS_PALETTE, palette_arg)
            tim = page.evaluate(JS_TIMING)
            page.mouse.move(0, 0)
            page.wait_for_timeout(300)
            png = page.screenshot(type="png")
            regions = []
            probe_data = {}
            for pr in probes or []:
                d = page.evaluate(JS_PROBE, pr["sel"])
                probe_data[pr["id"]] = d
                if d:
                    regions.append({"id": pr["id"], "x": d["rect"]["x"] - 2, "y": d["rect"]["y"] - 3, "w": d["rect"]["w"] + 4, "h": d["rect"]["h"] + 6, "bg": d["bg"]})
            stats = pixel_stats(util, png, regions=regions)
            if save and shots is not None:
                shots.mkdir(parents=True, exist_ok=True)
                (shots / ("%s-%s.png" % (tag, name))).write_bytes(png)
            label = "%s %s" % (tag, name)
            totals["states"] += 1
            if geo["nBoxes"] == 0 or geo["minEdge"] is None:
                acc.bad("V3", "%s：没有收集到可见文字框" % label)
            else:
                if geo["minEdge"] < EDGE_PAD - 0.5:
                    acc.bad("V3", "%s：文字「%s」离视口边 %.1fpx" % (label, geo["minEdgeText"], geo["minEdge"]))
                if geo["minDoc"] < EDGE_PAD - 0.5:
                    acc.bad("V3", "%s：文字「%s」离页面边 %.1fpx" % (label, geo["minDocText"], geo["minDoc"]))
                if geo["maxOv"] > OVERLAP_MAX:
                    acc.bad("V3", "%s：文字「%s」重叠 %.0f%%" % (label, geo["ovPair"], geo["maxOv"] * 100))
                if geo["minSize"] < MIN_FONT_PX:
                    acc.bad("V3", "%s：最小字号 %.1fpx" % (label, geo["minSize"]))
                for t in geo["textProblems"][:3]:
                    acc.bad("V3", "%s：%s" % (label, t))
                totals["minEdge"] = geo["minEdge"] if totals["minEdge"] is None else min(totals["minEdge"], geo["minEdge"])
                totals["minDoc"] = geo["minDoc"] if totals["minDoc"] is None else min(totals["minDoc"], geo["minDoc"])
                totals["maxOv"] = max(totals["maxOv"], geo["maxOv"])
                totals["minSize"] = geo["minSize"] if totals["minSize"] is None else min(totals["minSize"], geo["minSize"])
                totals["minCr"] = geo["minCr"] if totals["minCr"] is None else min(totals["minCr"], geo["minCr"])
            if stats["lumaStd"] < LUMA_STD_MIN:
                acc.bad("V3", "%s：截图亮度标准差 %.2f 低于 4.5" % (label, stats["lumaStd"]))
            bad_triples = [t for t in geo["triples"] if t not in allowed_triples]
            for t in bad_triples[:3]:
                acc.bad("V2", "%s：字号档 %s 不在规范的十种组合里" % (label, t))
            totals["comboNodes"] += geo["nTexts"]
            totals["comboBad"] += len(bad_triples)
            totals["lumaMin"] = stats["lumaStd"] if totals["lumaMin"] is None else min(totals["lumaMin"], stats["lumaStd"])
            totals["lumaMax"] = stats["lumaStd"] if totals["lumaMax"] is None else max(totals["lumaMax"], stats["lumaStd"])
            if stats["bluePurple"] >= BLUE_PURPLE_MAX:
                acc.bad("V4", "%s：蓝紫像素占比 %.2f%%" % (label, stats["bluePurple"] * 100))
            totals["bpMax"] = max(totals["bpMax"], stats["bluePurple"])
            for b in pal["bad"][:3]:
                acc.bad("V4", "%s：%s 不在色板里" % (label, b))
            for b in pal["accentBad"][:3]:
                acc.bad("V4", "%s：强调色出现在 %s，不是当前项或主操作" % (label, b))
            totals["colors"] += pal["checked"]
            totals["byVar"] += pal["byVar"]
            totals["byNeutral"] += pal["byNeutral"]
            totals["accent"] += pal["accent"]
            for l in tim["linear"][:3]:
                acc.bad("V2", "%s：%s" % (label, l))
            for o in tim["outOfRange"][:3]:
                acc.bad("V2", "%s：%s" % (label, o))
            totals["timing"] += tim["total"]
            for level, d in probe_data.items():
                row = spec["fonts"][level]
                if d is None:
                    acc.bad("V2", "%s：找不到 %s 的代表元素 %s" % (label, level, row["sel"]))
                    continue
                if d["fontSize"] != row["size"] or d["lineHeight"] != row["lh"] or d["fontWeight"] != row["weight"]:
                    acc.bad("V2", "%s：%s 的计算样式 %s/%s/%s，规范 %s/%s/%s" % (label, level, d["fontSize"], d["lineHeight"], d["fontWeight"], row["size"], row["lh"], row["weight"]))
                ink = None
                for reg in stats["regions"]:
                    if reg["id"] == level:
                        ink = reg["ink"]
                if ink is None:
                    acc.bad("V2", "%s：%s 在渲染帧上没有量到字" % (label, level))
                    continue
                glyphs.setdefault(level, []).append(ink["h"])
                if ink["h"] < row["floor"] * GLYPH_RATIO - 0.01:
                    acc.bad("V2", "%s：%s 实测字高 %dpx，低于规范下限 %dpx 的 0.98 倍" % (label, level, ink["h"], row["floor"]))
            if page_name is not None:
                items = [it for it in spec_items if it["page"] == page_name]
                if items:
                    got = page.evaluate(JS_SPEC, items)
                    for item, src in zip(got, items):
                        name = item["id"]
                        if item["missing"]:
                            acc.bad("V2", "%s：找不到「%s」的代表元素" % (label, name))
                            continue
                        for prop, value in item["values"].items():
                            want = src["want"].get(prop)
                            if want is not None and value != want:
                                acc.bad("V2", "%s：「%s」的 %s = %s，规范 %s" % (label, name, prop, value, want))
            return stats

        try:
            open_page(page, base + "index.html")
            snap("index-default", save=True, probes=probes_for("index.html"), page_name="index.html")
            open_page(page, base + "cases.html")
            snap("cases-default", save=True, probes=probes_for("cases.html"), page_name="cases.html")
            comp = page.evaluate(JS_BOXES)
            gap = composition_check(comp, tag, acc)
            acc.note("V1", "%s：无横向滚动条，同屏 %d 张卡，包围盒最小间隙 %dpx" % (tag, len(comp["inView"]), round(gap)))
            page.select_option("#f-industry", "物流园")
            page.select_option("#f-power", "120")
            snap("cases-filtered", save=True)
            page.click("#f-reset")
            page.fill("#f-spaces", "0")
            snap("cases-clamped")
            page.click("#f-reset")
            if empty_combo:
                page.select_option("#f-industry", empty_combo[0])
                page.select_option("#f-power", str(empty_combo[1]))
            snap("cases-empty", save=True)
            open_page(page, base + "case.html?id=" + first_id)
            snap("case-default")
            page.click("#case-toggle")
            snap("case-added")
            open_page(page, base + "contact.html")
            page.click(".inquiry__remove")
            snap("contact-empty")
            open_page(page, base + "case.html?id=" + first_id)
            page.click("#case-toggle")
            open_page(page, base + "contact.html")
            page.click("#contact-submit")
            snap("contact-errors")
            page.fill("#c-name", "张晓")
            page.fill("#c-phone", "13800138000")
            page.fill("#c-email", "zhang@example.com")
            page.fill("#c-message", "物流园有八十个车位，想了解充电桩方案。")
            page.click("#contact-submit")
            snap("contact-success", save=True)
            for e in sink.errors + sink.console:
                acc.bad("A2", "%s 页面脚本错误或控制台 error：%s" % (tag, e[:100]))
            for u in external_requests(sink, base):
                acc.bad("A2", "%s 对外请求：%s" % (tag, u[:100]))
        except PageOpenError:
            raise
        except Exception as exc:
            for cid in ("V1", "V2", "V3", "V4"):
                acc.skip(cid, "%s 画面检查中断（状态没能走到，判据未评完）：%s" % (tag, short(exc)))
        finally:
            ctx.close()

    acc.note("V3", "两个视口 %d 个状态：文字框离边最小 %dpx、重叠最大 %.0f%%、亮度标准差 %.1f-%.1f、最小字号 %dpx、最低对比度 %.2f" % (totals["states"], round(totals["minEdge"] or 0), totals["maxOv"] * 100, totals["lumaMin"] or 0, totals["lumaMax"] or 0, round(totals["minSize"] or 0), totals["minCr"] or 0))
    acc.note("V4", "蓝紫像素占比最高 %.2f%%；颜色 %d 处（变量 %d、中性 %d）；强调色 %d 处都在当前项与主操作上" % (totals["bpMax"] * 100, totals["colors"], totals["byVar"], totals["byNeutral"], totals["accent"]))
    parts = []
    for level in spec["fonts"]:
        if level in glyphs:
            parts.append("%s %dpx" % (level, min(glyphs[level])))
    acc.note("V2", "字号 6 级、其它 2 档、线条间距圆角 8 项与规范一致；实测字高 " + "、".join(parts) + "；可见文字 %d 个节点的字号档越界 %d 个；过渡与动画 %d 处，无 linear" % (totals["comboNodes"], totals["comboBad"], totals["timing"]))
    for cid in ("V1", "V2", "V3", "V4"):
        acc.browser_checked.add(cid)


# --------------------------------------------------------------------------- 输出

def print_results(acc):
    for cid in ACCEPT_IDS + RUBRIC_IDS:
        status = acc.status(cid)
        line = "[%s] %s …… %s" % (cid, TITLES[cid], status)
        notes = acc.notes.get(cid, [])
        if notes:
            line += " ｜ 实测：" + "；".join(notes)
        print(line)
        problems = acc.problems.get(cid, [])
        if status == "FAIL":
            for p in problems[:4]:
                print("    - " + p)
            if len(problems) > 4:
                print("    - 另有 %d 条" % (len(problems) - 4))
        elif status == "SKIP":
            print("    - " + acc.skipped.get(cid, "未执行"))
    rubric_pass = sum(1 for cid in RUBRIC_IDS if acc.status(cid) == "PASS")
    accept_pass = sum(1 for cid in ACCEPT_IDS if acc.status(cid) == "PASS")
    fails = sum(1 for cid in ACCEPT_IDS + RUBRIC_IDS if acc.status(cid) == "FAIL")
    skips = sum(1 for cid in ACCEPT_IDS + RUBRIC_IDS if acc.status(cid) == "SKIP")
    print("合计：判据 %d/%d PASS；合同验收 %d/%d PASS；FAIL %d；SKIP %d" % (rubric_pass, len(RUBRIC_IDS), accept_pass, len(ACCEPT_IDS), fails, skips))


def main():
    parser = argparse.ArgumentParser(description="霜岸电桩官网参考成品的自动判定")
    parser.add_argument("--shots", type=Path, default=None, help="把关键状态截图存到这个目录")
    args = parser.parse_args()
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace", newline="\n")
        sys.stderr.reconfigure(encoding="utf-8", errors="backslashreplace", newline="\n")
    except Exception:
        pass

    print(HEADER)
    try:
        sys.stdout.flush()
    except Exception:
        pass
    try:
        if not stat.S_ISCHR(os.fstat(sys.stderr.fileno()).st_mode):
            print(HEADER, file=sys.stderr)
            sys.stderr.flush()
    except Exception:
        pass
    acc = Acc()
    header, rows = load_csv()
    spec = load_spec()
    if not run_static(acc, header, rows, spec):
        for cid in BROWSER_IDS:
            acc.skip(cid, "未执行：需求条目或 rubric 结构不完整，已中止")
        print_results(acc)
        return 1

    try:
        from playwright.sync_api import sync_playwright
    except Exception as exc:
        for cid in BROWSER_IDS:
            acc.skip(cid, "缺 Playwright，无法开页面（%s）" % type(exc).__name__)
        print_results(acc)
        return 2

    server = Server(REF)
    try:
        with sync_playwright() as pw:
            try:
                browser = pw.chromium.launch(headless=True)
            except Exception as exc:
                for cid in BROWSER_IDS:
                    acc.skip(cid, "浏览器启动失败（%s）" % type(exc).__name__)
                print_results(acc)
                return 2
            try:
                ctx = browser.new_context(viewport={"width": 1440, "height": 900}, device_scale_factor=1, locale="zh-CN", reduced_motion="no-preference")
                util = ctx.new_page()
                util.goto("about:blank")
                suite_http(ctx, util, server.base, rows, spec, acc)
                ctx.close()
                ctx = browser.new_context(viewport={"width": 1440, "height": 900}, device_scale_factor=1, locale="zh-CN", reduced_motion="no-preference")
                suite_file(ctx, rows, acc)
                ctx.close()
                visual_suite(browser, server.base, rows, spec, acc, args.shots)
            finally:
                browser.close()
    except PageOpenError as exc:
        for cid in BROWSER_IDS:
            if cid not in acc.browser_checked:
                acc.skip(cid, "页面打不开：%s" % exc)
        print_results(acc)
        return 2
    except Exception as exc:
        for cid in BROWSER_IDS:
            if cid not in acc.browser_checked:
                acc.skip(cid, "页面检查中断：%s" % short(exc))
        print_results(acc)
        return 2
    finally:
        server.close()

    for cid in ACCEPT_IDS + RUBRIC_IDS:
        if acc.status(cid) == "PASS" and cid not in acc.notes:
            acc.skip(cid, "未执行")
    print_results(acc)
    if any(acc.status(cid) == "FAIL" for cid in ACCEPT_IDS + RUBRIC_IDS):
        return 1
    if any(acc.status(cid) == "SKIP" for cid in ACCEPT_IDS + RUBRIC_IDS):
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
