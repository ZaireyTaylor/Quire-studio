import datetime
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from PySide6.QtCore import QFile
from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import QApplication, QInputDialog, QMessageBox

import antigrav_bridge
import backup
import checker
import edition
import exporter
import formatting
import main as quire_main
import modes
import studio_tools
import themes
import timeline_view
import tracker
import ttrpg_tools

_APP = QApplication.instance() or QApplication([])


class QuireWindowTestCase(unittest.TestCase):
    def setUp(self):
        self._tmp_cfg_dir = tempfile.TemporaryDirectory()
        self._orig_cfg = quire_main.CFG_PATH
        quire_main.CFG_PATH = os.path.join(self._tmp_cfg_dir.name, "quire.json")

    def tearDown(self):
        quire_main.CFG_PATH = self._orig_cfg
        self._tmp_cfg_dir.cleanup()
