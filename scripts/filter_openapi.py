"""Filter the Memic backend OpenAPI spec down to public routes only.

The full `memic-backend` spec contains ~116 paths, most of which are internal
dashboard/admin/control-plane operations that should not appear in public
docs. This script keeps only the 10 public `/api/v1/*` routes that make up
Memic's Application API.

Usage:
    python scripts/filter_openapi.py \
        https://memic-backend-qa.up.railway.app/openapi.json \
        api-reference/openapi.json

    # Or against prod:
    python scripts/filter_openapi.py \
        https://memic-backend-prod.up.railway.app/openapi.json \
        api-reference/openapi.json

Run this whenever the backend spec changes and you need to refresh the docs.
"""

from __future__ import annotations

import json
import sys
import urllib.request

PUBLIC_PATHS: set[str] = {
    "/api/v1/me",
    "/api/v1/projects",
    "/api/v1/search",
    "/api/v1/chat",
    "/api/v1/files",
    "/api/v1/files/init",
    "/api/v1/files/{file_id}",
    "/api/v1/files/{file_id}/confirm",
    "/api/v1/files/{file_id}/status",
    "/api/v1/prompts/{name}",
}


def load_spec(source: str) -> dict:
    if source.startswith(("http://", "https://")):
        with urllib.request.urlopen(source) as response:
            return json.loads(response.read())
    with open(source, "r", encoding="utf-8") as f:
        return json.load(f)


def filter_spec(spec: dict) -> dict:
    paths = spec.get("paths", {})
    filtered_paths = {p: v for p, v in paths.items() if p in PUBLIC_PATHS}

    missing = PUBLIC_PATHS - set(filtered_paths.keys())
    if missing:
        print(
            f"WARNING: {len(missing)} expected public path(s) missing from spec:",
            file=sys.stderr,
        )
        for p in sorted(missing):
            print(f"  - {p}", file=sys.stderr)

    # Customize metadata for the public docs
    spec["info"] = {
        **spec.get("info", {}),
        "title": "Memic API",
        "description": (
            "Memic is a memory layer for AI applications. The Memic API lets "
            "you ingest documents, run semantic search and chat, and manage "
            "prompts — all scoped to an environment via a single API key."
        ),
    }
    spec["paths"] = filtered_paths
    return spec


def main() -> int:
    if len(sys.argv) != 3:
        print(__doc__, file=sys.stderr)
        return 2

    source, output = sys.argv[1], sys.argv[2]
    spec = load_spec(source)
    filtered = filter_spec(spec)

    with open(output, "w", encoding="utf-8") as f:
        json.dump(filtered, f, indent=2, sort_keys=False)

    kept = len(filtered.get("paths", {}))
    print(f"Wrote {kept} path(s) to {output}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
