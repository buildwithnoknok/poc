<!--
SPDX-FileCopyrightText: 2026 noknok (Christopher Houben)
SPDX-License-Identifier: CC-BY-SA-4.0
-->

# Product review checklist

A noknok product is a CircuitPython program. **CircuitPython has no sandbox**: a product that runs on a
brain can do what the brain can do. It could read the saved WiFi password and the brain's setup code, and it
could send them somewhere. Today this review is what protects a customer. noknok signs every product after
the review, but brains do not check the signature yet. That follows with a later brain release.
So every new product **and every new version** is read by a person before it is published.

## 1. Run the automatic checks

```
python tools/validate_product.py <product-id>
```

| Line | Meaning |
| --- | --- |
| `ERROR` | The product cannot be published like this. |
| `WARNING` | Something to improve or to look at. |
| `REVIEW` | **A person looks at this.** It is not a refusal: many flags have a good reason. |

The checks look at names and texts in the code. Code that builds a name from pieces can slip past them.
**A product with no flags still gets read, completely.**

## 2. Read the source

Read `scripts/src/<product>.py` (and every helper and data file) from the first line to the last. The `.mpy`
that the brain runs is rebuilt from the source by the pull request check, so what you read is what runs. A
`.mpy` without source is not accepted. Line numbers in the validator's output refer to the compact copy
`scripts/<product>_core.py`.

## 3. Answer these questions

For every `REVIEW` line, write down why it is there and why it is fine (a pull request comment is enough).

| Question | Flag |
| --- | --- |
| Does it read `wifi.json`, `settings.toml`, or the brain's data folder `/data`? A product has no reason to. | `secrets`, `files` |
| Does it read the brain's Store or `microcontroller.nvm`? Both hold saved WiFi details, the setup code and pairing keys. A product keeps its values in `c.settings`. | `store` |
| Does it import brain internals (setup, updates, pairing, saved passwords) or use private names (`_name`)? | `brain` |
| Which hosts does it contact? Are all of them in the manifest's `network` list, does the product need each one, and what is sent there? | `network` |
| Is an internet address put together while it runs? From which parts? | `network` |
| Does it run code from text (`exec`, `eval`, `compile`, `__import__`)? | `ERROR` today |
| Does it write, rename or delete files? | `ERROR`, or `files` |
| Does it hide what it does (odd encodings, long unreadable strings, names built from pieces)? Ask the maker to write it plainly, or do not publish. | (read for it) |
| Does it do what its description says, and nothing else? | (read for it) |

If you are not sure what a piece of code does, **do not publish the product**. Ask the maker.

## 4. Publish

The reviewed product is signed on its branch. `main` takes it only when the check `signatures` is green for
that commit: see [How a change reaches `main`](../README.md#how-a-change-reaches-main).

## 5. After publishing

A changed file is a new review. A product that turns out to do harm is removed from
`manifests/catalog.json` at once. Found one? Write to [help@noknok.app](mailto:help@noknok.app).

## Test fixture

`tools/fixtures/review-flags/` is a harmless folder that triggers the flags. It is not a product and not in the
catalog: `python tools/validate_product.py --folder tools/fixtures/review-flags`.
