"""Vercel entrypoint: the FastAPI app (API + built React frontend in public/).

Local: uvicorn app:app --reload --port 8000   (and `npm run dev` in web/ for the UI)
"""

from dotenv import load_dotenv

load_dotenv()

from agentwriter.server import app  # noqa: E402

__all__ = ["app"]
