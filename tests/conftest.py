"""Make the Home Assistant independent modules importable on their own."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "custom_components" / "fake_apple_tv"))
