"""Persistent review-decision registry and governed-rule store."""
from __future__ import annotations

import json
import os
from typing import Dict, List, Optional
from uuid import uuid4

from .contracts import OverridePatch, ReviewDecision, to_dict, utc_timestamp


_ACTIVE_FILE_STATUSES = {"accepted"}
_PENDING_GLOBAL_STATUSES = {"pending_governance"}
_PUBLISHED_GLOBAL_STATUSES = {"published", "promoted_to_kb"}
_OPTIMIZATION_RULE_TYPE = "dbx_optimization"


class ReviewStore:
    def __init__(self, path: str):
        self.path = path
        self.state = self._load_state()

    def _default_state(self) -> dict:
        return {"version": 1, "files": {}}

    def _load_state(self) -> dict:
        if not os.path.exists(self.path):
            return self._default_state()
        try:
            with open(self.path, "r", encoding="utf-8") as handle:
                payload = json.load(handle)
            if isinstance(payload, dict) and isinstance(payload.get("files"), dict):
                if self._normalize_legacy_statuses(payload):
                    self.state = payload
                    self._save_state()
                return payload
        except Exception:
            pass
        return self._default_state()

    def _save_state(self):
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        with open(self.path, "w", encoding="utf-8") as handle:
            json.dump(self.state, handle, indent=2, sort_keys=True)

    def list_decisions(self, filename: str) -> List[dict]:
        decisions = self.state.get("files", {}).get(filename, [])
        return sorted(decisions, key=lambda item: (item.get("updated_at", ""), item.get("review_key", "")))

    def upsert_decisions(self, filename: str, decisions: List[dict]) -> List[dict]:
        file_decisions = list(self.state.setdefault("files", {}).get(filename, []))
        indexed = {self._decision_identity(item): dict(item) for item in file_decisions}

        for payload in decisions:
            if not payload:
                continue
            requested_status = (payload.get("status") or "accepted").strip().lower()
            promote_to_kb = bool(payload.get("promote_to_kb"))
            local_payload = dict(payload)
            local_payload["scope"] = "file"
            local_payload["promote_to_kb"] = False
            local_payload["status"] = requested_status
            self._upsert_single_decision(indexed, filename, local_payload)
            if promote_to_kb:
                governance_payload = dict(payload)
                governance_payload["scope"] = "global"
                governance_payload["promote_to_kb"] = True
                governance_payload["status"] = "pending_governance"
                self._upsert_single_decision(indexed, filename, governance_payload)

        stored = sorted(indexed.values(), key=lambda item: (item.get("updated_at", ""), item.get("review_key", "")))
        self.state.setdefault("files", {})[filename] = stored
        self._save_state()
        return stored

    def _upsert_single_decision(self, indexed: Dict[str, dict], filename: str, payload: dict):
        identity = self._decision_identity(payload)
        current = indexed.get(identity) or {}
        created_at = current.get("created_at") if current else utc_timestamp()
        promote_to_kb = bool(payload.get("promote_to_kb"))
        scope = "global" if promote_to_kb else (payload.get("scope") or current.get("scope") if current else "file")
        status = "pending_governance" if promote_to_kb else (payload.get("status") or current.get("status") or "accepted")
        resolution_type = _resolution_type_for_payload(payload, promote_to_kb)
        decision = ReviewDecision(
            decision_id=payload.get("decision_id") or (current.get("decision_id") if current else f"rvw_{uuid4().hex[:12]}"),
            filename=filename,
            review_key=payload.get("review_key", current.get("review_key") if current else "manual"),
            review_type=payload.get("review_type", current.get("review_type") if current else "manual_override"),
            status=status,
            resolution_type=payload.get("resolution_type") or current.get("resolution_type") or resolution_type,
            override_key=(payload.get("override_key") or current.get("override_key") or "").strip(),
            override_value=(payload.get("override_value") or current.get("override_value") or "").strip(),
            recommendation_label=(payload.get("recommendation_label") or current.get("recommendation_label") or "").strip(),
            reviewer_notes=(payload.get("reviewer_notes") or current.get("reviewer_notes") or "").strip(),
            scope=scope,
            created_at=created_at,
            updated_at=utc_timestamp(),
        )
        indexed[identity] = to_dict(decision)

    def set_manual_overrides(self, filename: str, overrides: Dict[str, str]) -> List[dict]:
        file_decisions = [
            item for item in self.state.setdefault("files", {}).get(filename, [])
            if item.get("review_type") != "manual_override"
        ]
        for key, value in sorted((overrides or {}).items()):
            if not str(value).strip():
                continue
            now = utc_timestamp()
            file_decisions.append(to_dict(ReviewDecision(
                decision_id=f"manual_{uuid4().hex[:10]}",
                filename=filename,
                review_key=f"manual:{key}",
                review_type="manual_override",
                status="accepted",
                resolution_type="runtime_override",
                override_key=str(key).strip(),
                override_value=str(value).strip(),
                recommendation_label="Manual override",
                reviewer_notes="",
                scope="file",
                created_at=now,
                updated_at=now,
            )))
        self.state.setdefault("files", {})[filename] = file_decisions
        self._save_state()
        return self.list_decisions(filename)

    def get_file_overrides(self, filename: str) -> Dict[str, str]:
        effective = {}
        for decision in self.list_decisions(filename):
            if decision.get("status") not in _ACTIVE_FILE_STATUSES:
                continue
            if decision.get("scope") == "global":
                continue
            if _is_compiler_override_resolution(decision.get("resolution_type")) and _is_runtime_override_key(decision.get("override_key")) and decision.get("override_value"):
                effective[decision["override_key"]] = decision["override_value"]
        return effective

    def get_effective_overrides(self, filename: str) -> Dict[str, str]:
        effective = {}
        for patch in self.get_effective_patches(filename):
            if not _is_compiler_override_resolution(patch.resolution_type):
                continue
            if _is_runtime_override_key(patch.key) and patch.value:
                effective[patch.key] = patch.value
        return effective

    def get_published_compiler_patches(self) -> List[OverridePatch]:
        patches: List[OverridePatch] = []
        for decision in self._all_published_decisions():
            override_key = decision.get("override_key", "")
            override_value = decision.get("override_value", "")
            if not override_key or not override_value:
                continue
            if _rule_type_for_decision(decision) == _OPTIMIZATION_RULE_TYPE:
                continue
            patches.append(OverridePatch(
                key=override_key,
                value=override_value,
                rule_type=_rule_type_for_decision(decision),
                resolution_type=decision.get("resolution_type") or _resolution_type_for_decision(decision),
                scope="global",
                source="review_decision",
                filename=decision.get("filename", ""),
                review_key=decision.get("review_key", ""),
                status=decision.get("status", "published"),
            ))
        return patches

    def list_optimization_governance_candidates(self) -> List[dict]:
        candidates = []
        for items in self.state.get("files", {}).values():
            for item in items:
                if item.get("scope") == "global" and item.get("status") in _PENDING_GLOBAL_STATUSES and _rule_type_for_decision(item) == _OPTIMIZATION_RULE_TYPE:
                    candidate = dict(item)
                    candidate["rule_type"] = _rule_type_for_decision(candidate)
                    candidates.append(candidate)
        return sorted(candidates, key=lambda item: (item.get("updated_at", ""), item.get("review_key", "")))

    def get_effective_patches(self, filename: str) -> List[OverridePatch]:
        patches: List[OverridePatch] = []
        for decision in self._all_published_decisions():
            patch = _patch_from_decision(decision)
            if patch:
                patches.append(patch)
        for decision in self.list_decisions(filename):
            if decision.get("status") not in _ACTIVE_FILE_STATUSES:
                continue
            if decision.get("scope") == "global":
                continue
            patch = _patch_from_decision(decision)
            if patch:
                patches.append(patch)
        return patches

    def list_governance_candidates(self) -> List[dict]:
        candidates = []
        for items in self.state.get("files", {}).values():
            for item in items:
                if item.get("scope") == "global" and item.get("status") in _PENDING_GLOBAL_STATUSES and _rule_type_for_decision(item) != _OPTIMIZATION_RULE_TYPE:
                    candidate = dict(item)
                    candidate["rule_type"] = _rule_type_for_decision(candidate)
                    candidates.append(candidate)
        return sorted(candidates, key=lambda item: (item.get("updated_at", ""), item.get("review_key", "")))

    def list_published_rules(self) -> List[dict]:
        rules = []
        for items in self.state.get("files", {}).values():
            for item in items:
                if item.get("scope") == "global" and item.get("status") in _PUBLISHED_GLOBAL_STATUSES and _rule_type_for_decision(item) != _OPTIMIZATION_RULE_TYPE:
                    rule = dict(item)
                    rule["rule_type"] = _rule_type_for_decision(rule)
                    rules.append(rule)
        return sorted(rules, key=lambda item: (item.get("updated_at", ""), item.get("review_key", "")))

    def list_published_optimization_notes(self) -> List[dict]:
        notes = []
        for items in self.state.get("files", {}).values():
            for item in items:
                if item.get("scope") == "global" and item.get("status") in _PUBLISHED_GLOBAL_STATUSES and _rule_type_for_decision(item) == _OPTIMIZATION_RULE_TYPE:
                    note = dict(item)
                    note["rule_type"] = _rule_type_for_decision(note)
                    notes.append(note)
        return sorted(notes, key=lambda item: (item.get("updated_at", ""), item.get("review_key", "")))

    def apply_governance_actions(self, actions: List[dict]) -> dict:
        requested = {
            str(action.get("decision_id", "")).strip(): str(action.get("action", "")).strip().lower()
            for action in actions or []
            if str(action.get("decision_id", "")).strip()
        }
        updated = {"published": 0, "rejected": 0}
        if not requested:
            return updated
        for items in self.state.get("files", {}).values():
            for item in items:
                action = requested.get(item.get("decision_id", ""))
                if not action:
                    continue
                if action == "publish":
                    item["status"] = "published"
                    item["updated_at"] = utc_timestamp()
                    updated["published"] += 1
                elif action == "reject":
                    item["status"] = "rejected"
                    item["updated_at"] = utc_timestamp()
                    updated["rejected"] += 1
        self._save_state()
        return updated

    def summary(self) -> dict:
        decisions = [item for items in self.state.get("files", {}).values() for item in items]
        pending = [item for item in decisions if item.get("status") in _PENDING_GLOBAL_STATUSES and _rule_type_for_decision(item) != _OPTIMIZATION_RULE_TYPE]
        published = [item for item in decisions if item.get("status") in _PUBLISHED_GLOBAL_STATUSES and _rule_type_for_decision(item) != _OPTIMIZATION_RULE_TYPE]
        pending_optimization = [item for item in decisions if item.get("status") in _PENDING_GLOBAL_STATUSES and _rule_type_for_decision(item) == _OPTIMIZATION_RULE_TYPE]
        published_optimization = [item for item in decisions if item.get("status") in _PUBLISHED_GLOBAL_STATUSES and _rule_type_for_decision(item) == _OPTIMIZATION_RULE_TYPE]
        return {
            "files": len(self.state.get("files", {})),
            "decisions": len(decisions),
            "pending_governance": len(pending),
            "published_rules": len(published),
            "pending_optimization_governance": len(pending_optimization),
            "published_optimization_notes": len(published_optimization),
        }

    def _all_published_decisions(self) -> List[dict]:
        decisions = []
        for items in self.state.get("files", {}).values():
            for item in items:
                if item.get("status") in _PUBLISHED_GLOBAL_STATUSES:
                    decisions.append(item)
        return decisions

    def _normalize_legacy_statuses(self, payload: dict) -> bool:
        changed = False
        for items in payload.get("files", {}).values():
            for item in items:
                if item.get("status") == "promoted_to_kb":
                    item["status"] = "published"
                    changed = True
        return changed

    def _decision_identity(self, payload: dict) -> str:
        review_key = str(payload.get("review_key") or "manual").strip()
        override_key = str(payload.get("override_key") or "").strip()
        scope = str(payload.get("scope") or ("global" if payload.get("promote_to_kb") else "file")).strip()
        if review_key and override_key:
            return f"{review_key}|{override_key}|{scope}"
        if review_key:
            return f"{review_key}|{scope}"
        return str(payload.get("decision_id") or uuid4().hex)


