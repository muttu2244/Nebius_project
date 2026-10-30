# AI Job & Market Intelligence Agent

An agentic pipeline that goes to the web every morning, finds senior AI/ML job
postings and market news, reads each result with an LLM, throws away what is not
relevant, remembers what it has already seen, and writes you a short digest --
while tracking how much of its free credits it burned.

Built for the **Nebius AI Builder Program** credits, using all four pieces in one
system rather than four disconnected demos:

| Piece | Where it is used |
| --- | --- |
| **Tavily** | Station 1: the search tool the agent calls for every query |
| **Nebius Token Factory** | Stations 2 and 4: relevance screening and digest writing, through LangChain's `ChatNebius` |
| **LangChain** | Prompt + structured-output orchestration (`with_structured_output`) |
| **Nebius AI Cloud** | Optional: one place the container can run on a schedule (see [deploy/nebius-jobs.md](deploy/nebius-jobs.md)); needs a paid AI Cloud account, and a card-free cron setup works too |

## Quickstart (no credentials needed)

```bash
pip install -r requirements.txt
python -m agent --offline check     # test each tool on its own
python -m agent --offline run       # full pass with deterministic fakes
python -m agent --offline stats     # run history + credit gauge
python -m agent --offline show      # print today's digest
```

The offline path substitutes a fake search provider and a fake model that honour
the same interfaces as the real ones, so the whole assembly line, the digest
files, the database, the dedupe logic and the credit gauge are exercised without
a key or a network call. Open `digests/<date>.html` to see the deliverable.

## Running against the real services

```bash
cp .env.example .env      # then paste your two keys
python scripts/smoke_nebius.py --list   # exact model ids your key can see (optional)
python -m agent check     # tests each tool you have a key for
python -m agent run
```

`NEBIUS_API_KEY` comes from <https://tokenfactory.nebius.com> and
`TAVILY_API_KEY` from <https://app.tavily.com>. Keys are read from the
environment only -- never from code, never committed.

Two layers of testing, deliberately different:

* `python scripts/smoke_nebius.py` runs the raw OpenAI SDK straight at Token
  Factory -- no agent code in the way -- so a key/model/base-url triple can be
  proven in one call (`--list` prints the model ids your key can see).
* `python -m agent check` tests each tool on its own: a missing key fakes only
  that tool, so a Nebius-only setup still verifies the model live. With no keys
  at all it fails and says what to set; `--offline check` exercises the fakes.

A live `run` needs both keys -- if either is missing the run drops to offline
mode instead of failing, which is why a demo never breaks on stage.

## How it works

```
search (Tavily) -> think (LLM judgement) -> [model decides: search again or stop]
      -> remember (SQLite) -> summarize (LLM) -> deliver (files + optional webhook)
      -> observe (run log, metrics, credit gauge)
```

* `agent/search.py` -- the search tool interface and its Tavily implementation.
* `agent/llm.py` -- the model interface, prompts, retries, and token accounting.
* `agent/pipeline.py` -- the assembly line, including the agentic follow-up loop.
* `agent/memory.py` -- SQLite storage: one row per finding (deduped by canonical
  URL) and one row per run.
* `agent/summarize.py` -- deterministic digest structure around the model's prose.
* `agent/deliver.py` -- Markdown + HTML files, optional webhook, failure alerts.
* `agent/observability.py` -- JSONL run log, metrics table, free-credit gauge.
* `agent/offline.py` -- deterministic fakes used by the demo and the tests.

The part that makes it agentic rather than a script: after the first round the
model is asked whether more searching would add value, and it either supplies up
to two new queries or stops. The control flow is decided by the model, bounded by
`MAX_FOLLOWUP_ROUNDS` so the credit budget cannot run away.

## What maps to the project plan

| Plan item | Where it lives |
| --- | --- |
| Step 2: test each tool alone | `python -m agent check` |
| Step 4: relevance judgement | `agent/llm.py` (`judge`), `agent/pipeline.py` |
| Step 5: memory / dedupe | `agent/memory.py`, `canonical_url_key` |
| Step 6: summarising prompt | `agent/llm.py` (`SUMMARIZE_SYSTEM_PROMPT`) |
| Step 7: delivery | `agent/deliver.py` |
| Step 8: one command + scheduler | `python -m agent run`, [deploy/](deploy) |
| 4.2 Edge cases | zero results -> `status=empty`; model failure -> retry then fallback narrative; low credits -> warning + alert |
| 4.3 Quality checks | `stats` command, `logs/runs.jsonl`, agreement between stored judgements and your own |
| 6. Observation | `runs` table, `logs/runs.jsonl`, credit gauge, optional failure/credit webhook alerts |

## Tests

```bash
python -m pytest
```

55 tests, all offline and deterministic. They cover duplicate detection across
days, a zero-result day, a failing search provider, a failing model, a failing
summarizer, the follow-up loop and its cap, dry runs, budget warnings, the
escape of untrusted page text in the HTML digest, and the local-midnight
timezone regression described below.

## Cost

Every run records tokens, searches and an estimated dollar cost. `python -m agent stats`
prints the running total against your Token Factory credit and Tavily
allowance, and warns below 20% remaining. The estimate uses
`NEBIUS_USD_PER_MTOK` (default `0.55`), so set it to your actual model's price for
a tighter number -- Llama 3.3 70B on Token Factory is currently $0.13/M input
and $0.40/M output.

What the Builder Program actually grants (checked October 2026): free membership,
$25 Token Factory credit, $25 Tavily credit, $100 LangSmith and $100 Toloka
credit, expiring 90 days after issue. Two caveats: spending the Token Factory
credit requires billing set up with a card on the Nebius account, and the
current listing includes **no AI Cloud GPU credit**. This workload is far inside
those numbers -- roughly 35-40 small model calls a day, about $0.15/month at the
rates above -- and Tavily alone has a card-free tier of 1,000 searches/month,
which covers this agent's ~240.

## Honest limitations

* Credit figures are computed from our own recorded usage, not queried from the
  providers -- there is no billing API call here, so treat them as a close
  estimate with a built-in warning threshold.
* A digest day is the machine's **local** calendar day, and findings are stamped
the same way so the two always agree. Run start/finish timestamps are absolute
UTC instants. (Stamping findings in UTC instead emptied the digest for any run
just after local midnight in a zone ahead of UTC -- caught by the test suite and
fixed in `agent/models.py`.)
* Live Tavily and Token Factory calls require your keys; without them the run is
  offline and the numbers reflect the fakes.
* The webhook delivery is a plain JSON POST. It is wired for the author's
  existing WhatsApp digest pipeline and is a no-op when unset.
