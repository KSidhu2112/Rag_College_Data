"""Read-only Atlas status check for the MongoDB-backed chat history setup."""

from mongo_diagnostics import print_mongo_status

if __name__ == "__main__":
    print_mongo_status()