def _is_runtime_override_key(override_key: Optional[str]) -> bool:
    key = str(override_key or "").strip().lower()
    if not key:
        return False
    return key.startswith("route:") or "." in key


def _is_compiler_override_resolution(resolution_type: Optional[str]) -> bool:
    normalized = str(resolution_type or "").strip().lower()
    return normalized in {"runtime_override", "unsupported_field", "governance_patch"}


def _rule_type_from_override_key(override_key: str) -> str:
    key = str(override_key or "").strip().lower()
    if key.startswith("route:"):
        return "route"
    if key.startswith("join_path:"):
        return "join_path"
    if key.startswith("entity:"):
        return "entity_equivalence"
    if key.startswith("lookup:"):
        return "lookup_key"
    if key.startswith("split:"):
        return "split_column"
    if key.startswith("optimization:"):
        return "dbx_optimization"
    return "derived_expression"


def _resolution_type_for_payload(payload: dict, promote_to_kb: bool) -> str:
    if payload.get("resolution_type"):
        return str(payload["resolution_type"]).strip()
    if promote_to_kb:
        return "governance_patch"
    review_type = str(payload.get("review_type", "")).strip().lower()
    override_key = str(payload.get("override_key", "")).strip()
    status = str(payload.get("status", "")).strip().lower()
    if status == "rejected":
        return "reject_recommendation"
    if review_type == "dbx_optimization":
        return "optimization_advisory"
    if review_type in {"gap", "consistency_finding"} and not override_key:
        return "manual_review_note"
    if not override_key:
        return "manual_review_note"
    return "runtime_override"


