"""Control-plane process entry point."""

import uvicorn

from llmops_control.config import get_settings


def run() -> None:
    settings = get_settings()
    uvicorn.run(
        "llmops_control.app:app",
        host=settings.host,
        port=settings.port,
        log_level=settings.log_level.lower(),
        proxy_headers=True,
    )


if __name__ == "__main__":
    run()
