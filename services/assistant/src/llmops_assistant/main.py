"""Assistant service entry point."""

from __future__ import annotations

import uvicorn

from llmops_assistant.app import create_app
from llmops_assistant.config import get_settings

app = create_app()


def run() -> None:
    """Run the development ASGI server."""

    settings = get_settings()
    uvicorn.run(
        "llmops_assistant.main:app",
        host=settings.bind_host,
        port=settings.bind_port,
        reload=False,
        log_level="info",
    )


if __name__ == "__main__":
    run()
