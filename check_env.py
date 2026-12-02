import sys
import importlib

# Check Python version
print(f"Python version: {sys.version}")

# Check installed packages
packages = ['kokoro_onnx', 'pyttsx3', 'numpy', 'onnxruntime', 'sounddevice']
for pkg in packages:
    try:
        importlib.import_module(pkg)
        print(f"{pkg}: AVAILABLE")
    except ImportError as e:
        print(f"{pkg}: NOT AVAILABLE ({e})")

# Check voice module
sys.path.insert(0, r'c:\Users\Queen Sieanne Calix\Desktop\PROJECT-ATLAS\L.E.W.I.S.-Core')
import voice.speech_output as speech_output
print("\nspeech_output module contents:")
for attr in dir(speech_output):
    if not attr.startswith('__'):
        print(f"  {attr}")