"""Web demo launcher.

Usage:
    python serve.py              # http://localhost:8765
    python serve.py --port 9000
"""

from __future__ import annotations

import argparse
import uvicorn


def main() -> None:
    parser = argparse.ArgumentParser(description="System Lifecycle Agent Web UI")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8766)
    args = parser.parse_args()

    print(f"\n  System Lifecycle Agent")
    print(f"  ──────────────────────")
    print(f"  Web UI : http://{args.host if args.host != '0.0.0.0' else 'localhost'}:{args.port}  (CI/CD 项目用 8765)")
    print(f"  CLI    : python demo.py --scenario all --rounds 10 --report")
    print()

    uvicorn.run("server.app:app", host=args.host, port=args.port, log_level="info")


if __name__ == "__main__":
    main()
