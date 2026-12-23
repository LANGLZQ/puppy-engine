#!/usr/bin/env python3
import subprocess, sys
cmd = [sys.executable, "-m", "PyInstaller", "--onefile", "--windowed",
       "--name", "puppy-engine", "--collect-all", "enginecore", "puppy_engine.py"]
print("Running:", " ".join(cmd))
raise SystemExit(subprocess.call(cmd))
