# noknok PoC — Public Data Files

This repository hosts the **public data files** consumed by the noknok PoC app at
runtime. It is intentionally separate from the app source code (which stays private):
the app downloads these files over HTTPS, so they must be publicly readable.

## What's in here

```
manifests/
  catalog.json                  # index of all products (the app fetches this first)
  smart-lamp.json               # per-product manifests, referenced by catalog.json
  whack-a-mole.json
scripts/
  src/smart_lamp.py             # the product source with comments: the file a maker writes and edits
  smart_lamp_core.py            # generated compact copy of it (built by tools/build_product_mpy.py)
  smart_lamp_core.mpy           # that copy precompiled: what the brain runs
  smart_lamp.py                 # generated one-line stub, installed on the brain as product.py
```

### Precompiled products (`scripts/src/` and `tools/build_product_mpy.py`)

Every catalog product ships **precompiled** (ADR-015, DEV-364). The brain compiles a `.py` on the
Pico itself, and the source text plus the compiler need RAM the brain does not have to spare: a
45 KB product stopped with `MemoryError` (DEV-236, DEV-340). A `.mpy` (CircuitPython bytecode) is
loaded without that step. So each product has four files:

| File | What |
|---|---|
| `scripts/src/<product>.py` | the source with comments - **the only file you write and edit** |
| `scripts/<product>_core.py` | generated compact copy (no comments / docstrings); the `.mpy` is compiled from exactly this file |
| `scripts/<product>_core.mpy` | what the brain runs (mpy-cross 11.0.0, format 6, CircuitPython 11.x and 10.x) |
| `scripts/<product>.py` | generated one-line stub `import <product>_core`, installed on the brain as `product.py` |

Smart Alarm Maxi keeps its older core name `smart_alarm_core`. Build every product, then write the
new sizes and hashes into the manifests:

```
python tools/build_product_mpy.py --all
python tools/validate_product.py --fix-hashes --all
```

The manifest lists the stub (`dest: product.py`) and the `.mpy` (`dest: <product>_core.mpy`) in
`files[]`, with `requires: ["files"]` (brains before code.py 0.65 cannot install two files). The
tool needs mpy-cross 11.0.0 (the brain's CircuitPython; 10.3.1 gives the same bytes and is accepted): set `NK_MPY_CROSS` or pass `--mpy-cross` (downloads: the CircuitPython
S3 bucket, `bin/mpy-cross/`). The pull request check runs `build_product_mpy.py --check-all`: it
rebuilds every `.mpy` from the committed source with the official mpy-cross 11.0.0 and fails if a
single byte differs, if a catalog product's `product.py` is not such a stub, or if a `.mpy` has no
source. So the shipped file is always the open source you can read. The logic tests in `tools/sim/`
run the `_core.py` copy.

The earlier trio demos (light-sound-controller, chime-box, two-button-box,
desk-lamp, desk-lamp-dimmer) were bring-up scaffolding and were retired in
Sep 2026; they remain in git history.

## How the app uses it

1. The app fetches the catalog index:
   `https://raw.githubusercontent.com/buildwithnoknok/poc/main/manifests/catalog.json`
2. `catalog.json` lists each product with the URL of its manifest (also in `manifests/`).
3. Each manifest's `files[]` entry with `dest: "product.py"` gives a `url` pointing at the
   matching script in `scripts/`. The app passes that `script_url` to the Pico during setup;
   the Pico downloads and runs it.

Adding a product = publishing a new manifest (+ script) and adding it to `catalog.json`.
No app code changes.

## Contributing a product (makers)

Everything here is public and open. A maker product is the same few files as ours, in
the same flat folders (decided in ADR-010, 18 Nov 2026):

