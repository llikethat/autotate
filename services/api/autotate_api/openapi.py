"""Print the OpenAPI document. Used by `make types`."""

import json

from autotate_api.main import create_app


def main() -> None:
    """Write the OpenAPI document to stdout as JSON."""
    print(json.dumps(create_app().openapi(), indent=2))


if __name__ == "__main__":
    main()
