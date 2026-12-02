import subprocess
import sys
from pathlib import Path

project_root = Path(__file__).resolve().parent
result = subprocess.run(
    [sys.executable, "-m", "unittest", "tests.test_speech_output", "-v"],
    cwd=project_root,
)
sys.exit(result.returncode)