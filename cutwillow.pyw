# Opens Cutwillow. Double-click it, drop a video on it, or run commands: python cutwillow.pyw --help
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from cutwillow.cli import main
sys.exit(main())
