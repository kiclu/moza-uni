"""Launch ``python -m mozauni`` without living inside the package."""

from mozauni.__main__ import main

if __name__ == "__main__":
    raise SystemExit(main())
