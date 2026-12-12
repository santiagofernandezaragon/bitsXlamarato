"""Selecció del provider per configuració — cap canvi de codi per canviar de model.

    MODEL_PROVIDER=mock     # avui: mock | demés (rest, artifact, queue): quan hi hagi servei
"""
from __future__ import annotations

import os

from .base import ModelProvider


def get_provider() -> ModelProvider:
    name = os.environ.get("MODEL_PROVIDER", "mock").strip().lower()
    if name == "mock":
        from .mock import MockProvider
        return MockProvider()
    if name == "artifact":
        from .artifact import ArtifactProvider
        return ArtifactProvider()
    raise ValueError(
        f"MODEL_PROVIDER={name!r} encara no està implementat (disponibles: mock | artifact; "
        "prevists: rest | queue)."
    )
