from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from pydantic import SecretStr

from tal.features.matching.jev import (
    JEV_FIT_POLICY_VERSION,
    JevError,
    JevRequirementScore,
    fit_from_jev_scores,
    parse_requirement_scores,
    score_requirements,
)


def test_parse_requirement_scores_normalizes_jev_answers() -> None:
    scores = parse_requirement_scores(
        {
            "answers": {
                "req_0": {"type": "score", "score": 3.0, "confidence": 0.9},
                "req_1": {"type": "score", "score": 1.5, "confidence": 0.4},
            }
        },
        ("Python", "FastAPI"),
    )
    assert scores[0].normalized == 1.0
    assert scores[1].normalized == 0.5


def test_parse_requirement_scores_rejects_invalid_answers() -> None:
    with pytest.raises(JevError, match="invalid score"):
        parse_requirement_scores(
            {"answers": {"req_0": {"type": "noul", "noul": 0.9}}},
            ("Python",),
        )


def test_fit_from_jev_scores_combines_normalized_ratings() -> None:
    result = fit_from_jev_scores(
        (
            JevRequirementScore("Python", 3.0, 1.0, 1.0),
            JevRequirementScore("FastAPI", 1.5, 0.4, 0.5),
        ),
        validation_status="ok",
    )
    assert result.matching_policy_version == JEV_FIT_POLICY_VERSION
    assert result.fit_score == 3.8
    assert result.matched_skills == ("Python",)
    assert result.jd_skills_missing_from_resume == ("FastAPI",)


@pytest.mark.asyncio
async def test_score_requirements_skips_when_typesafe_key_is_missing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "tal.features.matching.jev.get_settings",
        lambda: SimpleNamespace(typesafe_api_key=None, typesafe_model="jev-latest"),
    )
    result = await score_requirements(
        title="Python Engineer",
        description="Python FastAPI",
        evidence_quotes=("Built Python APIs",),
        requirements=("Python",),
    )
    assert result is None


@pytest.mark.asyncio
async def test_score_requirements_skips_placeholder_typesafe_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "tal.features.matching.jev.get_settings",
        lambda: SimpleNamespace(
            typesafe_api_key=SecretStr("replace-with-your-typesafe-api-key"),
            typesafe_model="jev-latest",
        ),
    )
    result = await score_requirements(
        title="Python Engineer",
        description="Python FastAPI",
        evidence_quotes=("Built Python APIs",),
        requirements=("Python",),
    )
    assert result is None


@pytest.mark.asyncio
async def test_score_requirements_posts_typed_score_questions(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, object] = {}

    def fake_post(api_key: str, payload: dict[str, object]) -> dict[str, object]:
        captured["api_key"] = api_key
        captured["payload"] = payload
        return {
            "answers": {
                "req_0": {"type": "score", "score": 2.4, "confidence": 0.8},
            }
        }

    monkeypatch.setattr(
        "tal.features.matching.jev.get_settings",
        lambda: SimpleNamespace(
            typesafe_api_key=SecretStr("test-typesafe-key"),
            typesafe_model="jev-latest",
        ),
    )
    monkeypatch.setattr("tal.features.matching.jev._post_systemone", fake_post)

    result = await score_requirements(
        title="Python Engineer",
        description="Need a Python engineer",
        evidence_quotes=("Built Python APIs for clients",),
        requirements=("Python",),
    )

    assert result is not None
    assert result[0].requirement == "Python"
    assert result[0].normalized == pytest.approx(0.8)
    payload = captured["payload"]
    assert isinstance(payload, dict)
    assert payload["model"] == "jev-latest"
    questions = payload["questions"]
    assert isinstance(questions, dict)
    assert questions["req_0"]["type"] == "score"
    state = payload["state"]
    assert isinstance(state, dict)
    assert state["reviewed_resume_evidence"] == ["Built Python APIs for clients"]
    assert captured["api_key"] == "test-typesafe-key"


@pytest.mark.asyncio
async def test_score_requirements_falls_back_on_invalid_model_output(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "tal.features.matching.jev.get_settings",
        lambda: SimpleNamespace(
            typesafe_api_key=SecretStr("test-typesafe-key"),
            typesafe_model="jev-latest",
        ),
    )
    monkeypatch.setattr(
        "tal.features.matching.jev._post_systemone",
        Mock(return_value={"answers": {"req_0": {"type": "choice", "choice": "yes"}}}),
    )
    result = await score_requirements(
        title="Python Engineer",
        description="Need a Python engineer",
        evidence_quotes=("Built Python APIs for clients",),
        requirements=("Python",),
    )
    assert result is None
