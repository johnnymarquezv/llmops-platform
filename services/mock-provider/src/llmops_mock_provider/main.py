"""Mock-provider process entry point."""

import os

import uvicorn


def run() -> None:
    uvicorn.run(
        "llmops_mock_provider.app:app",
        host=os.getenv("MOCK_PROVIDER_HOST", "0.0.0.0"),
        port=int(os.getenv("LLMOPS_MOCK_PROVIDER_PORT", "8080")),
        proxy_headers=True,
    )


if __name__ == "__main__":
    run()
