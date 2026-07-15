# Job Search Ops Pipeline

I was checking five job boards by hand every morning. RemoteOK, Remotive, We Work Remotely, Himalayas, Jobicy, tab through each one, skim for anything AI/ML or automation-shaped, ignore the ones I'd already seen yesterday. That's not job searching. That's an unpaid second job, and it was eating the first hour of my day before my actual search even started.

So I built a pipeline that does it instead. Every morning at 8am, it pulls listings from all five sources, scores them against the two role types I'm actually targeting, throws out anything I've already seen, and sends the rest straight to my Telegram with a working apply link. I don't open a single tab anymore.

This document covers what it does, how it's built, and what it took to get it working, because the second part turned out to be more instructive than the first.

## What it actually does

Five sources, one scoring pass, one delivery channel:

- **RemoteOK, Remotive, We Work Remotely** via their public APIs and RSS feeds
- **Himalayas and Jobicy** added later once I realized the first three weren't giving me enough volume

Every title gets scored against a tiered set of patterns. AI/ML engineering roles score 90, automation engineering roles (Automation Engineer, RPA Developer, Workflow Automation, Process Automation) score 88, generative AI adjacent roles score 75, GTM/integration-engineer roles score 65, content strategy roles score 55. Anything scoring 70 or above gets a Telegram message. Anything below just sits in the database, logged but silent, in case I ever want to widen the net and look back.

The scoring isn't a keyword list you match verbatim. It's regex with word boundaries, matching on domain terms plus role terms separately, so "Artificial Intelligence Engineer," "AI/ML Developer," and "Automation Engineer" all catch correctly without me having to spell out every possible phrasing by hand. I learned the hard way that a plain substring match on "ai" will happily match inside "email," so the word-boundary part isn't optional polish, it's the difference between a working filter and a broken one.

Dedup runs off a Postgres unique constraint on each listing's source ID. Rerun the whole pipeline twice in a row and the second run does nothing new, because everything's already been seen. That sounds obvious until you've built the version that doesn't do this and gotten the same job alert four days running.

## How it's put together

Think of it like a restaurant kitchen. n8n is the expediter, the person calling out orders, tracking what's done, deciding what goes out and when. It doesn't cook anything itself. The FastAPI service is the line cook, it does the actual work of pulling listings and scoring them. Postgres is the ticket rail, the record of what's been made and what's still pending. Telegram is the server carrying the plate to the table.

n8n (schedule, orchestration, retry logic, routing)
→ FastAPI service (fetches + scores listings from 5 sources)
→ Postgres (dedup, run log, dead-letter queue for failures)
→ Telegram (delivery, with clickable apply links)

Three containers, one `docker compose up` to stand the whole thing up locally.

I deliberately split the fetching and scoring logic into its own service instead of writing it inline inside n8n. That's not just tidiness. It's the same shape I'd use for a document-processing pipeline or a CRM sync at an actual job: the orchestration layer handles scheduling and retries and branching, and a purpose-built service handles the domain logic. If I want to add a sixth job source next month, I touch one Python file and nothing else. The pipeline doesn't need to know or care.

## The part that actually took the time

The architecture diagram above took maybe twenty minutes to design. Getting it to actually run took most of a day, and every single wall I hit taught me something I wouldn't have learned from a tutorial that hands you a working docker-compose file.

**Disk space killed the first build, and Docker didn't say so directly.** The error was a cryptic layer-extraction failure, not "you're out of space." Checked `df -h`, found 305MB free out of 233GB, cleared out a stack of old installer files I'd forgotten were sitting in Downloads. Lesson: when an error message doesn't make sense, check the boring stuff before the interesting stuff.

**n8n disables its Execute Command node by default now**, and for a real reason, letting anyone with workflow-edit access run arbitrary shell commands is a legitimate risk in shared environments. Rather than force it back on, I rebuilt the fetch step as an HTTP call to a proper service. Turned out to be the better call anyway, not just a workaround.

**Trying to patch that by installing Python into n8n's own container hit a second, harder wall.** The official n8n image is now a Docker Hardened Image, which means no package manager at all, on purpose. You cannot apk install your way into it. That's what actually forced the FastAPI-service split, which is the architecture decision I'd defend in an interview as the right one regardless of how I arrived at it.

**Unescaped SQL broke on the first title with a space in it.** `AI Automation Engineer` got interpreted as two bare column references instead of a string, because I hadn't wrapped it in quotes. Small thing, but it's the exact shape of bug that becomes a SQL injection vulnerability if you don't fix the underlying habit, not just the one query.

**n8n's own parameterized-query feature has a real bug**: the comma-separated Query Parameters field breaks silently when any value itself contains a comma, and job titles with parentheticals do this constantly (`Infrastructure Automation Engineer (PowerShell, DSC & DevOps)` is a real listing that hit this). Confirmed it was a known, open issue, not my mistake, then worked around it by escaping values manually inside the query text instead of trusting that field.

**A default batching setting quietly merged twenty separate database inserts into one opaque batch call**, which meant every "success" I was seeing was real but useless, I wasn't getting back the actual inserted rows, just a generic confirmation. Caught it by checking Postgres directly instead of trusting n8n's own "workflow executed successfully" banner, which turned out to mean "didn't crash," not "did what I expected."

None of these were exotic problems. They're the kind of thing that shows up in real operational work and never shows up in a course, because a course hands you a docker-compose file that already works.

## Stack

n8n, PostgreSQL, FastAPI, Docker Compose, Python, Telegram Bot API.

## Running it yourself

```bash
docker compose up -d --build
```

Import `workflows/job-search-pipeline.json` into n8n, wire up a Postgres credential and a Telegram bot token through BotFather, and it runs on its own from there. Full setup notes, including the exact commands I used to debug each of the issues above, are in `SETUP.md` if you want the blow-by-blow instead of the summary.
