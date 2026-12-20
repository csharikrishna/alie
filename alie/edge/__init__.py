"""ALIE Edge: minimal transparent external-Ollama gateway package."""
from __future__ import annotations

from .config import EdgeConfig, load_config
from .governor import AdmissionLease, AdmissionRejected, ResourceGovernor
from .memory import MemoryRecord, ProjectMemoryStore
from .proxy import InferenceProvider, OllamaProvider, UpstreamError, UpstreamResponse
from .router import RoutingDecision, StateGateRouter
from .webrag import AdaptiveWebRAG, EvidenceRecord
from .app import create_edge_app

__version__ = "0.1.0"

__all__ = [
    "__version__",
    "EdgeConfig",
    "load_config",
    "InferenceProvider",
    "OllamaProvider",
    "UpstreamError",
    "UpstreamResponse",
    "ResourceGovernor",
    "AdmissionLease",
    "AdmissionRejected",
    "StateGateRouter",
    "RoutingDecision",
    "AdaptiveWebRAG",
    "EvidenceRecord",
    "ProjectMemoryStore",
    "MemoryRecord",
    "create_edge_app",
]
