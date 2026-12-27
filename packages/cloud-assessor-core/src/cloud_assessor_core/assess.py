"""Build an Assessment from normalised resources: evaluate, score, summarise. The one entry point editions call."""

from __future__ import annotations

import uuid
from collections import Counter
from datetime import UTC, datetime
from typing import Any

from cloud_assessor_core import __version__
from cloud_assessor_core.catalog.loader import Scoring
from cloud_assessor_core.evaluate.engine import evaluate, unknown_by_design
from cloud_assessor_core.model import Assessment, AssessmentScope, Catalog, CostEvidence, Resource, Summary
from cloud_assessor_core.score import score

# The catalog and the evaluators word their reasons for an uploaded export. The appliance reads the scope itself, so the
# same facts are reworded here, in the one place both editions pass through. First match wins per phrase, longest first.
_LIVE_WORDING = (
    ("; export them separately to assess", "; the appliance does not read them"),
    (
        "Budgets are not in the Resource Graph resources table unless exported from their own table.",
        "Budgets live in Cost Management, and this run has no data from it.",
    ),
    (
        "Cost data is not in a Resource Graph export; it lives in Cost Management.",
        "Cost data lives in Cost Management, and this run has no data from it.",
    ),
    ("An export shows configuration", "Resource data shows configuration"),
    ("are not exported here", "are not read here"),
    ("and are not exported", "and this run has no data for them"),
    ("in a Resource Graph export", "in the Resource Graph data"),
    ("from this export", "from the resource data"),
    ("in the export", "in the resource data"),
)


def _live(text: str) -> str:
    for export_words, live_words in _LIVE_WORDING:
        text = text.replace(export_words, live_words)
    return text


def assess(
    resources: list[Resource],
    catalog: Catalog,
    scoring: Scoring,
    *,
    source_format: str,
    file_name: str | None = None,
    ingestion_warnings: list[str] | None = None,
    weights: dict[str, dict[str, Any]] | None = None,
    assessment_id: str | None = None,
    now: datetime | None = None,
    evidence: CostEvidence | None = None,
    edition: str | None = None,
    scope: AssessmentScope | None = None,
) -> Assessment:
    findings = evaluate(resources, catalog, evidence=evidence)
    cards = score(findings, scoring, weights)
    states = Counter(f.state for f in findings)
    results = Counter(f.result for f in findings if f.result)
    summary = Summary(
        resourceCount=len(resources),
        byType=dict(sorted(Counter(r.type for r in resources).items())),
        criteriaCount=len(catalog.criteria),
        findingsCount=len(findings),
        observed=states.get("observed", 0),
        **{"pass": results.get("pass", 0), "fail": results.get("fail", 0)},
        unknown=states.get("unknown", 0),
        notApplicable=states.get("not-applicable", 0),
    )
    panel = unknown_by_design(catalog, findings)
    if edition == "appliance":
        findings = [f.model_copy(update={"reason": _live(f.reason)}) for f in findings]
        panel = [u.model_copy(update={"reason": _live(u.reason)}) for u in panel]
    return Assessment(
        id=assessment_id or str(uuid.uuid4()),
        created_at=now or datetime.now(UTC),
        catalog_version=catalog.version,
        core_version=__version__,
        source_format=source_format,  # type: ignore[arg-type]
        file_name=file_name,
        summary=summary,
        scorecards=cards,
        findings=findings,
        unknown_by_design=panel,
        ingestion_warnings=list(ingestion_warnings or []),
        edition=edition,
        scope=scope,
    )