def _resolution_type_for_decision(decision: dict) -> str:
    if decision.get("resolution_type"):
        return str(decision["resolution_type"]).strip()
    return _resolution_type_for_payload(decision, bool(decision.get("scope") == "global"))


def _rule_type_for_decision(decision: dict) -> str:
    resolution_type = _resolution_type_for_decision(decision)
    if resolution_type == "unsupported_field":
        return "unsupported_field"
    if resolution_type == "optimization_advisory" or str(decision.get("review_type", "")).strip() == "dbx_optimization":
        return "dbx_optimization"
    override_key = str(decision.get("override_key", "")).strip()
    if override_key:
        return _rule_type_from_override_key(override_key)
    return resolution_type or "review_resolution"


def _patch_from_decision(decision: dict) -> Optional[OverridePatch]:
    override_key = str(decision.get("override_key", "")).strip()
    override_value = str(decision.get("override_value", "")).strip()
    resolution_type = _resolution_type_for_decision(decision)
    if not override_key or not override_value:
        if resolution_type not in {"unsupported_field", "manual_review_note", "reject_recommendation", "governance_patch", "optimization_advisory"}:
            return None
        override_key = f"review:{str(decision.get('review_key', 'manual')).strip()}"
        override_value = str(decision.get("reviewer_notes", "")).strip() or resolution_type
    return OverridePatch(
        key=override_key,
        value=override_value,
        rule_type=_rule_type_for_decision(decision),
        resolution_type=resolution_type,
        scope=decision.get("scope", "file"),
        source="review_decision",
        filename=decision.get("filename", ""),
        review_key=decision.get("review_key", ""),
        status=decision.get("status", "accepted"),
    )
