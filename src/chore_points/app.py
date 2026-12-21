from typing import Literal

from fastapi import FastAPI
from pydantic import BaseModel, ConfigDict


class Health(BaseModel):
    model_config = ConfigDict(frozen=True)

    status: Literal["ok"]


app = FastAPI(title="Chore Points", docs_url=None, redoc_url=None)


@app.get("/api/health")
async def health() -> Health:
    """Report that the API is reachable.

    Returns:
        An `ok` status whenever the Worker is serving requests.
    """
    return Health(status="ok")
