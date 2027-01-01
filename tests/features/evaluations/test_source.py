import socket
from uuid import uuid4

import pytest
from pydantic import ValidationError

from tal.features.evaluations.schemas import EvaluationCreate
from tal.features.evaluations.source import _fetch


def test_evaluation_create_rejects_http_job_url() -> None:
    with pytest.raises(ValidationError, match="HTTPS"):
        EvaluationCreate(
            resume_id=uuid4(),
            title="Engineer",
            company_name="Acme",
            job_url="http://jobs.example.com/role",
        )


@pytest.mark.parametrize(
    "url",
    [
        "http://example.com/job",
        "https://127.0.0.1/job",
        "https://example.com:8443/job",
        "https://user:password@example.com/job",
    ],
)
def test_url_rejects_unsafe_targets(url: str) -> None:
    with pytest.raises(ValueError):
        _fetch(url)


def test_url_rejects_private_dns_before_connection(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda *args, **kwargs: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("10.0.0.1", 443))],
    )
    with pytest.raises(ValueError, match="public address"):
        _fetch("https://jobs.example.com/role")
