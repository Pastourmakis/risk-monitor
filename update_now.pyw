"""Double-click to refresh the data and open the dashboard."""
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
subprocess.run([sys.executable, str(HERE / "update.py"), "--open"], cwd=HERE)
