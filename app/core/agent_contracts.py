"""
Compatibility layer for agent-specific contracts.

The canonical definitions still live in contracts.py, but agent modules can
import from here to keep the agent surface isolated from the broader workflow
contracts.
"""
from __future__ import annotations

from .contracts import (
    AgentRun,
    CriticFinding,
    DbxOptimizationFinding,
    FragmentRewriteResult,
    MappingRecommendation,
    PatternRecommendation,
    TriageRecommendation,
)

__all__ = [
    "AgentRun",
    "CriticFinding",
    "DbxOptimizationFinding",
    "FragmentRewriteResult",
    "MappingRecommendation",
    "PatternRecommendation",
    "TriageRecommendation",
]
