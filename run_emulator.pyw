"""Double-click to start the robot emulator (or: python run_emulator.pyw [sketch_folder])."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from emulator.app import main  # noqa: E402

main()
