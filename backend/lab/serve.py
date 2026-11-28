"""Start the API server.

``uvicorn lab.app:app`` also works; this module exists so the port and reload policy are
in one place and the console output tells you the URL without reading the docs.
"""

from __future__ import annotations

import argparse

import uvicorn


def main() -> None:
    parser = argparse.ArgumentParser(description="Workflow Research Lab API")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8100)
    parser.add_argument("--reload", action="store_true", help="restart on source changes")
    args = parser.parse_args()

    print(f"Workflow Research Lab API  ->  http://{args.host}:{args.port}/docs")
    uvicorn.run("lab.app:app", host=args.host, port=args.port, reload=args.reload)


if __name__ == "__main__":
    main()
