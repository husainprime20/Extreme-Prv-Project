"""Allow ``python -m app`` as an alias for ``python -m app.main``."""
from .main import main

if __name__ == "__main__":
    raise SystemExit(main())
