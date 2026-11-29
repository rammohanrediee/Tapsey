from fastapi import APIRouter

from tal.api.routes import health
from tal.features.applications import router as applications
from tal.features.auth import router as auth
from tal.features.conversations import router as conversations
from tal.features.evaluations import router as evaluations
from tal.features.jobs import router as jobs
from tal.features.memory import router as memory
from tal.features.resumes import router as resumes
from tal.features.resumes import tal_cv_router

api_router = APIRouter()
api_router.include_router(health.router, tags=["health"])
api_router.include_router(applications.router, tags=["applications"])
api_router.include_router(auth.router,tags=["auth"])
api_router.include_router(conversations.router, tags=["conversations"])
api_router.include_router(jobs.router)
api_router.include_router(memory.router, tags=["memories"])
api_router.include_router(resumes.router, tags=["resumes"])
api_router.include_router(tal_cv_router.router, tags=["Tapsey CVs"])
api_router.include_router(evaluations.router, tags=["evaluations"])
