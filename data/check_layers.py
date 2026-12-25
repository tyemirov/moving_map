#!/usr/bin/env python3
"""Tell Docker whether the deployed tile service answers. Wait while it prepares the database."""

import sys
import time
import urllib.error
import urllib.request

ADDRESS = "http://127.0.0.1:7800/index.json"


def main() -> int:
    while True:
        try:
            with urllib.request.urlopen(ADDRESS, timeout=30):
                return 0
        except urllib.error.HTTPError as error:
            if error.code != 503:
                return 1
        except OSError:
            # The port has no listener for a moment before pg_tileserv takes it.
            return 1
        time.sleep(1)


if __name__ == "__main__":
    sys.exit(main())
