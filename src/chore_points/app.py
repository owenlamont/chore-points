from typing import Literal

from fastapi import FastAPI
from pydantic import BaseModel


class Health(BaseModel, frozen=True, extra="forbid"):
    status: Literal["ok"]


app = FastAPI(title="Chore Points", docs_url=None, redoc_url=None)


@app.get("/api/health")
def health() -> Health:
    """Report that the API is reachable.

    Returns:
        An `ok` status whenever the Worker is serving requests.
    """
    return Health(status="ok")
