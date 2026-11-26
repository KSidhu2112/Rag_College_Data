"""Legacy network diagnostic entry point; checks MongoDB without showing hosts."""

from mongo_diagnostics import print_mongo_status

if __name__ == "__main__":
    print_mongo_status()
