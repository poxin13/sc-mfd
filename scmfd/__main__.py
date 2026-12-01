"""python -m scmfd runs the MFD app. It only runs if no other MFD app is running, including earlier versions.
python -m scmfd.editor opens the panel editor."""
from .app import main

if __name__ == "__main__":
    main()
