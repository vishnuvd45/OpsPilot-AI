"""Multi-report correlation engine — Phase 3.

Detects related failures across multiple investigations by analysing
temporal proximity, shared infrastructure (job names, environments,
workflows), common failure categories, and error-message similarity.

The correlator groups related investigations into *correlation clusters*
and annotates each with a summary explaining the likely relationship.

Storage: in-memory with optional JSON persistence (consistent with the
file-backed pattern used by HistoryStore and FeedbackStore).
"""

from __future__ import annotations

import json
import logging
import re
import uuid
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional

from pydantic import BaseModel, Field

from app.models.schemas import FailureCategory, InvestigationResult, Severity

logger = logging.getLogger(__name__)

DEFAULT_CORRELATION_PATH = Path("data/correlations.json")

# Thresholds
TEMPORAL_WINDOW_MINUTES = 60  # failures within this window may be related
MIN_SIMILARITY_SCORE = 0.4   # minimum score to consider two investigations correlated


class CorrelationLink(BaseModel):
    """A link between two investigations in a correlation cluster."""

    source_id: str
    target_id: str
    score: float = Field(ge=0.0, le=1.0, description="Correlation strength 0–1")
    reasons: list[str] = Field(default_factory=list)


class CorrelationCluster(BaseModel):
    """A group of related investigations."""

    cluster_id: str
    investigation_ids: list[str] = Field(default_factory=list)
    links: list[CorrelationLink] = Field(default_factory=list)
    failure_categories: list[str] = Field(default_factory=list)
    environments: list[str] = Field(default_factory=list)
    max_severity: str = "UNASSESSED"
    summary: str = ""
    created_at: Optional[datetime] = None


