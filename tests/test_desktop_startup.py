"""Check startup in fresh interpreters, before Qt initializes its renderer."""

import os
import subprocess
import sys

import pytest


def test_modern_window_does_not_load_classic_charts():
    subprocess.run(
        [sys.executable, "-c", (
            "import sys, fitpulse.__main__, fitpulse.ui.web_window; "
            "assert 'matplotlib' not in sys.modules; "
            "from fitpulse.ui import MainWindow"
        )],
        check=True,
    )


@pytest.mark.skipif(sys.platform != "win32", reason="Windows desktop renderer")
def test_windows_startup_preserves_flags_and_allows_hardware_rendering():
    env = os.environ.copy()
    env.pop("QT_QUICK_BACKEND", None)
    env["QTWEBENGINE_CHROMIUM_FLAGS"] = "--disable-logging"
    subprocess.run(
        [sys.executable, "-c", (
            "import os, fitpulse.__main__; "
            "flags = os.environ['QTWEBENGINE_CHROMIUM_FLAGS'].split(); "
            "assert '--disable-logging' in flags and '--disable-gpu' not in flags; "
            "assert os.environ.get('QT_QUICK_BACKEND') != 'software'"
        )],
        env=env,
        check=True,
    )
