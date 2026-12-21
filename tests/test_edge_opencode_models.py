"""Unit tests for the OpenCode v1 native HF model-slot tool generator."""
from __future__ import annotations

from alie.edge.opencode_models import render_models_tool


def test_render_models_tool_embeds_scope_and_approval_gate() -> None:
    js = render_models_tool("http://127.0.0.1:8000/v1", "proj-demo-1")
    assert '"http://127.0.0.1:8000"' in js
    assert '"proj-demo-1"' in js
    assert "/v1/models/local" in js
    assert "/v1/models/hf/inspect" in js
    assert "/v1/models/hf/pull" in js
    assert 'permission: "alie_models"' in js
    assert "context.ask(" in js
    assert "process.env.ALIE_EDGE_API_KEY" in js
    assert "redirect: \"error\"" in js


def test_render_models_tool_strips_trailing_slash_and_v1() -> None:
    js = render_models_tool("http://100.64.0.10:8000/v1/", "proj-remote")
    assert '"http://100.64.0.10:8000"' in js
    assert '"proj-remote"' in js


def test_build_profile_enables_model_tool_only_when_opted_in() -> None:
    from alie.edge.config import EdgeConfig
    from alie.edge.setup import build_profile

    cfg = EdgeConfig(offline_mode=False, strict_core_tools=True)
    off_profile = build_profile(cfg, "demo-model", lean_agent=True, model_tool=False)
    assert "alie_models" not in off_profile["permission"]
    assert "alie_models" not in off_profile["agent"]["build"]["prompt"]

    on_profile = build_profile(cfg, "demo-model", lean_agent=True, model_tool=True)
    assert on_profile["permission"]["alie_models"] == "ask"
    assert "alie_models" in on_profile["agent"]["build"]["prompt"]
