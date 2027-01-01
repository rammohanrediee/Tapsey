"""Versioned job reports and on-demand optimization of a saved Tapsey CV."""

import re
from collections.abc import Mapping, Sequence

from tal.features.matching.jev import (
    JEV_EVALUATION_POLICY_VERSION,
    MATCHED_NORMALIZED_THRESHOLD,
)
from tal.features.resumes.entities import ResumeEvidence
from tal.features.resumes.tal_cv import TalCV
from tal.features.skills.taxonomy import SKILLS_V1_ENTRIES

POLICY_VERSION = "job-evaluation-v1"
ARCHETYPES = (
    ("LLMOps", ("llmops", "model serving", "model deployment")),
    ("Agentic", ("agentic", "ai agent", "multi-agent")),
    ("PM", ("product manager", "product management")),
    ("SA", ("solutions architect", "solution architect")),
    ("FDE", ("forward deployed", "field engineer")),
    ("Transformation", ("transformation", "change management")),
)


def _find_term(text: str, term: str) -> re.Match[str] | None:
    return re.search(r"(?<![\w#+./-])" + re.escape(term) + r"(?![\w#+./-])", text, re.I)


def _job_quote(text: str, terms: tuple[str, ...]) -> str | None:
    for term in terms:
        found = _find_term(text, term)
        if found:
            return text[max(0, found.start() - 50) : min(len(text), found.end() + 50)].strip()
    return None


def analyze_job(
    *,
    title: str,
    description: str,
    source: str,
    evidence: Sequence[ResumeEvidence],
    jev_normalized_scores: Mapping[str, float] | None = None,
) -> tuple[dict[str, object], int | None]:
    archetype = "Other"
    for text in (title, description):
        for label, terms in ARCHETYPES:
            if any(_find_term(text, term) for term in terms):
                archetype = label
                break
        if archetype != "Other":
            break
    requirements: list[dict[str, object]] = []
    reviewed = [item for item in evidence if item.status.value in {"confirmed", "corrected"}]
    for skill in SKILLS_V1_ENTRIES:
        skill_terms = (skill.name, *skill.aliases)
        if not any(_find_term(description, term) for term in skill_terms):
            continue
        match = next(
            (
                item
                for item in reviewed
                if item.canonical_skill_key == skill.key
                or any(_find_term(item.source_text, term) for term in skill_terms)
            ),
            None,
        )
        jev_score = None if jev_normalized_scores is None else jev_normalized_scores.get(skill.name)
        supported = match is not None and (
            jev_score is None or jev_score >= MATCHED_NORMALIZED_THRESHOLD
        )
        requirements.append(
            {
                "requirement": skill.name,
                "job_quote": _job_quote(description, skill_terms),
                "state": "direct" if supported else "unverified",
                "evidence_id": str(match.id) if supported and match else None,
                "source_quote": match.source_text if supported and match else None,
            }
        )
    if jev_normalized_scores is not None and requirements:
        scored = [
            jev_normalized_scores[str(item["requirement"])]
            for item in requirements
            if str(item["requirement"]) in jev_normalized_scores
        ]
        score = round(100 * (sum(scored) / len(scored))) if scored else None
        policy_version = JEV_EVALUATION_POLICY_VERSION
        score_basis = (
            "Jev ratings of recognized job skills against reviewed résumé evidence, "
            "combined in application code"
        )
    else:
        matched = sum(item["state"] == "direct" for item in requirements)
        score = round(100 * matched / len(requirements)) if requirements else None
        policy_version = POLICY_VERSION
        score_basis = "Coverage of recognized job skills by reviewed résumé evidence"
    report: dict[str, object] = {
        "policy_version": policy_version,
        "archetype": archetype,
        "score": score,
        "score_basis": score_basis,
        "requirements": requirements,
        "unknowns": [
            "Eligibility and requirements outside the recognized skill taxonomy need review"
        ],
        "legitimacy": {
            "source": source,
            "signal": (
                "Page fetched over public HTTPS" if source == "url" else "User-provided description"
            ),
            "verified_employer": False,
        },
    }
    return report, score


def build_optimized_draft(title: str, report: dict[str, object], cv: TalCV) -> dict[str, object]:
    """Prioritize cited proof, then retain the user's complete original CV text."""
    raw_requirements = report.get("requirements")
    requirements = raw_requirements if isinstance(raw_requirements, list) else []
    matched_ids = {
        item.get("evidence_id")
        for item in requirements
        if isinstance(item, dict) and item.get("state") == "direct"
    }
    raw_evidence = cv.content.get("reviewed_evidence")
    evidence = raw_evidence if isinstance(raw_evidence, list) else []
    selected = [
        item for item in evidence if isinstance(item, dict) and item.get("id") in matched_ids
    ]
    raw_blocks = cv.content.get("source_blocks")
    original = raw_blocks if isinstance(raw_blocks, list) else []
    sections: list[dict[str, object]] = []
    if original and isinstance(original[0], dict):
        sections.append({"type": "Résumé header", "text": original[0].get("text", "")})
    sections.extend(
        {
            "evidence_id": item["id"],
            "type": "Relevant evidence",
            "text": item["source_quote"],
            "source_quote": item["source_quote"],
        }
        for item in selected
    )
    sections.extend(
        {"type": "Original résumé", "text": block.get("text", "")}
        for block in original[1:]
        if isinstance(block, dict)
    )
    return {
        "policy_version": POLICY_VERSION,
        "tal_cv_id": str(cv.id),
        "tal_cv_version": cv.version,
        "title": title,
        "sections": sections,
        "diff": (
            "Reviewed, job-relevant excerpts appear after the original header. "
            "The complete source résumé text follows unchanged."
        ),
    }
