"""Opt-in Ollama Modelfile context verification; never load or overwrite a model."""
from __future__ import annotations

import argparse
import os
import re
from urllib.parse import urlsplit

import httpx

from .config import EdgeConfig, ENV_UPSTREAM_API_KEY, load_config


def modelfile_context(data: dict) -> int | None:
    """Read an unambiguous explicit num_ctx from /api/show's parameters."""
    parameters = data.get("parameters")
    if isinstance(parameters, dict):
        value = parameters.get("num_ctx")
        return value if type(value) is int and value > 0 else None
    if not isinstance(parameters, str):
        parameters = data.get("modelfile", "")
    if not isinstance(parameters, str):
        return None
    matches = re.findall(r"(?im)^\s*(?:PARAMETER\s+)?num_ctx\s+(\d{1,9})\s*$", parameters)
    return int(matches[0]) if len(matches) == 1 and int(matches[0]) > 0 else None


def check_model_context(config: EdgeConfig, model: str, *, fix: bool = False,
                        client: httpx.Client | None = None) -> str:
    """Check a local model; optional repair derives a separate alias, not in-place."""
    if not re.fullmatch(r"[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)?(?::[A-Za-z0-9_.-]+)?", model):
        raise ValueError("Context verification requires an explicit local Ollama model name")
    root = config.upstream_root_url
    if urlsplit(root).hostname not in {"127.0.0.1", "localhost", "::1"}:
        raise ValueError("Ollama context verification requires local upstream")
    key = config.upstream_api_key or os.environ.get(ENV_UPSTREAM_API_KEY)
    headers = {"Authorization": f"Bearer {key}"} if key else {}
    owned = client is None
    client = client or httpx.Client(timeout=3, trust_env=False, follow_redirects=False, headers=headers)
    try:
        tags = client.get(root + "/api/tags")
        tags.raise_for_status()
        models = tags.json().get("models", [])
        installed = {m.get("name", m.get("model")) for m in models if isinstance(m, dict)}
        canonical = model if ":" in model else model + ":latest"
        if canonical not in installed and model not in installed:
            raise ValueError("Model is not installed locally; no downloads attempted")
        def show(name: str) -> dict:
            response = client.post(root + "/api/show", json={"model": name})
            response.raise_for_status()
            data = response.json()
            if not isinstance(data, dict):
                raise ValueError("Invalid Ollama /api/show response")
            if data.get("remote_model") or data.get("remote_host"):
                raise ValueError("Remote model is not eligible for local context verification")
            return data
        original = show(model)
        actual = modelfile_context(original)
        if actual is not None and actual >= config.context_window:
            return model
        # The existing model must stay intact. Context alias is explicit operator opt-in.
        name, _, tag = canonical.rpartition(":")
        alias = f"{name}:{tag}-alie-ctx{config.context_window}"
        if not fix:
            raise ValueError(f"Model {model} has explicit num_ctx={actual or 'missing'}, requires {config.context_window}. "
                             "Review its Modelfile or use --fix-ollama-ctx to create a separate context alias.")
        if alias in installed:
            raise ValueError("Context alias exists; select and verify it explicitly, never overwrite it")
        response = client.post(root + "/api/create", json={"model": alias, "from": model,
                               "parameters": {"num_ctx": config.context_window}, "stream": False}, timeout=30)
        response.raise_for_status()
        if response.json().get("status") != "success":
            raise ValueError("Ollama did not confirm context alias creation")
        created = show(alias)
        if (modelfile_context(created) or 0) < config.context_window:
            raise ValueError("Context alias created but num_ctx was not verified; original model is unchanged")
        return alias
    finally:
        if owned:
            client.close()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", required=True)
    parser.add_argument("--config")
    parser.add_argument("--upstream")
    parser.add_argument("--context", type=int)
    parser.add_argument("--fix-ollama-ctx", action="store_true")
    args = parser.parse_args()
    try:
        config = load_config(args.config, overrides={"upstream_base_url": args.upstream, "context_window": args.context})
        selected = check_model_context(config, args.model, fix=args.fix_ollama_ctx)
        print(selected)
    except (ValueError, httpx.HTTPError) as exc:
        parser.error(str(exc))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
