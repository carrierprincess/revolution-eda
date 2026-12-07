# SPDX-License-Identifier: MPL-2.0
#
# RevoEDA — Independent fork of Revolution EDA
# Copyright (c) 2024-2026 Revolution Semiconductor

# RevoEDA GUI Module
# Initialize editor factory and register all editor types

from revoedaEditor.gui.editorFactory import registerEditors

# Register all editor types when module is imported
registerEditors()
