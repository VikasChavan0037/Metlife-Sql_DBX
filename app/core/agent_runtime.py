"""
Shared runtime for bounded agent calls with deterministic fallback telemetry.
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Any, Dict, Iterable, Optional

from openai import OpenAI

from .contracts import AgentRun, to_dict, utc_timestamp


_PROMPT_ROOT = Path(__file__).resolve().parents[2] / "artifacts" / "agent_prompts"
_MODEL_PRICING_PER_1K = {
    "gpt-4o": {"input": 0.005, "output": 0.015},
    "gpt-4.1": {"input": 0.01, "output": 0.03},
    "gpt-4.1-mini": {"input": 0.002, "output": 0.008},
}


class AgentRuntime:
    def __init__(
        self,
        model: str,
        temperature: float = 0.1,
        enabled: bool = True,
        max_retries: int = 2,
    ):
        api_key = os.getenv("OPENAI_API_KEY")
        self.model = model
        self.temperature = temperature
        self.enabled = bool(enabled)
        self.max_retries = max(1, int(max_retries))
        self.client = OpenAI(api_key=api_key) if self.enabled and api_key else None

    def run_json(
        self,
        agent_name: str,
        prompt_version: str,
        system_prompt: str,
        user_payload: Dict[str, Any],
        input_artifact_refs: Optional[list[str]] = None,
        response_keys: Optional[Iterable[str]] = None,
    ) -> tuple[Optional[Dict[str, Any]], Dict[str, Any]]:
        started_at = utc_timestamp()
        started_clock = time.perf_counter()
        refs = input_artifact_refs or []
        if not self.enabled:
            return None, to_dict(AgentRun(
                agent_name=agent_name,
                prompt_version=prompt_version,
                model=self.model,
                enabled=False,
                status="disabled",
                started_at=started_at,
                finished_at=started_at,
                attempt_count=0,
                input_artifact_refs=refs,
                notes="Agent is disabled by configuration.",
            ))
        if self.client is None:
            return None, to_dict(AgentRun(
                agent_name=agent_name,
                prompt_version=prompt_version,
                model=self.model,
                enabled=True,
                status="unavailable",
                started_at=started_at,
                finished_at=utc_timestamp(),
                attempt_count=0,
                input_artifact_refs=refs,
                notes="OPENAI_API_KEY is not configured.",
            ))

        prompt_text = self._load_prompt(agent_name, prompt_version, system_prompt)
        last_error = ""
        last_usage = {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}
        for attempt in range(1, self.max_retries + 1):
            try:
                response = self.client.chat.completions.create(
                    model=self.model,
                    temperature=self.temperature,
                    messages=[
                        {"role": "system", "content": prompt_text},
                        {"role": "user", "content": json.dumps(user_payload)},
                    ],
                    response_format={"type": "json_object"},
                )
                content = response.choices[0].message.content or "{}"
                payload = json.loads(content)
                self._validate_payload(payload, response_keys)
                usage = {
                    "prompt_tokens": getattr(response.usage, "prompt_tokens", 0) or 0,
                    "completion_tokens": getattr(response.usage, "completion_tokens", 0) or 0,
                    "total_tokens": getattr(response.usage, "total_tokens", 0) or 0,
                }
                finished_at = utc_timestamp()
                run = AgentRun(
                    agent_name=agent_name,
                    prompt_version=prompt_version,
                    model=self.model,
                    enabled=True,
                    status="success",
                    started_at=started_at,
                    finished_at=finished_at,
                    duration_ms=int((time.perf_counter() - started_clock) * 1000),
                    attempt_count=attempt,
                    token_usage=usage,
                    cost_estimate=_estimate_cost(self.model, usage),
                    input_artifact_refs=refs,
                    output_count=_output_count(payload),
                )
                return payload, to_dict(run)
            except Exception as exc:
                last_error = str(exc)
                if "insufficient_quota" in last_error.lower():
                    break
                last_usage = last_usage or {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}

        return None, to_dict(AgentRun(
            agent_name=agent_name,
            prompt_version=prompt_version,
            model=self.model,
            enabled=True,
            status="failed",
            started_at=started_at,
            finished_at=utc_timestamp(),
            duration_ms=int((time.perf_counter() - started_clock) * 1000),
            attempt_count=self.max_retries,
            token_usage=last_usage,
            cost_estimate=_estimate_cost(self.model, last_usage),
            input_artifact_refs=refs,
            notes=last_error,
        ))

    def _load_prompt(self, agent_name: str, prompt_version: str, fallback_prompt: str) -> str:
        prompt_path = _PROMPT_ROOT / agent_name / f"{prompt_version}.md"
        if prompt_path.exists():
            try:
                return prompt_path.read_text(encoding="utf-8").strip() or fallback_prompt
            except Exception:
                return fallback_prompt
        return fallback_prompt

    def _validate_payload(self, payload: Dict[str, Any], response_keys: Optional[Iterable[str]]) -> None:
        if not isinstance(payload, dict):
            raise ValueError("Agent response is not a JSON object.")
        required = [str(key).strip() for key in (response_keys or []) if str(key).strip()]
        missing = [key for key in required if key not in payload]
        if missing:
            raise ValueError(f"Agent response missing required keys: {', '.join(missing)}")


def _output_count(payload: Dict[str, Any]) -> int:
    if isinstance(payload, dict):
        for key in ("recommendations", "findings", "items"):
            if isinstance(payload.get(key), list):
                return len(payload[key])
    return 0


def _estimate_cost(model: str, usage: Dict[str, int]) -> Optional[float]:
    pricing = _MODEL_PRICING_PER_1K.get((model or "").strip().lower())
    if not pricing:
        return None
    prompt_tokens = float(usage.get("prompt_tokens", 0) or 0)
    completion_tokens = float(usage.get("completion_tokens", 0) or 0)
    return round(
        (prompt_tokens / 1000.0) * pricing["input"] +
        (completion_tokens / 1000.0) * pricing["output"],
        6,
    )
