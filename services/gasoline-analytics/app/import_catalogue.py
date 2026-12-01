"""Trusted operator-only catalogue import; never exposed as an API."""
import argparse
import os
from .storage import Store

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("catalogue")
    args = parser.parse_args()
    store = Store(os.getenv("S7_DATABASE_PATH", "data/gasoline.sqlite"))
    store.initialize(args.catalogue)
    print("Catalogue imported. Station names and coordinates are operator-supplied; no live price feed was imported.")

if __name__ == "__main__":
    main()
