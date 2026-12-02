import sys
import importlib
from pathlib import Path

# Check Python version
print(f"Python version: {sys.version}")

# Resolve imports relative to this project, regardless of the current directory.
project_root = Path(__file__).resolve().parent
if str(project_root) not in sys.path:
    sys.path.insert(0, str(project_root))

# Check installed packages
packages = [
    'kokoro_onnx',
    'espeakng_loader',
    'phonemizer',
    'pyttsx3',
    'numpy',
    'onnxruntime',
    'sounddevice',
]
for pkg in packages:
    try:
        importlib.import_module(pkg)
        print(f"{pkg}: AVAILABLE")
    except ImportError as e:
        print(f"{pkg}: NOT AVAILABLE ({e})")

# Check Kokoro model files
kokoro_models = (
    project_root / 'models' / 'kokoro' / 'kokoro-v0_19.int8.onnx',
    project_root / 'models' / 'kokoro' / 'voices.bin',
)
for model_path in kokoro_models:
    status = 'AVAILABLE' if model_path.is_file() else 'MISSING'
    print(f"{model_path.relative_to(project_root)}: {status}")

# Check voice module
import voice.speech_output as speech_output
print("\nspeech_output module contents:")
for attr in dir(speech_output):
    if not attr.startswith('__'):
        print(f"  {attr}")