# Nebius Token Factory — Token Cost Calculator

A single-page calculator for estimating what a workload costs on a Nebius Token
Factory model. One file, [index.html](index.html), no build step, no
frameworks, no bundler, no dependencies, and no network requests at runtime.

## How to open it

Open the file directly in any modern browser — a server is not required:

```bash
# either double-click index.html in your file manager, or:
xdg-open token-cost-calculator/index.html     # Linux
open token-cost-calculator/index.html         # macOS
start token-cost-calculator/index.html        # Windows
```

You can also paste the absolute path as a URL, e.g.
`file:///C:/path/to/token-cost-calculator/index.html`. The page loads no
external scripts, styles, fonts or images, so it works fully offline and over
`file://`.

## The exact cost formula

All prices are **USD per 1,000,000 tokens**:

```
input cost per run  = (input tokens per run  / 1,000,000) * input price per 1M tokens
output cost per run = (output tokens per run / 1,000,000) * output price per 1M tokens
total cost per run  = input cost per run + output cost per run
projected cost      = total cost per run * number of runs
```

Each of the four results is displayed in USD rounded to four decimal places.

Worked example using the page's seed values — `moonshotai/Kimi-K3` at
$3.00 input / $15.00 output per 1M tokens, 8,000 input tokens and 2,000 output
tokens per run, over 10 runs:

```
input cost per run  = (8,000  / 1,000,000) * 3.00  = $0.0240
output cost per run = (2,000  / 1,000,000) * 15.00 = $0.0300
total cost per run  = 0.0240 + 0.0300              = $0.0540
projected cost      = 0.0540 * 10                  = $0.5400
```

Cached/prompt-caching input rates, batch discounts, fine-tuning charges, taxes
and currency conversion are **not** modelled — this is a list-price estimate
for plain input and output tokens.

## Prices are user-supplied, not fetched

The page never calls an API and never reads pricing from the network. Every
price in the calculator is either:

* typed into the form by you, or
* copied into the form from the built-in presets when you pick one.

The preset prices are a static snapshot hard-coded in `index.html`, labelled on
the page as **"as of October 14, 2026"**. Model pricing changes without notice,
so treat them as a planning aid and confirm before you commit budget.

## Built-in presets (snapshot as of October 14, 2026)

| Model ID | Input / 1M | Output / 1M |
| --- | --- | --- |
| `moonshotai/Kimi-K3` (seed default) | $3.00 | $15.00 |
| `openai/gpt-oss-120b` | $0.15 | $0.60 |
| `zai-org/GLM-5.3-Flash` | $0.15 | $0.50 |
| `deepseek-ai/DeepSeek-V4-Flash-0731` | $0.14 | $0.28 |

## Where to check current Token Factory pricing

* **Token Factory console** — <https://tokenfactory.nebius.com> — the model
  catalog next to each model shows the live per-million-token input/output
  price for your account. This is the authoritative source.
* **Token Factory product & pricing page** —
  <https://nebius.com/services/token-factory> — headline list pricing.
* **Token Factory documentation** — <https://docs.tokenfactory.nebius.com/> —
  including the [list models API
  reference](https://docs.tokenfactory.nebius.com/api-reference/models/list-models),
  which returns the models your key can see.
* **Nebius developer cookbooks** — <https://dev.nebius.com/> — worked examples
  that quote sample per-1M prices (the GLM-5.3-Flash and OpenCode/OpenHands
  guides are the ones these presets were cross-checked against).

## Behaviour notes

* **Live results** — every keystroke recomputes all four figures; results sit
  in an `aria-live="polite"` region so screen readers announce updates.
* **Validation** — empty, non-numeric and negative values are rejected with an
  inline message next to the offending field; results show `---` instead of a
  number while any field is invalid, so `NaN` is never rendered.
* **Accessibility** — every input and select has a real `<label for>`, errors
  are wired with `aria-describedby` / `aria-invalid`, and focus states are
  visible.
* **Layout** — plain CSS only, single column at 375px, multi-column card grid
  at 1280px.
