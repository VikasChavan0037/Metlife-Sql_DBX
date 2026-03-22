"""
Durable run trace persistence for discovery, conversion, test, and benchmark stages.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List, Optional

from .contracts import make_run_id, utc_timestamp


class RunTraceStore:
    def __init__(self, path: str):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if not self.path.exists():
            self.path.write_text("", encoding="utf-8")

    def append(self, stage: str, payload: Dict[str, Any]) -> Dict[str, Any]:
        entry = {
            "trace_id": make_run_id("trace"),
            "stage": stage,
            "recorded_at": utc_timestamp(),
            **payload,
        }
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(entry, ensure_ascii=True) + "\n")
        return entry

    def list_recent(
        self,
        *,
        limit: int = 200,
        stage: Optional[str] = None,
        filename: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        records = self._read_all()
        filtered = []
        for item in reversed(records):
            if stage and item.get("stage") != stage:
                continue
            if filename and item.get("filename") != filename:
                continue
            filtered.append(item)
            if len(filtered) >= limit:
                break
        return filtered

    def prior_runs_for_retrieval(self, *, limit: int = 200) -> List[Dict[str, Any]]:
        records = self.list_recent(limit=limit)
        by_key: Dict[tuple[str, str], Dict[str, Any]] = {}
        for item in records:
            stage = str(item.get("stage", "")).strip()
            filename = str(item.get("filename", "")).strip()
            if stage not in {"conversion", "test"} or not filename:
                continue
            key = (stage, filename)
            if key in by_key:
                continue
            by_key[key] = {
                "filename": filename,
                "stage": stage,
                "rationalization_entries": item.get("rationalization_entries", []),
                "decision_impact_summary": item.get("decision_impact_summary", {}),
                "quality_score": item.get("quality_score", {}),
                "comparison": item.get("comparison", {}),
                "retrieval_traces": item.get("retrieval_traces", {}),
                "agent_runs": item.get("agent_runs", []),
            }
        return list(by_key.values())

    def _read_all(self) -> List[Dict[str, Any]]:
        records: List[Dict[str, Any]] = []
        try:
            with self.path.open("r", encoding="utf-8") as handle:
                for line in handle:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        records.append(json.loads(line))
                    except json.JSONDecodeError:
                        continue
        except FileNotFoundError:
            return []
        return records
