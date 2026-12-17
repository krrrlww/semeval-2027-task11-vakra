"""Expose only the selected IBM router, preserving its OpenAPI operation IDs."""
from fastapi import FastAPI
from beer_factory import app as router

app = FastAPI()
app.include_router(router)
