import subprocess
import sys

result = subprocess.run(
    [sys.executable, "-m", "pytest", "tests/test_speech_output.py", "-v", "--tb=short"],
    cwd="c:/Users/Queen Sieanne Calix/Desktop/PROJECT-ATLAS/L.E.W.I.S.-Core",
    capture_output=True,
    text=True,
)

print("STDOUT:")
print(result.stdout)
print("STDERR:")
print(result.stderr)
print("Return code:", result.returncode)