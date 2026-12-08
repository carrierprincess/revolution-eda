# SPDX-License-Identifier: MPL-2.0
#
# RevoEDA — Independent fork of Revolution EDA
# Copyright (c) 2024-2026 Revolution Semiconductor
# Copyright (c) 2026 carrierprincess

__author__ = "carrierprincess"
__copyright__ = "Copyright (c) 2026 carrierprincess; 2024-2026 Revolution Semiconductor"
__license__ = "Mozilla Public License 2.0"
__version__ = "2.0.0-alpha.1"
__status__ = "Development"

import importlib
import importlib.abc
import importlib.util
import sys


class _LegacyPackageName(importlib.abc.MetaPathFinder, importlib.abc.Loader):
    """Serve ``revedaEditor`` imports from this package.

    PDKs and plugins written for upstream Revolution EDA import the editor
    under its original package name. They get the very same module objects
    as ``revoedaEditor`` imports do, so classes and module state are shared.
    """

    OLD = "revedaEditor"
    NEW = __name__

    def __init__(self):
        self._realSpecs = {}

    def find_spec(self, fullname, path=None, target=None):
        if fullname == self.OLD or fullname.startswith(self.OLD + "."):
            return importlib.util.spec_from_loader(fullname, self)
        return None

    def create_module(self, spec):
        module = importlib.import_module(self.NEW + spec.name[len(self.OLD):])
        self._realSpecs[spec.name] = module.__spec__
        return module

    def exec_module(self, module):
        # the import system has just stamped the alias spec on the shared
        # module; put its own spec back so it keeps its real identity
        for name, realSpec in list(self._realSpecs.items()):
            if sys.modules.get(name) is module:
                module.__spec__ = realSpec
                del self._realSpecs[name]


if not any(isinstance(finder, _LegacyPackageName) for finder in sys.meta_path):
    # first in line: the path finder would otherwise load a second copy of
    # each submodule under the old name from the shared package path
    sys.meta_path.insert(0, _LegacyPackageName())

from . import backend
from . import checks
from . import common
from . import fileio
from . import gui
from . import scenes
