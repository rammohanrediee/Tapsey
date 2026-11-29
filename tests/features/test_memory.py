from collections.abc import AsyncIterator
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from tal.core.config import settings
from tal.db.base import Base
from tal.db.session import get_db_session
from tal.features.auth.dependencies import get_current_user
from tal.features.auth.entities import User
from tal.features.conversations.entities import Conversation
from tal.main import app


@pytest.mark.asyncio
async def test_memory_requires_review_and_is_user_scoped() -> None:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    async with sessions() as session:
        owner = User(email="memory-owner@example.com")
        stranger = User(email="memory-stranger@example.com")
        session.add_all([owner, stranger])
        await session.flush()
        conversation = Conversation(user_id=owner.id)
        session.add(conversation)
        await session.commit()

    async def db() -> AsyncIterator[AsyncSession]:
        async with sessions() as session:
            yield session

    active_user = owner

    async def current_user() -> User:
        return active_user

    app.dependency_overrides[get_db_session] = db
    app.dependency_overrides[get_current_user] = current_user
    headers = {
        "X-Tal-Chat-Tool-Key": settings.chat_tool_secret.get_secret_value(),
        "X-Tal-User-Id": str(owner.id),
    }
    suggest = "/api/v1/memories/internal/suggestions"
    context_url = f"/api/v1/conversations/{conversation.id}/internal/context"

    def context(client: TestClient) -> dict:
        return client.get(context_url, headers=headers).json()

    try:
        with TestClient(app) as client:
            payload = {
                "conversation_id": str(conversation.id),
                "proposals": [{"text": "I prefer remote backend roles", "category": "preference"}],
            }
            assert client.post(suggest, json=payload).status_code == 404
            assert client.post(suggest, json=payload, headers=headers).status_code == 204
            assert client.post(suggest, json=payload, headers=headers).status_code == 204
            pending = client.get("/api/v1/memories?status=pending").json()
            assert len(pending) == 1
            memory_id = pending[0]["id"]
            assert client.get("/api/v1/memories").json() == []
            assert context(client)["memories"] == []

            active_user = stranger
            assert client.get("/api/v1/memories?status=pending").json() == []
            assert client.post(f"/api/v1/memories/{memory_id}/approve", json={}).status_code == 404
            active_user = owner

            approved = client.post(f"/api/v1/memories/{memory_id}/approve", json={})
            assert approved.status_code == 200
            assert approved.json()["status"] == "approved"
            texts = [item["text"] for item in context(client)["memories"]]
            assert texts == ["I prefer remote backend roles"]
            payload["proposals"] = [
                {
                    "text": "I now prefer hybrid backend roles",
                    "category": "preference",
                    "replaces_id": memory_id,
                }
            ]
            assert client.post(suggest, json=payload, headers=headers).status_code == 204
            replacement_id = client.get("/api/v1/memories?status=pending").json()[0]["id"]
            assert len(context(client)["memories"]) == 1
            replaced = client.post(f"/api/v1/memories/{replacement_id}/approve", json={})
            assert replaced.status_code == 200
            assert client.delete(f"/api/v1/memories/{memory_id}").status_code == 404
            assert [item["id"] for item in client.get("/api/v1/memories").json()] == [
                replacement_id
            ]
            memory_id = replacement_id
            assert (
                client.patch(
                    f"/api/v1/memories/{memory_id}",
                    json={
                        "text": "   ",
                        "category": "preference",
                    },
                ).status_code
                == 422
            )
            edited = client.patch(
                f"/api/v1/memories/{memory_id}",
                json={
                    "text": "I prefer hybrid platform roles",
                    "category": "preference",
                },
            )
            assert edited.status_code == 200
            assert edited.json()["text"] == "I prefer hybrid platform roles"
            assert client.delete(f"/api/v1/memories/{memory_id}").status_code == 204
            assert context(client)["memories"] == []

            payload["proposals"] = [{"text": "My target is a platform role", "category": "goal"}]
            assert client.post(suggest, json=payload, headers=headers).status_code == 204
            pending_id = client.get("/api/v1/memories?status=pending").json()[0]["id"]
            assert client.delete(f"/api/v1/memories/{pending_id}").status_code == 204
            assert client.get("/api/v1/memories?status=pending").json() == []
            assert client.post(suggest, json=payload, headers=headers).status_code == 204
            assert client.get("/api/v1/memories?status=pending").json() == []

            payload["conversation_id"] = str(uuid4())
            payload["proposals"] = [{"text": "I want a remote role", "category": "goal"}]
            assert client.post(suggest, json=payload, headers=headers).status_code == 404
    finally:
        app.dependency_overrides.clear()
        await engine.dispose()
