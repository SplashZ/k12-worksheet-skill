#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
跨天历史去重存储模块（轻量 JSON，无第三方依赖）。

在输出根目录下维护 `.worksheet_history.json`，按 (学段, 年级, 科目) 和 batch_id 隔离：
- 同一 batch_id（例如同一天同专题先出样卷再出完整份数）重跑时，不会误拦截自己；
- 不同日期或不同专题再次出题时，可自动避开历史已出过的题目；
- 支持 `--ignore-history`（复习旧题时跳过过滤）。
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Dict, Iterable, List, Set

HISTORY_FILENAME = ".worksheet_history.json"


def normalize_fingerprint(text: str) -> str:
    """将题干规范化为去重指纹（忽略多余空白与常见符号差异）。"""
    s = text.strip().lower()
    s = s.replace("−", "-").replace("－", "-").replace("×", "*").replace("÷", "/")
    s = s.replace("（", "(").replace("）", ")").replace("：", ":").replace("，", ",")
    s = re.sub(r"\s+", "", s)
    return s


class WorksheetHistory:
    def __init__(self, root_dir: Path) -> None:
        self.path = Path(root_dir) / HISTORY_FILENAME
        self._data: Dict[str, Dict[str, List[str]]] = {}
        self._load()

    def _load(self) -> None:
        if self.path.exists():
            try:
                raw = json.loads(self.path.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    self._data = raw
            except (json.JSONDecodeError, OSError):
                self._data = {}

    @staticmethod
    def scope_key(stage: str, grade: str, subject: str) -> str:
        return f"{stage}/{grade}/{subject}"

    def get_previous_fingerprints(
        self,
        stage: str,
        grade: str,
        subject: str,
        exclude_batch_id: str = "",
    ) -> Set[str]:
        """获取同(学段/年级/科目)下除当前 batch_id 外的全部历史题目指纹。"""
        scope = self.scope_key(stage, grade, subject)
        batches = self._data.get(scope, {})
        result: Set[str] = set()
        for bid, items in batches.items():
            if exclude_batch_id and bid == exclude_batch_id:
                continue
            result.update(items)
        return result

    def commit_batch(
        self,
        stage: str,
        grade: str,
        subject: str,
        batch_id: str,
        fingerprints: Iterable[str],
    ) -> int:
        """记录（或覆盖更新）当前批次的题目指纹并写盘。"""
        scope = self.scope_key(stage, grade, subject)
        if scope not in self._data:
            self._data[scope] = {}
        unique_list = sorted(set(fingerprints))
        self._data[scope][batch_id] = unique_list
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(
            json.dumps(self._data, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        return len(unique_list)
