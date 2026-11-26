"""Legacy connectivity check; no URI, credentials, or document contents are printed."""

from mongo_diagnostics import print_mongo_status

if __name__ == "__main__":
    print_mongo_status()
