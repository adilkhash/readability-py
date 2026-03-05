"""Root conftest.py — add src to sys.path for tests."""
import sys
import pathlib

# Add src directory to path so 'readability' package is importable
src = pathlib.Path(__file__).parent / "src"
if str(src) not in sys.path:
    sys.path.insert(0, str(src))
