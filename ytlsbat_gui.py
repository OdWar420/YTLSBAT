"""Backwards-compatible GUI entry point: `streamlit run ytlsbat_gui.py` (or `ytlsbat gui`)."""
import os
import runpy
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
runpy.run_module('ytlsbat.gui.app', run_name='__main__')