class CorrelationEngine:
    """Finds and manages correlations between investigations."""

    def __init__(self, path: Optional[Path] = None):
        self._path = path or DEFAULT_CORRELATION_PATH
        self._clusters: list[dict] = []
        self._load()

    def _load(self) -> None:
        if self._path.exists():
            try:
                with open(self._path, encoding="utf-8") as f:
                    data = json.load(f)
                self._clusters = data if isinstance(data, list) else []
            except (json.JSONDecodeError, OSError):
                logger.warning("Could not load correlations from %s — starting fresh", self._path)
                self._clusters = []
        else:
            self._clusters = []

    def _save(self) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        with open(self._path, "w", encoding="utf-8") as f:
            json.dump(self._clusters, f, indent=2, default=str)

    # ------------------------------------------------------------------
    # Scoring helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _temporal_score(ts1: Optional[datetime], ts2: Optional[datetime]) -> float:
        """Score based on how close in time two investigations are.

        Returns 1.0 for simultaneous, 0.0 for > TEMPORAL_WINDOW_MINUTES apart.
        """
        if ts1 is None or ts2 is None:
            return 0.0
        delta = abs((ts1 - ts2).total_seconds())
        window = TEMPORAL_WINDOW_MINUTES * 60
        if delta >= window:
            return 0.0
        return round(1.0 - (delta / window), 3)

    @staticmethod
    def _category_score(cat1: FailureCategory, cat2: FailureCategory) -> float:
        """Score for matching failure categories."""
        if cat1 == cat2:
            return 0.3
        # Related categories score lower
        related_groups = [
            {FailureCategory.SFTP_CONNECTION_FAILURE, FailureCategory.DNS_RESOLUTION_FAILURE},
            {FailureCategory.MISSING_INPUT_FILE, FailureCategory.PERMISSION_DENIED},
        ]
        for group in related_groups:
            if cat1 in group and cat2 in group:
                return 0.15
        return 0.0

    @staticmethod
    def _infrastructure_score(inv1: dict, inv2: dict) -> tuple[float, list[str]]:
        """Score based on shared infrastructure signals."""
        score = 0.0
        reasons: list[str] = []

        # Same environment
        env1 = inv1.get("environment")
        env2 = inv2.get("environment")
        if env1 and env2 and env1 == env2:
            score += 0.15
            reasons.append(f"same environment ({env1})")

        # Same or related job name
        job1 = inv1.get("job_name", "") or ""
        job2 = inv2.get("job_name", "") or ""
        if job1 and job2:
            if job1 == job2:
                score += 0.3
                reasons.append(f"same job ({job1})")
            elif _common_prefix(job1, job2):
                score += 0.15
                reasons.append("related job names")

        # Same workflow
        wf1 = inv1.get("workflow_name", "") or ""
        wf2 = inv2.get("workflow_name", "") or ""
        if wf1 and wf2 and wf1 == wf2:
            score += 0.15
            reasons.append(f"same workflow ({wf1})")

        return score, reasons

    @staticmethod
    def _error_text_similarity(errors1: list[str], errors2: list[str]) -> float:
        """Simple token-overlap similarity between error messages."""
        if not errors1 or not errors2:
            return 0.0
        tokens1 = _tokenize_errors(errors1)
        tokens2 = _tokenize_errors(errors2)
        if not tokens1 or not tokens2:
            return 0.0
        overlap = tokens1 & tokens2
        union = tokens1 | tokens2
        jaccard = len(overlap) / len(union) if union else 0.0
        return round(jaccard * 0.2, 3)  # max contribution: 0.2

    # ------------------------------------------------------------------
    # Core correlation
    # ------------------------------------------------------------------

    def score_pair(self, inv1: dict, inv2: dict) -> CorrelationLink:
        """Score the correlation between two investigations.

        Returns a CorrelationLink with the total score and reasons.
        """
        reasons: list[str] = []

        # Temporal
        ts1 = _parse_dt(inv1.get("created_at"))
        ts2 = _parse_dt(inv2.get("created_at"))
        t_score = self._temporal_score(ts1, ts2)
        if t_score > 0:
            reasons.append(f"temporal proximity ({t_score:.2f})")

        # Category
        cat1 = _parse_category(inv1.get("failure_category"))
        cat2 = _parse_category(inv2.get("failure_category"))
        c_score = self._category_score(cat1, cat2)
        if c_score > 0:
            reasons.append(f"{'same' if cat1 == cat2 else 'related'} failure category")

        # Infrastructure
        i_score, i_reasons = self._infrastructure_score(inv1, inv2)
        reasons.extend(i_reasons)

        # Error text similarity
        errors1 = inv1.get("errors", [])
        errors2 = inv2.get("errors", [])
        e_score = self._error_text_similarity(errors1, errors2)
        if e_score > 0:
            reasons.append("similar error messages")

        total = min(round(t_score + c_score + i_score + e_score, 3), 1.0)

        return CorrelationLink(
            source_id=inv1.get("investigation_id", ""),
            target_id=inv2.get("investigation_id", ""),
            score=total,
            reasons=reasons,
        )

    def correlate(self, investigations: list[dict]) -> list[CorrelationCluster]:
        """Find correlation clusters among a list of investigation dicts.

        Uses single-linkage clustering: if A is correlated with B and B
        with C, they all end up in one cluster.
        """
        if len(investigations) < 2:
            return []

        # Score every pair
        links: list[CorrelationLink] = []
        for i in range(len(investigations)):
            for j in range(i + 1, len(investigations)):
                link = self.score_pair(investigations[i], investigations[j])
                if link.score >= MIN_SIMILARITY_SCORE:
                    links.append(link)

        if not links:
            return []

        # Build adjacency for single-linkage clustering
        adj: dict[str, set[str]] = defaultdict(set)
        for link in links:
            adj[link.source_id].add(link.target_id)
            adj[link.target_id].add(link.source_id)

        # BFS to find connected components
        visited: set[str] = set()
        clusters: list[CorrelationCluster] = []

        inv_lookup = {inv.get("investigation_id", ""): inv for inv in investigations}

        for inv_id in adj:
            if inv_id in visited:
                continue
            # BFS
            component: list[str] = []
            queue = [inv_id]
            while queue:
                current = queue.pop(0)
                if current in visited:
                    continue
                visited.add(current)
                component.append(current)
                for neighbour in adj[current]:
                    if neighbour not in visited:
                        queue.append(neighbour)

            if len(component) < 2:
                continue

            # Gather cluster metadata
            cluster_links = [
                lk for lk in links
                if lk.source_id in component and lk.target_id in component
            ]
            categories = list({
                inv_lookup[cid].get("failure_category", "UNKNOWN")
                for cid in component if cid in inv_lookup
            })
            environments = list({
                inv_lookup[cid].get("environment", "")
                for cid in component if cid in inv_lookup and inv_lookup[cid].get("environment")
            })

            max_sev = _highest_severity([
                inv_lookup[cid].get("severity", "UNASSESSED")
                for cid in component if cid in inv_lookup
            ])

            summary = _build_cluster_summary(component, categories, environments, cluster_links, inv_lookup)

            cluster = CorrelationCluster(
                cluster_id=f"COR-{uuid.uuid4().hex[:8]}",
                investigation_ids=sorted(component),
                links=cluster_links,
                failure_categories=categories,
                environments=environments,
                max_severity=max_sev,
                summary=summary,
                created_at=datetime.now(timezone.utc),
            )
            clusters.append(cluster)

        # Persist
        for c in clusters:
            self._clusters.append(c.model_dump(mode="json"))
        if clusters:
            self._save()

        return clusters

    def get_clusters(self) -> list[dict]:
        """Return all stored correlation clusters."""
        return list(self._clusters)

    def get_cluster(self, cluster_id: str) -> Optional[dict]:
        """Return a single cluster by ID."""
        for c in self._clusters:
            if c.get("cluster_id") == cluster_id:
                return c
        return None

    def count(self) -> int:
        return len(self._clusters)

    def clear(self) -> None:
        self._clusters = []
        self._save()


