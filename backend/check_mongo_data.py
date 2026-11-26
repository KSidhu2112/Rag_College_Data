"""Legacy diagnostic entry point; prints counts only, never message contents."""

from mongo_diagnostics import print_mongo_status

if __name__ == "__main__":
    print_mongo_status()
