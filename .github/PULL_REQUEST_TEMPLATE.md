## New or changed product

- **Product id** (unique, kebab-case, ends in `-v1`):
- **What it does** (one or two sentences, plain words):
- **Modules it needs** (type and count):
- **Tested on** (which modules and brain, what you checked):

## Files in this pull request

- [ ] `manifests/<name>.json` with `"source": "community"`
- [ ] `scripts/<name>.py` (SPDX header `# SPDX-License-Identifier: MIT` on line 1)
- [ ] `images/<id>.webp` (optional: 640 x 640 px WebP, transparent, max 60 KB)
- [ ] one line in `manifests/catalog.json`

- [ ] `python tools/validate_product.py <id>` shows no ERROR
- [ ] Internet: the manifest's `network` list names every host the product contacts (or it uses no network)
- [ ] Every `REVIEW` line of the validator is explained below (why the product needs it)

## Credit

- [ ] Show me as maker: name and optional https link in the manifest's `maker` field
- [ ] No credit, please (leave `maker` out)

## Licence

- [ ] I made this (or have the right to share it) and publish the script under MIT and the
      manifest and picture under CC BY-SA 4.0.

Review: automatic checks run first, then the noknok team reads the script before merging.
Merged to `main` = published in the app.
