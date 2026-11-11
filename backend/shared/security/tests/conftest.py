import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from testsupport.security import security_environment  # noqa: F401
