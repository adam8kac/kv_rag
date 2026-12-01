"""Settings and helpers shared by the UI pages."""

import os
from pathlib import Path

import requests

# Backend: `uvicorn server:app --port 8000` in api/. Override with API_URL (e.g. http://api:8000 in Docker).
API_URL = os.getenv("API_URL", "http://localhost:8000").rstrip("/")
API_TIMEOUT = 300  # seconds; qwen3:4b reasons before answering, which is slow on CPU

PUBLIC = Path(__file__).parent / "public"
LOGO = str(PUBLIC / "logo-light.png")
USER_AVATAR = str(PUBLIC / "user.png")
BOT_AVATAR = str(PUBLIC / "chatbot.png")


def error_detail(e: requests.RequestException) -> str:
    """The API's error message (FastAPI `detail`) if there is one, else the exception text."""
    if e.response is not None:
        try:
            detail = e.response.json().get("detail")
        except ValueError:
            detail = e.response.text
        if detail:
            return str(detail)
    return str(e)
