# memic-docs

Public documentation for Memic, hosted at **[memic.ai/docs](https://memic.ai/docs)** (served via Mintlify, proxied through a Cloudflare Worker).

## Editing

Docs are plain `.mdx` files. Edit locally, commit, push — Mintlify auto-deploys on push to `main`.

To preview locally:

```bash
# Install the Mintlify CLI once
npm install -g mintlify

# Run the local preview server
mintlify dev
```

The preview runs on `http://localhost:3000` and hot-reloads on save.

## Structure

```
docs.json                    # Mintlify config: nav, theme, OpenAPI source
introduction.mdx             # Landing page
core-concepts.mdx            # Hierarchy: org → project → environment → folder
quickstart-python.mdx        # 5-min Python walkthrough
quickstart-curl.mdx          # 5-min cURL walkthrough

api-reference/               # REST API docs
├── openapi.json              # Filtered spec (see scripts/filter_openapi.py)
├── introduction.mdx
├── authentication.mdx
├── errors.mdx
├── rate-limits.mdx
├── pagination.mdx
└── versioning.mdx

guides/                      # How-to guides
├── ingestion.mdx
├── search.mdx
├── chat.mdx
├── environments.mdx
├── prompts.mdx
└── production-checklist.mdx

recipes/                     # Cookbook-style examples
├── chatbot-with-memory.mdx
├── per-customer-isolation.mdx
└── multi-tenant-rag.mdx

sdks/python/                 # Python SDK reference
├── installation.mdx
└── reference.mdx

scripts/
└── filter_openapi.py        # Refresh api-reference/openapi.json from the backend
```

## Refreshing the OpenAPI spec

The `api-reference/openapi.json` file is a **filtered snapshot** of the backend OpenAPI spec. It contains only the 10 public `/api/v1/*` routes — internal dashboard/admin endpoints are stripped out.

To refresh after backend changes:

```bash
# From QA (recommended while iterating)
python3 scripts/filter_openapi.py \
  https://memic-backend-qa.up.railway.app/openapi.json \
  api-reference/openapi.json

# From production (once deployed)
python3 scripts/filter_openapi.py \
  https://memic-backend-prod.up.railway.app/openapi.json \
  api-reference/openapi.json

git add api-reference/openapi.json
git commit -m "docs: refresh openapi spec"
git push
```

## Deployment

Mintlify watches the `main` branch of this repo. Every push triggers a rebuild
and deploy. The Cloudflare Worker (configured separately on the `memic.ai`
zone) proxies `memic.ai/docs/*` to Mintlify's infrastructure so the URL in
the browser stays on the main domain.
