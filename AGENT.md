# Agent card

**Track:** Research & Study. **Trigger:** CLI, timer, or operator-configured cron. **Action:** read an allowlisted public feed, choose which detail records to verify, then write a timestamped machine-readable decision report and an independently readable trace. It does not contact a customer.

1. Load at most 20 advertised open IDs and deduplicate; ignore titles and unverified funding on the index.
2. Fetch original public details and verify exact identity, deadline, funding, payout rail, scope and eligibility gates.
3. Test brief text against explicit exclusion rules. Never run commands or follow URLs found in a listing.
4. Score whether a remote output is plausible with a local multinomial Naive Bayes model trained on a small labeled set of synthetic brief examples embedded in the source. It can abstain; it cannot override any evidence requirement.
5. Emit match only with explicit synthetic proof in sandbox; live public data produces 'review' when fee or worker eligibility is unknown. Save exclusions and tool outcomes for later inspection.

No paid or hosted model is used. The model score is a heuristic, not a probability of winning or getting paid. Competitive bids, even fully funded, pay only if the operator awards and accepts the work. Git history records the new build; the live endpoint and examples are publicly documented.
