"""Dev server entry point — handles Windows event loop for psycopg async."""
import asyncio
import selectors
import sys

import uvicorn


def main():
    if sys.platform == "win32":
        loop_factory = lambda: asyncio.SelectorEventLoop(selectors.SelectSelector())
    else:
        loop_factory = None

    config = uvicorn.Config(
        "app.main:app",
        host="127.0.0.1",
        port=8000,
        reload=True,
        loop="none",  # don't let uvicorn pick the loop
    )
    server = uvicorn.Server(config)

    if loop_factory:
        asyncio.run(server.serve(), loop_factory=loop_factory)
    else:
        asyncio.run(server.serve())


if __name__ == "__main__":
    main()