# ------------------------------------------------------------------
# Module-level helpers
# ------------------------------------------------------------------

_SEVERITY_ORDER = ["CRITICAL", "HIGH", "MEDIUM", "LOW", "INFORMATIONAL", "UNASSESSED"]


def _highest_severity(severities: list[str]) -> str:
    """Return the highest severity from a list."""
    for level in _SEVERITY_ORDER:
        if level in severities:
            return level
    return "UNASSESSED"


def _common_prefix(a: str, b: str) -> str:
    """Return the common prefix of two strings, split at underscores/hyphens."""
    parts_a = re.split(r"[_\-.]", a)
    parts_b = re.split(r"[_\-.]", b)
    common = []
    for pa, pb in zip(parts_a, parts_b):
        if pa.lower() == pb.lower():
            common.append(pa)
        else:
            break
    # Need at least one meaningful shared token
    return "_".join(common) if common else ""


def _tokenize_errors(errors: list[str]) -> set[str]:
    """Extract meaningful tokens from error messages."""
    tokens: set[str] = set()
    for err in errors:
        # Remove timestamps, numbers, paths — keep words
        words = re.findall(r"[a-zA-Z]{3,}", err.lower())
        tokens.update(words)
    return tokens


def _parse_dt(val: Optional[str | datetime]) -> Optional[datetime]:
    if val is None:
        return None
    if isinstance(val, datetime):
        return val
    try:
        return datetime.fromisoformat(val)
    except (ValueError, TypeError):
        return None


def _parse_category(val: Optional[str]) -> FailureCategory:
    if val is None:
        return FailureCategory.UNKNOWN
    try:
        return FailureCategory(val)
    except ValueError:
        return FailureCategory.UNKNOWN


def _build_cluster_summary(
    component: list[str],
    categories: list[str],
    environments: list[str],
    links: list[CorrelationLink],
    inv_lookup: dict[str, dict],
) -> str:
    """Build a human-readable summary for a correlation cluster."""
    n = len(component)
    cat_str = ", ".join(categories) if categories else "mixed"
    env_str = ", ".join(environments) if environments else "unknown"

    # Collect unique reasons across all links
    all_reasons: set[str] = set()
    for lk in links:
        for r in lk.reasons:
            # Strip numeric scores from reason text
            clean = re.sub(r"\s*\(\d+\.\d+\)", "", r)
            all_reasons.add(clean)

    reason_str = "; ".join(sorted(all_reasons)) if all_reasons else "proximity"
    avg_score = sum(lk.score for lk in links) / len(links) if links else 0

    return (
        f"{n} related investigations detected in environment(s) {env_str}. "
        f"Failure categories: {cat_str}. "
        f"Correlation signals: {reason_str}. "
        f"Average correlation strength: {avg_score:.2f}."
    )
