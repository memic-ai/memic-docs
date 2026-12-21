"""Filter the Memic backend OpenAPI spec down to public routes only.

The full `memic-backend` spec contains ~116 paths, most of which are internal
dashboard/admin/control-plane operations that should not appear in public
docs. This script keeps only the 10 public `/api/v1/*` routes that make up
Memic's Application API.

Usage:
    python scripts/filter_openapi.py \
        https://qa-api.memic.ai/openapi.json \
        api-reference/openapi.json

    # Or against prod:
    python scripts/filter_openapi.py \
        https://api.memic.ai/openapi.json \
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
    "/api/v1/files",
    "/api/v1/files/init",
    "/api/v1/files/{file_id}",
    "/api/v1/files/{file_id}/confirm",
    "/api/v1/files/{file_id}/status",
    "/api/v1/prompts/{name}",
}

# Per-operation metadata override. FastAPI auto-generates ugly summaries
# ("Sdk Me", "Sdk List Projects") and verbose operationIds
# ("sdk_me_api_v1_me_get") from the `sdk_*` handler function names. We
# override both here so Mintlify renders clean page titles and the try-it
# code samples use sensible identifiers. Keyed by `(path, method)`.
OPERATION_OVERRIDES: dict[tuple[str, str], dict[str, str]] = {
    ("/api/v1/me", "get"): {
        "summary": "Get API key context",
        "operationId": "getApiKeyContext",
        "description": (
            "Returns the organization, project, and environment resolved "
            "from your API key. Useful for confirming which environment a "
            "key is bound to before making other calls."
        ),
    },
    ("/api/v1/projects", "get"): {
        "summary": "List projects",
        "operationId": "listProjects",
        "description": "Returns all projects in your organization.",
    },
    ("/api/v1/search", "post"): {
        "summary": "Unified search",
        "operationId": "search",
        "description": (
            "Runs unified search across both unstructured documents and "
            "structured connector-backed data in your environment. Memic "
            "classifies the incoming query and intelligently routes it — "
            "natural-language questions are answered by semantic search "
            "over indexed documents, while structured queries (filters, "
            "aggregations, lookups) hit connector-backed sources. Returns "
            "ranked results with source citations plus routing metadata "
            "so you can see which path was taken."
        ),
    },
    ("/api/v1/files", "get"): {
        "summary": "List files",
        "operationId": "listFiles",
        "description": (
            "Return a paginated list of files in the environment. Use the "
            "`page` and `page_size` query parameters to iterate."
        ),
    },
    ("/api/v1/files/init", "post"): {
        "summary": "Initialize file upload",
        "operationId": "initFileUpload",
        "description": (
            "Start a file upload by requesting a presigned URL. PUT the file "
            "contents directly to the returned URL, then call "
            "`POST /files/{file_id}/confirm` to trigger processing."
        ),
    },
    ("/api/v1/files/{file_id}/confirm", "post"): {
        "summary": "Confirm file upload",
        "operationId": "confirmFileUpload",
        "description": (
            "Signal that the file has been uploaded to the presigned URL "
            "returned by `/files/init`. Memic queues the file for chunking, "
            "embedding, and indexing."
        ),
    },
    ("/api/v1/files/{file_id}/status", "get"): {
        "summary": "Get file status",
        "operationId": "getFileStatus",
        "description": (
            "Return the processing status of a file. Poll this endpoint "
            "until `status` is `ready` before issuing search "
            "queries that expect the file's content."
        ),
    },
    ("/api/v1/files/{file_id}", "delete"): {
        "summary": "Delete file",
        "operationId": "deleteFile",
        "description": (
            "Delete a file along with its associated chunks, embeddings, "
            "and vectors. This operation is irreversible."
        ),
    },
    ("/api/v1/prompts/{name}", "get"): {
        "summary": "Get prompt",
        "operationId": "getPrompt",
        "description": (
            "Fetch the currently-live version of a managed prompt by name. "
            "Prompt names are scoped to the environment resolved from your "
            "API key."
        ),
    },
}


# Minimal request bodies for the try-it playground and code samples. Without
# these, Mintlify fills every optional field with placeholders (`<string>`,
# example UUIDs, page 2...), and those filters make the request match nothing.
# Leave tuning params (min_score etc.) out so the API's own defaults apply.
REQUEST_EXAMPLES: dict[tuple[str, str], dict] = {
    ("/api/v1/search", "post"): {"query": "What are the key findings?", "top_k": 5},
}


# User-facing descriptions for request/response schemas whose backend
# docstrings are written for Memic developers, not API users.
SCHEMA_DESCRIPTIONS: dict[str, str] = {
    "PublicSearchRequest": (
        "Search request. Your API key determines the project and environment, "
        "so only the query and optional filters are needed."
    ),
}


def prune_unused_schemas(spec: dict) -> None:
    """Drop component schemas no public operation references.

    FastAPI emits schemas for every route, including internal ones (e.g. the
    dashboard's SearchRequest with project_id/environment_slug), which would
    otherwise show up in the docs.
    """
    schemas = spec.get("components", {}).get("schemas", {})
    seen: set[str] = set()

    def walk(node) -> None:
        if isinstance(node, dict):
            ref = node.get("$ref")
            if isinstance(ref, str) and ref.startswith("#/components/schemas/"):
                name = ref.rsplit("/", 1)[-1]
                if name not in seen and name in schemas:
                    seen.add(name)
                    walk(schemas[name])
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    walk(spec.get("paths", {}))
    for name in list(schemas):
        if name not in seen:
            del schemas[name]
    for name, description in SCHEMA_DESCRIPTIONS.items():
        if name in schemas:
            schemas[name]["description"] = description


def clean_operations(paths: dict) -> None:
    """Strip redundant x-api-key parameters and apply operation overrides.

    FastAPI emits `x-api-key` as an explicit header parameter on every
    operation (because `require_sdk_auth` uses `Header(...)`). We convert
    that to an OpenAPI security requirement instead, so Mintlify renders
    ONE auth input (driven by `securitySchemes.MemicApiKey`) rather than
    duplicating the field.

    Normalize every operation's tags to a single value so Mintlify renders
    all endpoints in one flat group in the sidebar instead of splitting
    them by backend-side tags (`API`, `Prompts`, etc.).

    Also applies `OPERATION_OVERRIDES` for summary/operationId/description and
    `REQUEST_EXAMPLES` as the JSON request body example.
    """
    for path, methods in paths.items():
        for method, op in methods.items():
            # Remove x-api-key from parameters (handled by security instead)
            params = op.get("parameters", [])
            op["parameters"] = [
                p for p in params if p.get("name", "").lower() != "x-api-key"
            ]
            if not op["parameters"]:
                op.pop("parameters", None)

            # Mark each operation as requiring the MemicApiKey security scheme
            op["security"] = [{"MemicApiKey": []}]

            # Collapse all per-operation tags into a single tag so Mintlify
            # renders one unified endpoint group instead of splitting by
            # backend-side routers.
            op["tags"] = ["Endpoints"]

            # Apply metadata override if we have one
            override = OPERATION_OVERRIDES.get((path, method))
            if override:
                op.update(override)

            example = REQUEST_EXAMPLES.get((path, method))
            if example:
                body = op.get("requestBody", {}).get("content", {}).get("application/json")
                if body is not None:
                    body["example"] = example


def load_spec(source: str) -> dict:
    if source.startswith(("http://", "https://")):
        # Cloudflare's bot-management rules 403 the default Python urllib
        # user-agent. Send a browser-ish UA so the fetch succeeds against
        # Cloudflare-fronted hostnames like api.memic.ai.
        req = urllib.request.Request(
            source,
            headers={"User-Agent": "Mozilla/5.0 memic-docs-builder/1.0"},
        )
        with urllib.request.urlopen(req) as response:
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

    # Clean each operation: remove redundant x-api-key params, apply
    # summary/operationId overrides, mark security requirement.
    clean_operations(filtered_paths)

    # Replace securitySchemes with a single clean MemicApiKey scheme.
    # The upstream spec includes an unused `HTTPBearer` scheme that's a
    # leftover from an old dependency — prune it so Mintlify doesn't
    # render a second auth input.
    components = spec.setdefault("components", {})
    components["securitySchemes"] = {
        "MemicApiKey": {
            "type": "apiKey",
            "in": "header",
            "name": "X-API-Key",
            "description": (
                "Memic API key. Every key is bound to exactly one "
                "environment — get one from the Memic dashboard under "
                "API Keys."
            ),
        }
    }

    # Customize metadata for the public docs
    spec["info"] = {
        **spec.get("info", {}),
        "title": "Memic API",
        "description": (
            "Memic is a memory layer for AI applications. The Memic API lets "
            "you ingest documents, run semantic search, and manage "
            "prompts — all scoped to an environment via a single API key."
        ),
    }
    spec["paths"] = filtered_paths
    prune_unused_schemas(spec)

    # Explicit server URL. Without this, Mintlify's try-it playground
    # falls back to the `https://api.example.com` placeholder. Only prod
    # is exposed in public docs — QA is an internal environment and
    # shouldn't appear in the server dropdown.
    #
    # IMPORTANT: the URL must NOT include `/api/v1` — FastAPI generates
    # path entries that already include the `/api/v1` prefix (because
    # the backend mounts `api_router` at that prefix). Mintlify
    # concatenates `servers[].url` + the operation path, so including
    # `/api/v1` here produces `https://api.memic.ai/api/v1/api/v1/me`
    # in the try-it playground and every request 404s.
    spec["servers"] = [
        {
            "url": "https://api.memic.ai",
            "description": "Production",
        },
    ]

    # Top-level tags metadata. Mintlify reads this to render the
    # endpoint group in the sidebar. Keep it to a single entry matching
    # the per-operation tag we set in clean_operations().
    spec["tags"] = [
        {
            "name": "Endpoints",
            "description": "All 9 Memic API endpoints.",
        }
    ]

    # Global security default — every operation already sets this
    # explicitly in clean_operations, but setting it globally too is a
    # belt-and-braces signal to downstream tooling.
    spec["security"] = [{"MemicApiKey": []}]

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
