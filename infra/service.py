"""Expose only the selected IBM router, preserving its OpenAPI operation IDs."""

from beer_factory import app as router
from fastapi import FastAPI

app = FastAPI()
app.include_router(router)
