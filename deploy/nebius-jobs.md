# Deploying the agent on Nebius AI Cloud

The goal from the project plan's section 5: the agent should run by itself on a
schedule, even when your laptop is off. Nebius **Serverless AI jobs** run a
container image as a one-off or scheduled batch workload and bill only while the
job is running, which fits a daily agent exactly.

Everything below was checked against the Nebius docs (Serverless AI -> Jobs) and
the Token Factory quickstart. Where the console is the source of truth, the step
says so rather than guessing a flag.

## 1. Build and push the image

Build from the repository root (the `Dockerfile` lives there):

```bash
docker build -t ai-job-market-agent:0.1.0 .
```

Push it to a registry your Nebius project can pull from -- Container Registry in
the same project needs no credentials; Docker Hub / GHCR need `--registry-username`
plus a personal access token (or `--registry-secret` with a SecretStash secret).

```bash
docker tag ai-job-market-agent:0.1.0 <registry>/ai-job-market-agent:0.1.0
docker push <registry>/ai-job-market-agent:0.1.0
```

## 2. Put the keys in SecretStash, not in the image

Never bake keys into the image. Create SecretStash secrets whose payload keys are
exactly the environment variable names, then reference them at job creation:

```bash
nebius ai job create \
  --name ai-job-agent \
  --image <registry>/ai-job-market-agent:0.1.0 \
  --env-secret NEBIUS_API_KEY=nebius-api-key \
  --env-secret TAVILY_API_KEY=tavily-api-key \
  --env DIGEST_WEBHOOK_URL=<optional-webhook> \
  --container-command python \
  --args "-m agent run" \
  --timeout 1h \
  --volume storagebucket-<...>:/app/digests:rw \
  --volume storagebucket-<...>:/app/logs:rw \
  --volume computefilesystem-<...>:/app/data:rw \
  --subnet-id <subnet-id>
```

Notes that matter for this project:

* `--volume` keeps `data/`, `digests/` and `logs/` between runs. Without it the
  job starts clean each time, so duplicate detection and run history reset.
* `--env-secret` uses `key=secret_selector`; the key must match a payload key in
  the secret. The same key cannot appear in both `--env` and `--env-secret`.
* `--timeout` minimum is 1h; a run of this pipeline takes seconds to a couple of
  minutes, so 1h is plenty.
* No GPU is needed: screening and summarising run on Token Factory inference, so
  pick a small CPU preset.
* Running on AI Cloud requires an AI Cloud account with payment details on file.
  The Builder Program's current listing grants no AI Cloud credit, so treat this
  deployment as optional: the identical image on cron (crontab.example) on any
  machine you already have is the card-free path.
* The CLI is convenient, but `nebius ai create` walks the same settings
  interactively, and the web console path is **Serverless AI -> Jobs -> Create
  job -> Configuration: Custom**.

## 3. Schedule it daily

Serverless AI jobs are described as one-off **or scheduled** workloads. Set the
schedule in the console (Serverless AI -> Jobs, the schedule field on the job)
or via the CLI option your CLI version exposes -- check `nebius ai job create --help`
in your installed version rather than copying a flag from a blog post.

If you would rather keep the schedule under your own control, both of these work
and are boringly reliable:

* a small always-on VM (or the job container itself) running `cron` with
  [crontab.example](crontab.example) -- one line, `0 7 * * *`;
* a Managed Service for Kubernetes CronJob pointing at the same image.

Whichever you choose, the observable contract is the same: one run per morning,
one digest file, one line in `logs/runs.jsonl`.

## 4. Dress rehearsal

Do one full run in the deployed environment before trusting it unattended, and
read the log line it writes:

```bash
python -m agent check     # tools reachable with the deployed keys?
python -m agent run       # one real pass
python -m agent stats     # status, counts, tokens, credit gauge
```

If `check` passes but `run` reports `status=failed`, the run log and
`logs/runs.jsonl` carry the reason in the `notes` field -- and if
`DIGEST_WEBHOOK_URL` is set, you also get a message, which is the alerting
requirement from the plan's observation section.

## 5. Cost sanity check

A daily run is roughly: 6-12 Tavily searches, and one LLM call per new result
plus one summarising call. At Token Factory's published rate for Llama 3.3 70B
(`$0.13`/M input, `$0.40`/M output) that is well under `$0.50` a month, so the
Builder Program's `$25` Token Factory credit (90-day expiry) outlives the program
terms by a wide margin; the `stats` command prints the running estimate so you
can confirm the trend weekly instead of being surprised. Tavily's card-free
tier of 1,000 searches a month also covers this agent's ~240 on its own.