| File | What |
| --- | --- |
| `manifests/<name>.json` | the manifest; spec: [product-manifest.md](https://github.com/buildwithnoknok/Ecosystem/blob/main/software/product-manifest.md) |
| `scripts/<name>.py` | the `product.py` the brain runs (MIT, SPDX header first line) |
| `images/<id>.webp` | optional picture: 640 x 640 px WebP, transparent background, max 60 KB |
| one line in `manifests/catalog.json` | `{ "id": "<id>", "manifest": "<raw URL of your manifest>" }` |

- **The id must be unique** in `catalog.json`: kebab-case ending in `-v1` (`my-desk-clock-v1`).
- In your manifest set `"source": "community"`. For a credit add
  `"maker": { "name": "Your Name", "url": "https://your.site" }` (`url` optional, https only).
  Leave `maker` out if you want no credit. The app shows a small "Community" label and the
  credit on the product page.
- Licence: scripts MIT, manifest and picture CC BY-SA 4.0 (see below). By opening a pull
  request you agree to that.
- **Write `scripts/src/<name>.py` only** (and the manifest). You may leave the `.mpy`, the
  compact copy and the stub to the reviewer, who runs `tools/build_product_mpy.py --all` before
  merging; if you have mpy-cross 11.0.0, run it yourself (see "Precompiled products" above).
- **Check first:** `python tools/validate_product.py <your-product-id>` (Python 3, nothing to
  install) must show no ERROR. The same check runs on your pull request.
- **Try it on your own brain before publishing:** pair your computer with the brain once, then install with
  `tools/dev_install.py`, step by step in
  [Build your own product on your brain](https://github.com/buildwithnoknok/Ecosystem/blob/main/software/own-product.md).
  Nothing is published; the app's catalog is not touched.
- **How:** fork this repo, add your files, open a pull request. The template asks for what
  we need. Without GitHub, use the upload page (coming, DEV-258).
- **Signature:** a second check, `signatures`, compares every product with its signature file. You do not sign:
  noknok signs a product after the review. Until then this check is red on your pull request; that is normal.
  Nothing reaches `main` while it is red: noknok adds the signature to your branch before merging.
- **Review and publishing:** automatic checks first, then a person from the noknok team
  reads the script (it runs on customers' devices), following
  [`docs/product-review.md`](docs/product-review.md). A product has no sandbox, so list the internet
  hosts it contacts in the manifest (`"network": ["api.open-meteo.com"]`) and explain any `REVIEW`
  line of the validator. Only the noknok org account merges.
  **Merged to `main` = published**: the app reads `main`, so the product appears in every
  app on its next catalog refresh. Removing the files and the catalog line removes it again.

Authoring guide: [authoring-products.md](https://github.com/buildwithnoknok/Ecosystem/blob/main/software/authoring-products.md).

## How a change reaches `main`

`main` is what the apps and brains of customers read. A GitHub rule (`main-signed-only`) refuses every
commit for `main` on which the check `signatures` has not passed. It applies to everyone, noknok included,
with no exception. The check runs on every branch and fails when:

- a product is not signed, or its signature is wrong,
- a file a manifest lists was changed after the manifest was written (size or sha256),
- a file in `scripts/` is listed by no manifest (apart from the sources in `scripts/src/` and the readable
  `.py` next to a listed `.mpy`), or `catalog.json` points anywhere but to a manifest in `manifests/`.

Docs, tools and pictures need no signature, but their commit needs the green check too. With write access
and without a pull request:

```
git fetch origin
git rebase origin/main
git push origin HEAD:refs/heads/<your-branch>
gh run list --commit <sha> --workflow signatures      # wait for "success"
git push origin <sha>:main                            # the same commit, unchanged
git push origin --delete <your-branch>
```

A changed product is signed on its branch before it goes to `main`
([signing README](https://github.com/buildwithnoknok/brain-Pico/blob/main/tools/signing/README.md)).

## License

- **Product scripts (`scripts/*.py`)** — [MIT](LICENSE)
- **Catalog & manifests (`manifests/*.json`)** — [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/)
- **Product pictures (`images/*.webp`)** — [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/)
