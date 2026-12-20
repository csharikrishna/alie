"""CLI entry point: ``python -m alie.edge``."""
from __future__ import annotations

import argparse
from collections.abc import Sequence

import uvicorn

from .app import create_edge_app
from .config import EdgeConfig, load_config


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m alie.edge",
        description="Run the ALIE Edge transparent external-Ollama gateway.",
    )
    parser.add_argument("--config", type=str, default=None, help="Path to YAML config file.")
    parser.add_argument("--host", type=str, default=None, help="Bind host (default: 127.0.0.1).")
    parser.add_argument("--port", type=int, default=None, help="Bind port (default: 8000).")
    parser.add_argument("--context-window", type=int, default=None, help="Expected upstream context window.")
    parser.add_argument("--upstream", type=str, default=None, help="Upstream OpenAI-compatible base URL.")
    parser.add_argument("--offline", action="store_true", default=None, help="Force offline mode (disables outbound web).")
    parser.add_argument("--enable-web-rag", action="store_true", default=None, help="Enable opt-in Web-RAG hook.")
    parser.add_argument("--enable-memory", action="store_true", default=None, help="Enable opt-in memory hook.")
    parser.add_argument("--memory-db", type=str, default=None, help="Path to SQLite+FTS5 project memory database.")
    return parser


def run_edge(config: EdgeConfig) -> None:
    app = create_edge_app(config)
    uvicorn.run(app, host=config.host, port=config.port,
                **({"proxy_headers": False, "limit_concurrency": 32} if config.remote_bind or config.protect_diagnostics else {}))


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    overrides = {
        "host": args.host,
        "port": args.port,
        "context_window": args.context_window,
        "upstream_base_url": args.upstream,
        "offline_mode": True if args.offline else None,
        "enable_web_rag": True if args.enable_web_rag else None,
        "enable_memory": True if args.enable_memory else None,
        "memory_db_path": args.memory_db,
    }
    config = load_config(path=args.config, overrides=overrides)
    run_edge(config)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
