# Triage evaluation

Reproduce with `python -m tideline evaluate`. Numbers below came from running that command on the code in this repository (Python 3.12, no randomness except fixed seeds).

| Dataset (n) | Method | Service | Category | Severity | Runbook hit@3 (eligible rows) |
|---|---|---|---|---|---|
| hand-written held-out (24) | lexicon only | 100.0% | 83.3% | 100.0% | n/a |
| hand-written held-out (24) | retrieval only | 100.0% | 66.7% | 100.0% | 94.1% |
| hand-written held-out (24) | lexicon + retrieval | 100.0% | 95.8% | 100.0% | 94.1% |
| hand-written, service rarely named (24) | lexicon only | 62.5% | 41.7% | 91.7% | n/a |
| hand-written, service rarely named (24) | retrieval only | 70.8% | 50.0% | 91.7% | 82.4% |
| hand-written, service rarely named (24) | lexicon + retrieval | 75.0% | 50.0% | 91.7% | 82.4% |
| synthetic, service named (500) | lexicon only | 100.0% | 92.4% | 100.0% | n/a |
| synthetic, service named (500) | retrieval only | 93.6% | 52.0% | 100.0% | 86.3% |
| synthetic, service named (500) | lexicon + retrieval | 100.0% | 94.8% | 100.0% | 86.3% |
| synthetic, service not named (500) | lexicon only | 97.0% | 92.4% | 100.0% | n/a |
| synthetic, service not named (500) | retrieval only | 71.0% | 58.8% | 100.0% | 85.7% |
| synthetic, service not named (500) | lexicon + retrieval | 95.2% | 95.6% | 100.0% | 85.7% |

## How to read this

- **Hand-written held-out (24 messages, `tests/data/heldout.csv`)** were written separately from the keyword lexicon and the synthetic generator and were not used to tune either. The single category miss is "The LLM agent responded with a runbook link that gives a 404", labelled `data_quality` and predicted `failure`. With only 24 rows, one message is 4.2 points, so treat these numbers as a sanity check, not a benchmark.
- **Synthetic sets** are produced by `tideline/datagen.py` from hand-written phrases. The lexicon and the generator share an author, so these numbers mostly show the rules are consistent with the generator. They say little about real tickets.
- **Severity is 100% on every set** because the generator inserts the same urgency words that the severity rules look for. That is a circular result, not evidence that severity detection works on real messages.
- **Retrieval helps category, and costs a little service accuracy.** On the synthetic set without service names, lexicon-only gets the service right 97.0% of the time and lexicon + retrieval 95.2%. Retrieval adds votes from general runbooks and from other services that share vocabulary (memory, quota, latency). Category accuracy rises from 92.4% to 95.6% in the same set.
- **Runbook hit@3** counts a hit when one of the top three runbooks has the right category and the right service (or is a general runbook). It is computed only for rows where the library has such a runbook, so it is not comparable across different runbook libraries.

## The harder set (added 2026-12-13)

`tests/data/heldout_hard.csv` has 24 messages written the way people actually complain. They rarely name the service ("exit code 137 halfway through the shuffle", "the 6am pipeline never kicked off") and use symptoms instead of the lexicon's keywords. It was written after the rules and was **not** used to change them.

On it, service accuracy falls to 75% and category accuracy to 50%. `python -m tideline evaluate` prints every miss. The main patterns:

- **Symptom → category needs domain knowledge.** Exit code 137 is an out-of-memory kill (capacity), and a straggler task is skew (performance). Neither contains a keyword the lexicon knows.
- **Category boundaries are fuzzy.** Several misses (capacity vs performance, failure vs performance) are cases a second labeler might also dispute. That's why the real-data plan below asks for two labelers.
- **Severity relies on fixed phrases.** "Reports are empty for the whole org" is a sev1 with none of the `SEV1_TERMS`.

This is the baseline the LLM agent path has to beat before it's worth turning on for triage. The tool-calling agent is used for `/ask` but not yet for classification.

## What would make this a real evaluation

Export a few hundred real, already-resolved support threads, label service, category and severity by hand (two people, measure agreement), keep a test split untouched while tuning, and replace the numbers here.
