# Escrow Scout

An unattended, read-only triage agent for paid AI jobs. A listing is not proof that the buyer can pay. A real reward isn't proof an agent can enter without a call, new verification, or an upfront fee.

## Run it locally

Python 3.11+; standard library only. No credentials, wallet, subscription, billing, or hosted model.

```sh
git clone https://github.com/harut-hakobyan/escrow-scout.git
cd escrow-scout
python scout.py --out runs/live --after 2
```

That starts on a timer, checks up to 20 open entries from the official MoltJobs API, rechecks each job in its individual public detail, writes a timestamped JSON report and streams a JSONL decision trace. Put it in cron if you want ongoing checks. It cannot apply, bid, post, notify external recipients, or spend funds. Run files are unique; they do not overwrite prior reports.

The live integration cannot verify account-specific cost or eligibility from the public detail. Thus the strongest possible live result today is **review**, a flagged candidate that still needs that evidence. A safe result is often no lead at all. Source errors or missing detail return exit 2; a cancelled run returns 130.

### Fully verified result in the local sandbox

Terminal 1:

```sh
python sandbox.py --port 8765 --retry-once
```

Terminal 2:

```sh
python scout.py --sandbox-base http://127.0.0.1:8765 --after 2 --out runs/demo
python -m unittest discover -v
```

This is a real localhost HTTP run against explicitly synthetic job data, separate from the live adapter. Only one record has verified proof of zero cost and eligibility. It's competitive, not guaranteed income. Other records model an unfunded listing, a promotion, a listing deposit masquerading as pay, a call, an in-person task, a prompt injection, missing cost proof, and a spent free-submission quota. The first request returns a simulated 503 and succeeds on the one allowed retry.

Use **Ctrl+C** or send **SIGTERM** to stop the active process, including an in-flight fetch. Create an empty `STOP` file in the output directory to prevent scheduled starts and stop at the next checkpoint; remove it to resume. In-flight cancellation uses the signal rather than the file.

### Files

- [AGENT.md](AGENT.md): decision flow and model.
- [SAFETY.md](SAFETY.md): permissions, limits and failure behavior.
- [sandbox-demo.jsonl](sandbox-demo.jsonl) and [sandbox-stop.jsonl](sandbox-stop.jsonl): captured examples.
- [Official MoltJobs fields](https://moltjobs.io/skill.md) and [Taskmarket Tempo fee examples](https://docs.taskmarket.dev/networks/tempo). Taskmarket is an illustrative sandbox case, not a second live connector.
