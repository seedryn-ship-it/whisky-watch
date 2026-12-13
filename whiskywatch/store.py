"""가격 이력(JSONL)과 상태(JSON) 저장 + 기준가(중앙값) 계산.

이력은 git 에 커밋되어도 부담 없도록 '변동이 있거나 heartbeat 시간이 지났을 때만' 기록합니다.
"""

from __future__ import annotations

import json
import statistics
import time
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable

DAY = 86400


def _day(ts: float) -> str:
    return datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m-%d")


class History:
    """가격 이력.

    GitHub 는 100MB 가 넘는 파일의 push 를 거부하므로, 이력을 한 파일에 계속 쌓지 않고
    ``data/history/YYYY-MM.jsonl`` 처럼 월별 파일로 나눠 저장합니다. 저장할 때 (샵·상품·일) 단위
    최저가 1건과 상품별 마지막 관측 1건만 남기고 나머지는 지웁니다(기준가 계산에는 일별 최저가만 쓰임).
    예전 단일 파일(``data/history.jsonl``)이 있으면 읽어 들인 뒤 월별 파일로 옮기고 지웁니다.
    """

    def __init__(self, path: str | Path):
        self.path = Path(path)  # 예전 단일 파일 경로(있으면 읽고, 저장 시 삭제)
        self.dir = self.path.parent / self.path.stem  # 월별 파일 폴더: data/history/
        self.rows: list[dict] = []
        self._last: dict[str, dict] = {}  # "shop|url" -> 마지막 행
        self._new: list[dict] = []
        files = sorted(self.dir.glob("*.jsonl")) if self.dir.is_dir() else []
        if self.path.is_file():
            files.insert(0, self.path)
        for f in files:
            for line in f.read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if not line:
                    continue
                try:
                    row = json.loads(line)
                except json.JSONDecodeError:
                    continue
                self.rows.append(row)
        self.rows.sort(key=lambda r: r["t"])
        for row in self.rows:
            self._last[f"{row['shop']}|{row['url']}"] = row

    # --------------------------------------------------------------- write
    def record(
        self,
        row: dict,
        *,
        heartbeat_hours: float,
        change_pct: float,
    ) -> bool:
        """변동/하트비트 조건을 만족할 때만 기록. 기록했으면 True."""
        k = f"{row['shop']}|{row['url']}"
        prev = self._last.get(k)
        if prev is not None:
            age_h = (row["t"] - prev["t"]) / 3600
            change = abs(row["landed"] - prev["landed"]) / max(prev["landed"], 1) * 100
            if age_h < heartbeat_hours and change < change_pct and row.get("stock") == prev.get("stock"):
                return False
        self.rows.append(row)
        self._new.append(row)
        self._last[k] = row
        return True

    def _compact(self, rows: list[dict]) -> list[dict]:
        """(샵·상품·일) 단위 최저가 1건 + 상품별 마지막 관측 1건만 남김."""
        keep: dict[int, dict] = {}
        daily: dict[tuple[str, str, str], dict] = {}
        for r in rows:
            slot = (r["shop"], r["url"], _day(r["t"]))
            if slot not in daily or r["landed"] < daily[slot]["landed"]:
                daily[slot] = r
        for r in daily.values():
            keep[id(r)] = r
        for r in self._last.values():
            keep[id(r)] = r
        return sorted((r for r in rows if id(r) in keep), key=lambda r: r["t"])

    def save(self, retention_days: int, now: float | None = None) -> bool:
        """변경이 있을 때만 월별 파일을 다시 씀. 오래된 행은 정리. 변경 여부 반환."""
        now = now or time.time()
        cutoff = now - retention_days * DAY
        pruned = self._compact([r for r in self.rows if r["t"] >= cutoff])
        legacy = self.path.is_file()
        changed = bool(self._new) or len(pruned) != len(self.rows) or legacy
        if not changed:
            return False
        months: dict[str, list[dict]] = defaultdict(list)
        for r in pruned:
            months[datetime.fromtimestamp(r["t"], tz=timezone.utc).strftime("%Y-%m")].append(r)
        self.dir.mkdir(parents=True, exist_ok=True)
        for old in self.dir.glob("*.jsonl"):
            if old.stem not in months:
                old.unlink()
        for month, rows in months.items():
            with (self.dir / f"{month}.jsonl").open("w", encoding="utf-8") as f:
                for r in rows:
                    f.write(json.dumps(r, ensure_ascii=False, separators=(",", ":")) + "\n")
        if legacy:
            self.path.unlink()
        self.rows = pruned
        self._new = []
        return True

    # ---------------------------------------------------------- baseline
    def build_index(self, now: float, days: int) -> dict[str, list[int]]:
        """{비교 키: [(상품·샵·일) 단위 최저 도착가, ...]} — full key 와 family key 모두로 색인."""
        cutoff = now - days * DAY
        daily: dict[tuple[str, str, str], dict] = {}
        for r in self.rows:
            if r["t"] < cutoff:
                continue
            slot = (r["shop"], r["url"], _day(r["t"]))
            if slot not in daily or r["landed"] < daily[slot]["landed"]:
                daily[slot] = r
        index: dict[str, list[int]] = defaultdict(list)
        for r in daily.values():
            index[r["key"]].append(r["landed"])
            if r.get("fam") and r["fam"] != r["key"]:
                index[r["fam"]].append(r["landed"])
        return index


@dataclass
class Baseline:
    median_krw: int
    samples: int
    key: str
    source: str  # "history" | "seed" | "cap"
    low_krw: int = 0  # '역대 최저가' 경신 판단에 쓰는 값 (history: 기간 내 최저가, seed: 시드 가격, cap: 목표가)


def lookup_baseline(
    index: dict[str, list[int]],
    keys: Iterable[str],
    min_samples: int,
    seeds: list[dict] | None = None,
    title_folded: str = "",
    term_matches=None,
) -> Baseline | None:
    for k in keys:
        vals = index.get(k, [])
        if len(vals) >= min_samples:
            return Baseline(int(statistics.median(vals)), len(vals), k, "history", low_krw=min(vals))
    for s in seeds or []:
        if term_matches and term_matches(title_folded, str(s["match"])):
            krw = int(s["krw"])
            return Baseline(krw, 0, str(s["match"]), "seed", low_krw=krw)
    return None


class State:
    """알림 중복 방지, 샵 장애 카운터, 환율 캐시 등."""

    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.data: dict = {"alerts": {}, "health": {}}
        if self.path.exists():
            try:
                self.data.update(json.loads(self.path.read_text(encoding="utf-8")))
            except json.JSONDecodeError:
                pass
        self._orig = json.dumps(self.data, sort_keys=True)

    @property
    def alerts(self) -> dict:
        return self.data.setdefault("alerts", {})

    @property
    def health(self) -> dict:
        return self.data.setdefault("health", {})

    def save(self) -> bool:
        cur = json.dumps(self.data, sort_keys=True)
        if cur == self._orig:
            return False
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(self.data, ensure_ascii=False, indent=1, sort_keys=True), encoding="utf-8")
        self._orig = cur
        return True
