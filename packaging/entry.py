"""What PyInstaller builds SC-MFD.exe from. See sc-mfd.spec."""
import sys

from scmfd.launch import main

sys.exit(main())
