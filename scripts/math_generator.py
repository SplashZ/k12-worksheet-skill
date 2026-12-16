#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
小学数学口算通用算法生成器（0 重复 + 2D 网格防相似优化 + 跨天历史去重）。

内置 6 种高频计算模式（--mode）：
  - addsub20_chain      : 20 以内连加连减及加减混合（默认，一年级）
  - addsub20            : 20 以内一步加减法（一年级）
  - addsub100           : 100 以内一步加减法（一/二年级）
  - addsub100_chain     : 100 以内连加连减及加减混合（二年级）
  - muldiv_table        : 表内乘除法（2~9 乘法口诀，二年级）
  - mixed_muldiv_addsub : 乘加/乘减/除加/除减两步混合运算（二/三年级）

生成后直接复用 `render_worksheet.py` 导出规范目录的试卷 PDF（默认 A4）与参考答案 PDF。
"""

from __future__ import annotations

import argparse
import dataclasses
import datetime
import math
import random
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

from history_store import WorksheetHistory, normalize_fingerprint
from render_worksheet import PAGE_SIZES_MM, render_from_spec


@dataclasses.dataclass(frozen=True)
class MathProblem:
    expr: str               # e.g. "15 - 8 + 6 ="
    ans: int                # 最终得数
    mid: int                # 中间步结果（一步题则等于 ans）
    pat: str                # 运算模式标签，如 "++", "+-", "*", "*+"
    operands: Tuple[int, ...]
    prefix_key: Tuple[Any, ...]
    canonical_family: Tuple[Any, ...]
    has_hard: bool          # 进位/退位/较高难度标记

    @property
    def fingerprint(self) -> str:
        return normalize_fingerprint(f"calc_grid:{self.expr}")


def is_carry_20(x: int, y: int) -> bool:
    return (x % 10) + (y % 10) >= 10 and (x + y) > 10


def is_borrow_20(x: int, y: int) -> bool:
    return x >= 11 and (x % 10) < (y % 10)


def is_carry_100(x: int, y: int) -> bool:
    return (x % 10) + (y % 10) >= 10


def is_borrow_100(x: int, y: int) -> bool:
    return x >= 10 and (x % 10) < (y % 10)


def build_pool_addsub20_chain(patterns: Tuple[str, ...] = ("++", "--", "+-", "-+")) -> Dict[Tuple[str, bool], List[MathProblem]]:
    buckets: Dict[Tuple[str, bool], List[MathProblem]] = {
        (p, h): [] for p in patterns for h in (True, False)
    }
    for pat in patterns:
        op1, op2 = pat[0], pat[1]
        for a in range(1, 21):
            for b in range(1, 20):
                mid = a + b if op1 == "+" else a - b
                if mid < 1 or mid > 20:
                    continue
                for c in range(1, 20):
                    ans = mid + c if op2 == "+" else mid - c
                    if ans < 1 or ans > 20:
                        continue
                    if op1 != op2 and b == c:
                        continue
                    if pat == "+-" and a == c:
                        continue
                    if b == 1 and c == 1:
                        continue
                    if pat == "++" and (ans <= 6 or (a == 1 and b == 1)):
                        continue
                    s1 = is_carry_20(a, b) if op1 == "+" else is_borrow_20(a, b)
                    s2 = is_carry_20(mid, c) if op2 == "+" else is_borrow_20(mid, c)
                    hard = s1 or s2
                    if pat == "++":
                        fam: Tuple[Any, ...] = ("++", tuple(sorted((a, b, c))))
                    elif pat == "--":
                        fam = ("--", a, tuple(sorted((b, c))))
                    elif pat == "+-":
                        fam = ("mix", tuple(sorted((a, b))), c)
                    else:
                        fam = ("mix", tuple(sorted((a, c))), b)
                    buckets[(pat, hard)].append(
                        MathProblem(
                            expr=f"{a} {op1} {b} {op2} {c} =",
                            ans=ans,
                            mid=mid,
                            pat=pat,
                            operands=tuple(sorted((a, b, c))),
                            prefix_key=(a, op1, b),
                            canonical_family=fam,
                            has_hard=hard,
                        )
                    )
    return buckets


def build_pool_addsub20() -> Dict[Tuple[str, bool], List[MathProblem]]:
    buckets: Dict[Tuple[str, bool], List[MathProblem]] = {
        (p, h): [] for p in ("+", "-") for h in (True, False)
    }
    for a in range(1, 20):
        for b in range(1, 20):
            if a + b <= 20:
                hard = is_carry_20(a, b)
                buckets[("+", hard)].append(
                    MathProblem(
                        expr=f"{a} + {b} =",
                        ans=a + b,
                        mid=a + b,
                        pat="+",
                        operands=tuple(sorted((a, b))),
                        prefix_key=(a, "+"),
                        canonical_family=("+", tuple(sorted((a, b)))),
                        has_hard=hard,
                    )
                )
    for a in range(2, 21):
        for b in range(1, a):
            ans = a - b
            hard = is_borrow_20(a, b)
            buckets[("-", hard)].append(
                MathProblem(
                    expr=f"{a} - {b} =",
                    ans=ans,
                    mid=ans,
                    pat="-",
                    operands=tuple(sorted((a, b))),
                    prefix_key=(a, "-"),
                    canonical_family=("-", a, b),
                    has_hard=hard,
                )
            )
    return buckets


def build_pool_addsub100() -> Dict[Tuple[str, bool], List[MathProblem]]:
    buckets: Dict[Tuple[str, bool], List[MathProblem]] = {
        (p, h): [] for p in ("+", "-") for h in (True, False)
    }
    for a in range(11, 95):
        for b in range(2, 90):
            if a + b <= 100:
                hard = is_carry_100(a, b)
                buckets[("+", hard)].append(
                    MathProblem(
                        expr=f"{a} + {b} =",
                        ans=a + b,
                        mid=a + b,
                        pat="+",
                        operands=tuple(sorted((a, b))),
                        prefix_key=(a, "+"),
                        canonical_family=("+", tuple(sorted((a, b)))),
                        has_hard=hard,
                    )
                )
    for a in range(20, 101):
        for b in range(2, a - 1):
            ans = a - b
            hard = is_borrow_100(a, b)
            buckets[("-", hard)].append(
                MathProblem(
                    expr=f"{a} - {b} =",
                    ans=ans,
                    mid=ans,
                    pat="-",
                    operands=tuple(sorted((a, b))),
                    prefix_key=(a, "-"),
                    canonical_family=("-", a, b),
                    has_hard=hard,
                )
            )
    return buckets


def build_pool_addsub100_chain(rng_seed: int = 42) -> Dict[Tuple[str, bool], List[MathProblem]]:
    """采样构造高质量 100 以内连加连减候选池（全枚举达数十万题，采样 8000 道即可满足几十份需求）。"""
    local_rng = random.Random(rng_seed)
    patterns = ("++", "--", "+-", "-+")
    buckets: Dict[Tuple[str, bool], List[MathProblem]] = {
        (p, h): [] for p in patterns for h in (True, False)
    }
    seen: Set[str] = set()
    target_per_bucket = 900
    for _ in range(120000):
        if all(len(v) >= target_per_bucket for v in buckets.values()):
            break
        pat = local_rng.choice(patterns)
        op1, op2 = pat[0], pat[1]
        a = local_rng.randint(12, 98)
        b = local_rng.randint(3, 55)
        c = local_rng.randint(3, 55)
        mid = a + b if op1 == "+" else a - b
        if mid < 5 or mid > 98:
            continue
        ans = mid + c if op2 == "+" else mid - c
        if ans < 2 or ans > 100:
            continue
        if op1 != op2 and (b == c or (pat == "+-" and a == c)):
            continue
        expr = f"{a} {op1} {b} {op2} {c} ="
        if expr in seen:
            continue
        s1 = is_carry_100(a, b) if op1 == "+" else is_borrow_100(a, b)
        s2 = is_carry_100(mid, c) if op2 == "+" else is_borrow_100(mid, c)
        hard = s1 or s2
        if len(buckets[(pat, hard)]) >= target_per_bucket:
            continue
        seen.add(expr)
        if pat == "++":
            fam: Tuple[Any, ...] = ("++", tuple(sorted((a, b, c))))
        elif pat == "--":
            fam = ("--", a, tuple(sorted((b, c))))
        elif pat == "+-":
            fam = ("mix", tuple(sorted((a, b))), c)
        else:
            fam = ("mix", tuple(sorted((a, c))), b)
        buckets[(pat, hard)].append(
            MathProblem(
                expr=expr,
                ans=ans,
                mid=mid,
                pat=pat,
                operands=tuple(sorted((a, b, c))),
                prefix_key=(a, op1, b),
                canonical_family=fam,
                has_hard=hard,
            )
        )
    return buckets


def build_pool_muldiv_table() -> Dict[Tuple[str, bool], List[MathProblem]]:
    buckets: Dict[Tuple[str, bool], List[MathProblem]] = {
        (p, h): [] for p in ("*", "/") for h in (True, False)
    }
    for a in range(2, 10):
        for b in range(2, 10):
            prod = a * b
            hard = (a >= 6 and b >= 6) or (a in (7, 8, 9) and b >= 4)
            buckets[("*", hard)].append(
                MathProblem(
                    expr=f"{a} * {b} =",
                    ans=prod,
                    mid=prod,
                    pat="*",
                    operands=tuple(sorted((a, b))),
                    prefix_key=(a, "*"),
                    canonical_family=("*", tuple(sorted((a, b)))),
                    has_hard=hard,
                )
            )
            buckets[("/", hard)].append(
                MathProblem(
                    expr=f"{prod} / {a} =",
                    ans=b,
                    mid=b,
                    pat="/",
                    operands=tuple(sorted((prod, a))),
                    prefix_key=(prod, "/"),
                    canonical_family=("/", prod, a),
                    has_hard=hard,
                )
            )
    return buckets


def build_pool_mixed_muldiv_addsub() -> Dict[Tuple[str, bool], List[MathProblem]]:
    patterns = ("*+", "*-", "/+", "/-")
    buckets: Dict[Tuple[str, bool], List[MathProblem]] = {
        (p, h): [] for p in patterns for h in (True, False)
    }
    for a in range(2, 10):
        for b in range(2, 10):
            prod = a * b
            for c in range(2, 35):
                # a * b + c
                if prod + c <= 100:
                    hard = a >= 6 or b >= 6 or is_carry_100(prod, c)
                    buckets[("*+", hard)].append(
                        MathProblem(
                            expr=f"{a} * {b} + {c} =",
                            ans=prod + c,
                            mid=prod,
                            pat="*+",
                            operands=tuple(sorted((a, b, c))),
                            prefix_key=(a, "*", b),
                            canonical_family=("*+", tuple(sorted((a, b))), c),
                            has_hard=hard,
                        )
                    )
                # c + a * b
                if c + prod <= 100:
                    hard = a >= 6 or b >= 6 or is_carry_100(c, prod)
                    buckets[("*+", hard)].append(
                        MathProblem(
                            expr=f"{c} + {a} * {b} =",
                            ans=c + prod,
                            mid=prod,
                            pat="*+",
                            operands=tuple(sorted((a, b, c))),
                            prefix_key=(c, "+", a),
                            canonical_family=("*+", tuple(sorted((a, b))), c),
                            has_hard=hard,
                        )
                    )
                # a * b - c
                if prod - c >= 1:
                    hard = a >= 6 or b >= 6 or is_borrow_100(prod, c)
                    buckets[("*-", hard)].append(
                        MathProblem(
                            expr=f"{a} * {b} - {c} =",
                            ans=prod - c,
                            mid=prod,
                            pat="*-",
                            operands=tuple(sorted((a, b, c))),
                            prefix_key=(a, "*", b),
                            canonical_family=("*-", tuple(sorted((a, b))), c),
                            has_hard=hard,
                        )
                    )
                # prod / a + c
                if b + c <= 50:
                    hard = a >= 6 or is_carry_100(b, c)
                    buckets[("/+", hard)].append(
                        MathProblem(
                            expr=f"{prod} / {a} + {c} =",
                            ans=b + c,
                            mid=b,
                            pat="/+",
                            operands=tuple(sorted((prod, a, c))),
                            prefix_key=(prod, "/", a),
                            canonical_family=("/+", prod, a, c),
                            has_hard=hard,
                        )
                    )
                # c + prod / a
                if c + b <= 50:
                    hard = a >= 6 or is_carry_100(c, b)
                    buckets[("/+", hard)].append(
                        MathProblem(
                            expr=f"{c} + {prod} / {a} =",
                            ans=c + b,
                            mid=b,
                            pat="/+",
                            operands=tuple(sorted((prod, a, c))),
                            prefix_key=(c, "+", prod),
                            canonical_family=("/+", prod, a, c),
                            has_hard=hard,
                        )
                    )
                # prod / a - c
                if b - c >= 1:
                    hard = a >= 6
                    buckets[("/-", hard)].append(
                        MathProblem(
                            expr=f"{prod} / {a} - {c} =",
                            ans=b - c,
                            mid=b,
                            pat="/-",
                            operands=tuple(sorted((prod, a, c))),
                            prefix_key=(prod, "/", a),
                            canonical_family=("/-", prod, a, c),
                            has_hard=hard,
                        )
                    )
                # c - prod / a（高频先除后减混合运算，显著扩充 /- 题库）
                if c - b >= 1 and c >= 10:
                    hard = a >= 6 or is_borrow_100(c, b)
                    buckets[("/-", hard)].append(
                        MathProblem(
                            expr=f"{c} - {prod} / {a} =",
                            ans=c - b,
                            mid=b,
                            pat="/-",
                            operands=tuple(sorted((prod, a, c))),
                            prefix_key=(c, "-", prod),
                            canonical_family=("/-rev", c, prod, a),
                            has_hard=hard,
                        )
                    )
            # c - a * b（先乘后减逆序题）
            for c in range(prod + 2, min(prod + 36, 101)):
                hard = a >= 6 or b >= 6 or is_borrow_100(c, prod)
                buckets[("*-", hard)].append(
                    MathProblem(
                        expr=f"{c} - {a} * {b} =",
                        ans=c - prod,
                        mid=prod,
                        pat="*-",
                        operands=tuple(sorted((a, b, c))),
                        prefix_key=(c, "-", a),
                        canonical_family=("*-rev", c, tuple(sorted((a, b)))),
                        has_hard=hard,
                    )
                )
    return buckets


def _overlap(xs: Tuple[int, ...], ys: Tuple[int, ...]) -> int:
    i = j = cnt = 0
    lx, ly = len(xs), len(ys)
    while i < lx and j < ly:
        if xs[i] == ys[j]:
            cnt += 1
            i += 1
            j += 1
        elif xs[i] < ys[j]:
            i += 1
        else:
            j += 1
    return cnt


def pair_similarity(p: MathProblem, q: MathProblem) -> float:
    score = 0.0
    d = abs(p.ans - q.ans)
    if d == 0:
        score += 48.0
    elif d == 1:
        score += 18.0
    elif d == 2:
        score += 3.0

    if p.mid == q.mid:
        score += 12.0
    if p.pat == q.pat:
        score += 7.0
    if p.prefix_key == q.prefix_key:
        score += 75.0
    if p.canonical_family == q.canonical_family:
        score += 120.0

    ov = _overlap(p.operands, q.operands)
    if ov >= 3:
        score += 65.0
    elif ov == 2:
        score += 18.0
    return score


def build_neighbor_graph(rows: int, cols: int) -> List[List[Tuple[int, float]]]:
    n = rows * cols
    adj: List[List[Tuple[int, float]]] = [[] for _ in range(n)]
    offsets = [
        (-1, 0, 2.6), (1, 0, 2.6),
        (0, -1, 2.2), (0, 1, 2.2),
        (-2, 0, 0.9), (2, 0, 0.9),
        (-1, -1, 0.8), (-1, 1, 0.8), (1, -1, 0.8), (1, 1, 0.8),
        (0, -2, 0.45), (0, 2, 0.45),
    ]
    for r in range(rows):
        for c in range(cols):
            u = r * cols + c
            for dr, dc, w in offsets:
                nr, nc = r + dr, c + dc
                if 0 <= nr < rows and 0 <= nc < cols:
                    adj[u].append((nr * cols + nc, w))
    return adj


def optimize_grid(
    problems: List[MathProblem],
    rows: int,
    cols: int,
    rng: random.Random,
    iterations: int = 10000,
) -> Tuple[List[MathProblem], float]:
    n = len(problems)
    if n <= 1:
        return list(problems), 0.0
    adj = build_neighbor_graph(rows, cols)
    sim = [[0.0] * n for _ in range(n)]
    for i in range(n):
        pi = problems[i]
        for j in range(i + 1, n):
            s = pair_similarity(pi, problems[j])
            sim[i][j] = s
            sim[j][i] = s

    placed = [-1] * n
    remaining = list(range(n))
    rng.shuffle(remaining)

    for pos in range(n):
        best_i = 0
        best_cost = float("inf")
        nbs = adj[pos]
        for idx, cand in enumerate(remaining):
            cost = 0.0
            sc = sim[cand]
            for nb_pos, w in nbs:
                nb_id = placed[nb_pos]
                if nb_id != -1:
                    cost += w * sc[nb_id]
            if cost < best_cost:
                best_cost = cost
                best_i = idx
                if cost == 0.0:
                    break
        placed[pos] = remaining.pop(best_i)

    def swap_delta(u: int, v: int) -> float:
        pu, pv = placed[u], placed[v]
        if pu == pv:
            return 0.0
        su, sv = sim[pu], sim[pv]
        delta = 0.0
        for nb, w in adj[u]:
            if nb != v:
                pnb = placed[nb]
                delta += w * (sv[pnb] - su[pnb])
        for nb, w in adj[v]:
            if nb != u:
                pnb = placed[nb]
                delta += w * (su[pnb] - sv[pnb])
        return delta

    t0, t1 = 12.0, 0.05
    for step in range(iterations):
        u = rng.randrange(n)
        v = rng.randrange(n - 1)
        if v >= u:
            v += 1
        d = swap_delta(u, v)
        if d <= 0.0 or rng.random() < math.exp(-d / (t0 * ((t1 / t0) ** (step / iterations)))):
            placed[u], placed[v] = placed[v], placed[u]

    for _ in range(3):
        improved = False
        for u in range(n):
            for v in range(u + 1, n):
                if swap_delta(u, v) < -1e-9:
                    placed[u], placed[v] = placed[v], placed[u]
                    improved = True
        if not improved:
            break

    energy = sum(
        w * sim[placed[u]][placed[v]]
        for u in range(n)
        for v, w in adj[u]
        if u < v
    )
    return [problems[idx] for idx in placed], energy


def select_page(
    buckets: Dict[Tuple[str, bool], List[MathProblem]],
    patterns: Sequence[str],
    count: int,
    hard_ratio: float,
    used_fps: Set[str],
    sheet_used_fps: Set[str],
    sheet_families: Set[Tuple[Any, ...]],
    rng: random.Random,
) -> Tuple[List[MathProblem], int]:
    base_per_pat = count // len(patterns)
    rem_pat = count % len(patterns)
    pat_order = list(patterns)
    rng.shuffle(pat_order)
    pat_counts = {
        p: base_per_pat + (1 if i < rem_pat else 0)
        for i, p in enumerate(pat_order)
    }

    selected: List[MathProblem] = []
    page_fps: Set[str] = set()
    ans_counter: Counter[int] = Counter()
    reused_count = 0

    def draw(
        pat: str,
        is_hard: bool,
        need: int,
        exclude_fps: Set[str],
        count_as_reuse: bool = False,
    ) -> int:
        nonlocal reused_count
        pool = [
            p
            for p in buckets[(pat, is_hard)]
            if p.fingerprint not in exclude_fps and p.fingerprint not in page_fps
        ]
        fresh = [p for p in pool if p.canonical_family not in sheet_families]
        rng.shuffle(fresh)
        rng.shuffle(pool)
        got = 0

        def take_from(cands: List[MathProblem], strict_fam: bool) -> None:
            nonlocal got, reused_count
            while got < need and cands:
                k = min(25, len(cands))
                best_i = 0
                best_sc = (99999, 99999.0)
                for i in range(k):
                    cand = cands[i]
                    if cand.fingerprint in exclude_fps or cand.fingerprint in page_fps:
                        continue
                    sc = (ans_counter[cand.ans], rng.random())
                    if sc < best_sc:
                        best_sc = sc
                        best_i = i
                chosen = cands.pop(best_i)
                if chosen.fingerprint in exclude_fps or chosen.fingerprint in page_fps:
                    continue
                if strict_fam and chosen.canonical_family in sheet_families:
                    continue
                if count_as_reuse and chosen.fingerprint in used_fps:
                    reused_count += 1
                used_fps.add(chosen.fingerprint)
                sheet_used_fps.add(chosen.fingerprint)
                page_fps.add(chosen.fingerprint)
                sheet_families.add(chosen.canonical_family)
                ans_counter[chosen.ans] += 1
                selected.append(chosen)
                got += 1

        take_from(fresh, strict_fam=True)
        if got < need:
            fallback = [
                p
                for p in pool
                if p.fingerprint not in exclude_fps and p.fingerprint not in page_fps
            ]
            take_from(fallback, strict_fam=False)
        return got

    for pat in patterns:
        total_p = pat_counts[pat]
        pat_capacity = len(buckets[(pat, True)]) + len(buckets[(pat, False)])
        if total_p > pat_capacity:
            raise ValueError(
                f"题型 {pat} 全题库仅 {pat_capacity} 道唯一题，无法满足单面 {total_p} 题（单面总数 {count}）。"
                f"请调小 --rows / --cols（当前模式单面最多约 {pat_capacity * len(patterns)} 题）。"
            )
        want_hard = round(total_p * hard_ratio)
        want_easy = total_p - want_hard
        # 第一轮：优先抽取全局（含跨天历史+已出份）未用过的新题
        got_h = draw(pat, True, want_hard, used_fps)
        got_e = draw(pat, False, want_easy + (want_hard - got_h), used_fps)
        got = got_h + got_e
        if got < total_p:
            got += draw(pat, True, total_p - got, used_fps)
        # 第二轮：有限题库跨份耗尽时，优先保证同份内（正反两面）0 重复
        if got < total_p:
            rem = total_p - got
            rem_h = round(rem * hard_ratio)
            g2h = draw(pat, True, rem_h, sheet_used_fps, count_as_reuse=True)
            g2e = draw(pat, False, rem - g2h, sheet_used_fps, count_as_reuse=True)
            got += g2h + g2e
            if got < total_p:
                got += draw(pat, True, total_p - got, sheet_used_fps, count_as_reuse=True)
        # 第三轮：如单份正反总题数 > 全池（如 muldiv_table 双面 200 题 > 128 题池），保证单面内 0 重复
        if got < total_p:
            rem = total_p - got
            rem_h = round(rem * hard_ratio)
            g3h = draw(pat, True, rem_h, page_fps, count_as_reuse=True)
            g3e = draw(pat, False, rem - g3h, page_fps, count_as_reuse=True)
            got += g3h + g3e
            if got < total_p:
                got += draw(pat, True, total_p - got, page_fps, count_as_reuse=True)
        if got < total_p:
            raise RuntimeError(
                f"题型 {pat} 可用题目不足（需要 {total_p}，仅得 {got}）。"
            )

    return selected, reused_count


def audit_grid(page: Sequence[MathProblem], rows: int, cols: int) -> Dict[str, Any]:
    hard_pct = round(sum(1 for p in page if p.has_hard) * 100.0 / len(page), 1)
    same_ans = near_ans = same_prefix = 0
    for r in range(rows):
        for c in range(cols):
            p = page[r * cols + c]
            for dr, dc in ((1, 0), (0, 1)):
                nr, nc = r + dr, c + dc
                if nr < rows and nc < cols:
                    q = page[nr * cols + nc]
                    d = abs(p.ans - q.ans)
                    if d == 0:
                        same_ans += 1
                    elif d == 1:
                        near_ans += 1
                    if p.prefix_key == q.prefix_key:
                        same_prefix += 1
    return {
        "hard_pct": hard_pct,
        "same_ans": same_ans,
        "near_ans": near_ans,
        "same_prefix": same_prefix,
    }


MODE_DEFAULTS = {
    "addsub20_chain": ("一年级 20 以内连加连减口算练习", "20以内连加连减", "一年级", 30, 4),
    "addsub20": ("一年级 20 以内加减法口算练习", "20以内加减法", "一年级", 30, 4),
    "addsub100": ("小学 100 以内加减法口算练习", "100以内加减法", "二年级", 25, 4),
    "addsub100_chain": ("小学 100 以内连加连减口算练习", "100以内连加连减", "二年级", 25, 4),
    "muldiv_table": ("二年级表内乘除法口算练习", "表内乘除法", "二年级", 25, 4),
    "mixed_muldiv_addsub": ("小学乘加乘减与除加除减混合口算", "乘除加减混合", "二年级", 25, 4),
}


def main() -> None:
    parser = argparse.ArgumentParser(
        description="小学数学口算生成器（自动调用通用渲染引擎并支持跨天去重）"
    )
    parser.add_argument(
        "--mode",
        choices=tuple(MODE_DEFAULTS.keys()),
        default="addsub20_chain",
        help="计算题模式",
    )
    parser.add_argument("--stage", type=str, default="小学", help="学段目录名（默认：小学）")
    parser.add_argument("--grade", type=str, default=None, help="年级目录名（默认按模式自动选）")
    parser.add_argument("--subject", type=str, default="数学", help="科目目录名（默认：数学）")
    parser.add_argument("--title", type=str, default=None, help="试卷标题")
    parser.add_argument("--prefix", type=str, default=None, help="输出文件名前缀")
    parser.add_argument("--sheets", type=int, default=5, help="份数（默认 5）")
    parser.add_argument(
        "--print-mode",
        choices=("single", "duplex"),
        required=True,
        help="打印方式（必填）：single=单面打印，duplex=双面打印",
    )
    parser.add_argument(
        "--page-size",
        choices=tuple(PAGE_SIZES_MM.keys()),
        default="A4",
        help="纸张格式（默认 A4，支持 A4/A4_LANDSCAPE/A3/A3_LANDSCAPE/B4/B5/LETTER）",
    )
    parser.add_argument("--rows", type=int, default=None, help="每面行数（默认按模式自动选）")
    parser.add_argument("--cols", type=int, default=None, help="每面列数（默认 4）")
    parser.add_argument(
        "--answer-style",
        choices=("underline", "box", "parens"),
        default="underline",
        help="作答区样式（默认 underline）",
    )
    parser.add_argument("--hard-ratio", type=float, default=0.65, help="进退位/偏难题占比（默认 0.65）")
    parser.add_argument("--seed", type=int, default=None, help="随机种子（默认按当天日期）")
    parser.add_argument("--date", type=str, default=None, help="日期目录 YYYY-MM-DD（默认当天）")
    parser.add_argument("--out-dir", type=str, default=".", help="工作区根目录")
    parser.add_argument("--sample-only", action="store_true", help="仅生成第 1 份样卷")
    parser.add_argument("--ignore-history", action="store_true", help="忽略跨天历史去重库")
    args = parser.parse_args()

    def_title, def_topic, def_grade, def_rows, def_cols = MODE_DEFAULTS[args.mode]
    grade = args.grade or def_grade
    title = args.title or def_title
    prefix = args.prefix or f"{grade}{def_topic}"
    rows = args.rows if args.rows is not None else def_rows
    cols = args.cols if args.cols is not None else def_cols
    if args.sheets < 1:
        parser.error("--sheets 必须 >= 1")
    if rows < 1 or cols < 1:
        parser.error("--rows 和 --cols 必须 >= 1")
    if not (0.0 <= args.hard_ratio <= 1.0):
        parser.error("--hard-ratio 必须在 0.0 到 1.0 之间")
    per_page = rows * cols
    date_val = args.date or datetime.date.today().strftime("%Y-%m-%d")
    seed = args.seed if args.seed is not None else int(date_val.replace("-", ""))
    rng = random.Random(seed)

    # 1. 构建候选池
    if args.mode == "addsub20_chain":
        buckets = build_pool_addsub20_chain()
    elif args.mode == "addsub20":
        buckets = build_pool_addsub20()
    elif args.mode == "addsub100":
        buckets = build_pool_addsub100()
    elif args.mode == "addsub100_chain":
        buckets = build_pool_addsub100_chain(rng_seed=seed)
    elif args.mode == "muldiv_table":
        buckets = build_pool_muldiv_table()
    else:
        buckets = build_pool_mixed_muldiv_addsub()

    patterns = sorted({pat for pat, _ in buckets.keys()})
    total_pool = sum(len(v) for v in buckets.values())
    print(f"模式={args.mode} | 候选总题库={total_pool} | 每面={cols}列×{rows}行={per_page}题")

    # 2. 加载跨天历史去重指纹（排除当前同日期同专题批次，确保样卷->完整份数一致）
    used_fps: Set[str] = set()
    batch_id = f"{date_val}:{prefix}"
    if not args.ignore_history:
        history = WorksheetHistory(Path(args.out_dir))
        prev = history.get_previous_fingerprints(
            stage=args.stage, grade=grade, subject=args.subject, exclude_batch_id=batch_id
        )
        used_fps.update(prev)
        if prev:
            print(f"已加载跨天历史去重指纹：{len(prev)} 条（将自动避开历史旧题）")

    # 3. 逐份抽题 + 2D 防相似排布
    target_sheets = 1 if args.sample_only else args.sheets
    sides = ("正面", "背面") if args.print_mode == "duplex" else ("单面",)
    sheets_spec: List[Dict[str, Any]] = []

    total_reused = 0
    for s in range(1, target_sheets + 1):
        sheet_used_fps: Set[str] = set()
        sheet_families: Set[Tuple[Any, ...]] = set()
        pages_spec: List[Dict[str, Any]] = []
        for side_name in sides:
            raw, reused = select_page(
                buckets=buckets,
                patterns=patterns,
                count=per_page,
                hard_ratio=args.hard_ratio,
                used_fps=used_fps,
                sheet_used_fps=sheet_used_fps,
                sheet_families=sheet_families,
                rng=rng,
            )
            total_reused += reused
            ordered, energy = optimize_grid(raw, rows=rows, cols=cols, rng=rng)
            st = audit_grid(ordered, rows=rows, cols=cols)
            reuse_tag = f" | 题库轮换复用={reused}" if reused else ""
            print(
                f"第 {s} 份 {side_name}: {len(ordered)}题 | "
                f"进退位/偏难 {st['hard_pct']}% | 相邻同答案={st['same_ans']} | "
                f"相邻差1={st['near_ans']} | 相邻同前项={st['same_prefix']} | 能量={energy:.1f}{reuse_tag}"
            )
            pages_spec.append(
                {
                    "score": per_page,
                    "sections": [
                        {
                            "type": "calc_grid",
                            "columns": cols,
                            "group_rows": 5,
                            "answer_style": args.answer_style,
                            "fill_page": True,
                            "font_size_pt": 10.8 if rows >= 28 else 11.5,
                            "items": [
                                {"expr": p.expr, "answer": str(p.ans)} for p in ordered
                            ],
                        }
                    ],
                }
            )
        sheets_spec.append({"pages": pages_spec})

    if total_reused:
        print(
            f"[提示] 当前模式（{args.mode}）全题库共 {total_pool} 题，超出部分已自动启用单面 0 重复轮换复用（共轮换 {total_reused} 题）。"
        )

    spec: Dict[str, Any] = {
        "stage": args.stage,
        "grade": grade,
        "subject": args.subject,
        "topic": def_topic,
        "prefix": prefix,
        "title": title,
        "subtitle": f"{def_topic}（每面 {per_page} 题 · {cols}列×{rows}行）",
        "total_score": per_page,
        "page_size": args.page_size,
        "date": date_val,
        "sheets": sheets_spec,
    }

    render_from_spec(
        spec=spec,
        out_root=Path(args.out_dir),
        print_mode=args.print_mode,
        date_str=date_val,
        sample_only=args.sample_only,
        ignore_history=args.ignore_history,
    )


if __name__ == "__main__":
    main()
