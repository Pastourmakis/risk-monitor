"""Double-click to open the latest dashboard page in your default browser."""
import os
from pathlib import Path

os.startfile(Path(__file__).resolve().parent / "output" / "Italy_Risk_Monitor.html")
