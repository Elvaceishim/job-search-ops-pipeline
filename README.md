# Job Search Ops Pipeline — Project 1

A self-hosted n8n workflow that replaces the launchd job-digest script with
a properly engineered pipeline: idempotent, retryable, and auditable.

## What this proves (map it to interview language)

| Postings said | This project has |
|---|---|
| "workflow automation platforms (n8n, Make, Zapier)" | Full n8n workflow, not a screenshot — real JSON you can import and run |
| "APIs, webhooks, integrations" | Slack API, Postgres, command execution wired together |
| "error handling", "reliability" | Dead-letter table, retry-on-fail with backoff on every I/O node |
| "SQL / data handling" | Postgres schema with dedup, status tracking, audit log |

## 1. Start the stack

```bash
cd jobsearch-automation
docker compose up -d
```

This starts Postgres (with the pipeline tables already created from
`db/init.sql`) and n8n at http://localhost:5678. First visit will ask you
to create a local owner account — that's normal, it's local-only.

## 2. Set up credentials in n8n

- **Postgres**: Settings > Credentials > New > Postgres.
  Host `postgres`, DB `n8n`, user `n8n`, password `n8n_local_pw`, port `5432`.
  (Note: host is `postgres`, the Docker service name — not `localhost`,
  since n8n reaches it over the Docker network.)
- **Slack**: you'll need a Slack app with a bot token and `chat:write`
  scope. If you don't want to set up Slack right now, swap the "Send Slack
  Digest" node for an Email (SMTP) node — same idea, different output.

## 3. Import the workflow

In n8n: Workflows > Import from File > select
`workflows/job-search-pipeline.json`.

## 4. Wire in your real script

`scripts/job_digest.py` is a stub with two fake listings, just so you can
test the full pipeline before touching your real logic. Once you've run it
once successfully, replace `fetch_listings()` with your actual
`~/jobdigest/` code — keep the same output contract (see the docstring).

The docker-compose mounts `./scripts` into the n8n container at `/scripts`,
so the Execute Command node can reach it without any path juggling.

## 5. Run it manually first

Don't wait for 8am. Open the workflow and click "Execute Workflow" to run
it once by hand. Watch it move through each node — this is where you'll
actually learn the platform's execution model, not from reading docs.

Then check what landed in Postgres:

```bash
docker exec -it jobsearch-automation-postgres-1 psql -U n8n -d n8n \
  -c "SELECT title, company, match_score, status FROM job_listings ORDER BY first_seen_at DESC;"
```

## 6. Prove the idempotency (this is the part that actually matters)

Run the workflow a second time immediately, without changing anything.
Query `job_listings` again — row count shouldn't change, and you shouldn't
get a second Slack message for the same listings. That's the
`ON CONFLICT (source_id) DO NOTHING` doing its job. This is the single
detail worth walking an interviewer through: most beginner automations
will happily spam the same alert on every rerun. Yours won't.

## 7. Prove the failure path

Temporarily break something on purpose — rename `job_digest.py` so the
Execute Command node fails — and rerun the workflow. Confirm a row appears
in `pipeline_dead_letter` with the error captured. Then put the script
back. This 5-minute exercise is what "designed for failure" actually looks
like in practice, versus just claiming it in a README.

## 8. Turn on scheduling

Once steps 5–7 all check out, toggle the workflow to Active in the n8n UI.
It'll now run on its own at 8am daily — you can retire the launchd job.

## What to write up afterward

For your portfolio README / LinkedIn post on this project, the honest
narrative arc is: *had a working script, but it had no memory (would
re-notify forever) and no failure visibility (would just silently stop
if a source changed its page structure) — rebuilt it as an orchestrated
pipeline with dedup state and a dead-letter queue.* That's a real
engineering upgrade, not a tool swap, and it's the story that actually
answers "why did you rebuild something that already worked."

## Next: Project 2

Once this is running cleanly for a few real days, we move to the
invoice/AP automation project — same principles (idempotency, retry,
audit trail), applied to a domain with genuine business stakes instead
of a personal script.
