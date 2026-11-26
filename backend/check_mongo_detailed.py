"""Legacy diagnostic entry point; prints credential-safe Atlas status only."""

from mongo_diagnostics import print_mongo_status

if __name__ == "__main__":
    print_mongo_status()
