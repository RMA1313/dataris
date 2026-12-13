"""Run the API locally on loopback."""

import uvicorn

from .config import ApplicationSettings

uvicorn.run(
    "dataris_api.main:app",
    host="127.0.0.1",
    port=ApplicationSettings.from_environment().api_port,
    access_log=False,
)
