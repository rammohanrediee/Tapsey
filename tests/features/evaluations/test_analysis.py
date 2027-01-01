from uuid import uuid4

from tal.features.evaluations.analysis import analyze_job
from tal.features.matching.jev import JEV_EVALUATION_POLICY_VERSION
from tal.features.resumes.entities import ResumeEvidence
from tal.features.resumes.models import EvidenceStatus, EvidenceType


def _python_evidence() -> ResumeEvidence:
    return ResumeEvidence(
        id=uuid4(),
        resume_id=uuid4(),
        source_block_id=uuid4(),
        evidence_type=EvidenceType.SKILL,
        status=EvidenceStatus.CONFIRMED,
        extracted_text="Python",
        source_text="Built Python APIs for clients",
        confidence=0.9,
        canonical_skill_key="python",
        canonical_skill_name="Python",
    )


def test_analyze_job_keeps_taxonomy_coverage_without_jev() -> None:
    report, score = analyze_job(
        title="Python Engineer",
        description="We need a Python engineer who builds Python services and APIs " * 3,
        source="pasted",
        evidence=[_python_evidence()],
    )
    assert score == 100
    assert report["policy_version"] == "job-evaluation-v1"
    requirements = report["requirements"]
    assert isinstance(requirements, list)
    assert requirements[0]["state"] == "direct"
    assert requirements[0]["source_quote"] == "Built Python APIs for clients"


def test_analyze_job_uses_jev_scores_and_keeps_citations_for_supported_skills() -> None:
    report, score = analyze_job(
        title="Python Engineer",
        description="We need a Python engineer who builds Python services and APIs " * 3,
        source="pasted",
        evidence=[_python_evidence()],
        jev_normalized_scores={"Python": 0.9},
    )
    assert score == 90
    assert report["policy_version"] == JEV_EVALUATION_POLICY_VERSION
    requirements = report["requirements"]
    assert isinstance(requirements, list)
    assert requirements[0]["state"] == "direct"
    assert requirements[0]["source_quote"] == "Built Python APIs for clients"


def test_analyze_job_does_not_cite_evidence_when_jev_score_is_weak() -> None:
    report, score = analyze_job(
        title="Python Engineer",
        description="We need a Python engineer who builds Python services and APIs " * 3,
        source="pasted",
        evidence=[_python_evidence()],
        jev_normalized_scores={"Python": 0.2},
    )
    assert score == 20
    requirements = report["requirements"]
    assert isinstance(requirements, list)
    assert requirements[0]["state"] == "unverified"
    assert requirements[0]["source_quote"] is None
    assert requirements[0]["evidence_id"] is None
