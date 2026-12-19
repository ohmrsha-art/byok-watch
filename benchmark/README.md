# Can a better diagnostic rule help?

This experiment scores **100 distinct, closed GitHub issues** involving user keys, operator-configured deployments, compatible APIs and local endpoints. It asks whether a developer who already knows the reported symptoms can choose a better next investigation. The [separate SDK experiment](../lab/README.md) asks which of those observations a real client can collect.

## Reproduce the results

From the repository root, use Python 3.10 or later. No dependencies or network access are required.

```sh
python3 benchmark/run.py
python3 benchmark/run.py --export build/issue-scores
```

The optional export creates a new directory containing pilot.csv, holdout.csv, summary.json and comparison.json. The runner verifies locked input digests, the selection constraints, disjoint issue URLs, independence from issue metadata at prediction time and exact agreement with the saved summaries. A mismatched file causes an error.

## Results

| Measure | Pilot | Holdout |
|---|---:|---:|
| Reports with supporting follow-up | 33 / 50 | 42 / 50 |
| Opening evidence only | 9 / 50 | 3 / 50 |
| Inconclusive | 8 / 50 | 5 / 50 |
| Basic recommendations accepted | 16 / 33 | 13 / 42 |
| Basic plus two comparisons accepted | 21 / 33 | 19 / 42 |
| Richer recommendations accepted | 29 / 33 | 29 / 42 |
| Richer beat basic with supporting follow-up | 13 / 50 | 16 / 50 |
| Same, excluding code analysis and fixtures | 7 / 50 | 9 / 50 |
| Same, also beating the two-comparison alternative | **4 / 50** | **5 / 50** |

A match means the suggested next step was among the acceptable investigations. Several recommendations can receive credit. A confirmed incident can still be a miss for every method. None of the previously accepted basic recommendations became a miss on these follow-up cases. Overall coverage among those cases fell from 29/33 to 29/42.

The final three rows are nested. Each row removes cases from the previous one while keeping the original denominator. The combined nine cases are the input to [the integration experiments](../lab/README.md). The [paired comparison](comparison.json) lists case IDs and exploratory subsets. All five holdout wins survived restricting the analysis to openings after the pilot cutoff. None came from the ten holdout reports selected by the literal BYOK title query.

### What each method knows

1. **Basic** uses the HTTP status and normalized error text from the failing operation, including local exceptions when available. This is a stronger control than an unauthenticated connectivity check.
2. **Two comparisons** adds configured versus effective destination and provider versus imported model metadata. This alternative was devised during the pilot and frozen for the holdout. The output labels it DIY.
3. **Richer** also considers selected versus serialized options, key selection, successful comparisons, stream state and local startup. Access to additional data is part of the comparison.

For instance, a provider that explicitly names an unsupported field already tells the developer where to look. A credential that verifies during setup but fails in a worker can warrant checking whether the agent used the same key. When two suggestions are equally useful, the richer recommendation earns no extra credit.

## Data and selection

The snapshot was prepared on 19 December 2026. Each sample contains ten issues from each of five title searches. The terms in order were BYOK, OpenAI compatible, Azure OpenAI, custom provider and API key. Searches targeted closed, bug-labelled issues with a comment. Screening for relevant LLM access failures was manual. This is a purposive sample, with no weighting by actual customer frequency.

- **Pilot.** The search window ran from January 2025 through October 2026. The selected issues opened from 8 September through 31 October 2026 across 44 repositories. The pilot informed the rules.
- **Holdout.** The [original protocol](protocol.md) excluded 1,099 prior candidate URLs by digest. Of the 50 selected issues across 39 repositories, 44 opened from 1 November through 12 December 2026. One BYOK and five Azure cases were previously unseen reports from the older window ending 31 August. The holdout reused both original scoring files without edits.
- **Judgment.** One reviewer manually encoded opening evidence before reviewing comments and linked changes. Descriptions can already contain diagnoses. The reviewer knew the rubric. Later evidence includes targeted fixes, retests and substantive replies, sometimes automated. It does not guarantee independent reproduction.
- **Scope.** Related issues can originate from the same customer or application. A case can require real host instrumentation even after excluding source and fixture records. A closed bug is not evidence of purchase intent.

### Inspect a case

| File | Contents |
|---|---|
| [Pilot signals](frozen/signals.json) · [Holdout signals](signals.json) | Short paraphrases and the structured observations passed to the diagnostic functions |
| [Pilot references](frozen/reference.json) · [Holdout references](reference.json) | Issue links, acceptable actions, evidence grades and reviewer rationale |
| [Selection](sample.json) · [Exclusion hashes](exclusions.sha256) | Holdout URLs and digests of lowercased canonical issue URLs excluded before the draw |
| [Rules](frozen/diagnose.py) · [Evaluator](frozen/evaluate.py) | Archived code used for both samples |
| [Lock sequence](timestamps.txt) | Local UTC entries for plan, selection, observations, labels and first scoring run |

For a historical smoke test run `uv run python -m benchmark.replay`. These seven synthetic fixtures and their healthy counterparts construct their own observations. They are separate from the automatic SDK experiment.

The optional [search script](search.py) queries public GitHub data and creates a private cache. The original holdout pages were `1a1 1b1 2a1 3a1 3b1 4a1 5a1`. Search order and issue state may change. Never commit downloaded issue bodies or raw logs. Use the included inputs for repeatable scoring.
