"""Validate and launch an authenticated private-network Edge workstation."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
from urllib.parse import urlsplit

import httpx
import yaml

from .config import EdgeConfig, ENV_GATEWAY_API_KEY, load_config, private_remote_ipv4, valid_remote_key
from .ollama_context import check_model_context
from .proxy import check_runtime_context


def validate_laptop_profile(config: EdgeConfig, profile: dict, *, allow_wildcard: bool = False) -> tuple[str, str]:
    """Ensure paired files agree on route, model, context, identity and auth."""
    if not (config.remote_bind and config.allow_non_loopback and config.auth_enabled and config.lock_project_scope):
        raise ValueError("Remote host requires a private bind, Bearer auth and locked project")
    if config.host == "0.0.0.0" and not allow_wildcard:
        raise ValueError("Wildcard bind requires explicit firewall review and --allow-wildcard")
    if config.upstream_kind == "ollama" and config.upstream_root_url != "http://127.0.0.1:11434":
        raise ValueError("Remote workstation requires local Ollama at 127.0.0.1:11434")
    if (not config.trust_opencode_session_header or config.default_session_id
            or config.web_research_mode != "auto" or not config.strict_core_tools
            or not config.compact_tool_descriptions or not config.enable_memory
            or not config.memory_db_path):
        raise ValueError("Remote host requires the generated scoped automatic-research workstation config")
    try:
        if profile["enabled_providers"] != ["alie"] or set(profile["provider"]) != {"alie"}:
            raise ValueError("Laptop profile must use only the ALIE provider")
        provider = profile["provider"]["alie"]
        opts = provider["options"]
        endpoint = opts["baseURL"]
        parsed = urlsplit(endpoint)
        ip = private_remote_ipv4(parsed.hostname)
        expected = f"http://{ip}:{config.port}/v1"
        if endpoint != expected or config.host not in ("0.0.0.0", ip):
            raise ValueError("Laptop endpoint must match the private host bind and port")
        if opts["apiKey"] != "{env:ALIE_EDGE_API_KEY}" or opts["headers"]["x-alie-project-id"] != config.default_project_id:
            raise ValueError("Laptop profile must use env-only key and matching project scope")
        model = profile["model"].removeprefix("alie/")
        if not model or profile["model"] != f"alie/{model}" or set(provider["models"]) != {model}:
            raise ValueError("Laptop profile must select exactly one ALIE model")
        if config.upstream_kind == "llamacpp" and model != config.runtime_model:
            raise ValueError("Laptop model must match pinned runtime_model")
        limits = provider["models"][model]["limit"]
        if limits != {"context": config.context_window, "output": config.default_output_tokens}:
            raise ValueError("Laptop context/output limits must match the host")
    except (KeyError, TypeError, AttributeError) as exc:
        raise ValueError("Malformed generated laptop profile") from exc
    return expected, model


def load_remote_pair(config_path: Path, profile_path: Path, *, allow_wildcard: bool = False) -> tuple[EdgeConfig, str, str]:
    if not valid_remote_key(os.environ.get(ENV_GATEWAY_API_KEY)):
        raise ValueError("ALIE_EDGE_API_KEY must be supplied in the process environment")
    # Do not accept an on-disk key, even if it would override the environment.
    try:
        raw = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise ValueError("Invalid host YAML") from exc
    if not isinstance(raw, dict) or raw.get("gateway_api_key") or raw.get("upstream_api_key"):
        raise ValueError("Host YAML must be a mapping without plaintext API keys")
    cfg = load_config(config_path)
    profile = json.loads(profile_path.read_text(encoding="utf-8"))
    endpoint, model = validate_laptop_profile(cfg, profile, allow_wildcard=allow_wildcard)
    return cfg, endpoint, model


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--profile", type=Path, required=True)
    parser.add_argument("--allow-wildcard", action="store_true")
    parser.add_argument("--expected-upstream-port", type=int, default=11434)
    args = parser.parse_args()
    try:
        cfg, endpoint, model = load_remote_pair(args.config, args.profile, allow_wildcard=args.allow_wildcard)
        if urlsplit(cfg.upstream_root_url).port != args.expected_upstream_port:
            raise ValueError("Upstream port must match the launcher loopback listener check")
        if cfg.upstream_kind == "ollama":
            check_model_context(cfg, model)
        else:
            check_runtime_context(cfg, model)
    except (ValueError, OSError, httpx.HTTPError) as exc:
        parser.error(str(exc))
    print(f"ALIE Edge bind: {cfg.host}:{cfg.port}; {cfg.upstream_kind}: loopback only", flush=True)
    print(f"Laptop endpoint: {endpoint}; authenticated readiness: {endpoint[:-3]}/ready", flush=True)
    print(f"Verified explicit {cfg.context_window}-token runtime context for {model}. Ctrl+C stops Edge.", flush=True)
    from .__main__ import run_edge
    run_edge(cfg)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
