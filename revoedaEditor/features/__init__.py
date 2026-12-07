# SPDX-License-Identifier: MPL-2.0
#
# RevoEDA
# Copyright (c) 2026 carrierprincess

"""Built-in native extensions for RevoEDA (SDL, Simulation, Plotting, AI Terminal)."""

from __future__ import annotations

BUILTIN_FEATURE_MODULES: tuple[str, ...] = (
    "revoedaEditor.features.sdl",
    "revoedaEditor.features.plot",
    "revoedaEditor.features.sim",
    "revoedaEditor.features.ai_terminal",
)
