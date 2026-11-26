"""Legacy Mongo diagnostic, now read-only with credential-safe output."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from mongo_diagnostics import print_mongo_status

if __name__ == "__main__":
    print_mongo_status()
