# Personal information agent (prototype)

An agent that one person runs on their own computer. It searches public sources, answers in separate claims, checks each claim against the source it cites, and suggests what to read next using preferences the user can see and edit. It is built with [AdalFlow](https://github.com/SylphAI-Inc/AdalFlow).

Version 0.1 is a working prototype, not a finished product. It has been tested only on the small sets described below, and no outside users have tried it.

## What it does

1. **Search.** Finds pages on Wikipedia and, for research topics, abstracts on arXiv.
2. **Answer.** A language model writes up to five short claims, each citing the passages it used. If the passages do not contain the answer, it says so.
3. **Check.** Fixed rules run first: a claim must cite a real passage, and every number in it must appear there. The model then judges support and must copy a quotation, which has to occur in the passage. A claim that fails any step is marked as not verified, with the reason.
4. **Recommend.** Orders the pages it found by relevance and by the user's saved preferences, and says which preference affected each one.
5. **Count the cost.** Reports tokens, model calls, time and any API fee for every answer.

Image questions and a phone version are not part of this release.

## Run it

You need Python 3.11 or 3.12, [Ollama](https://ollama.com) and about 6 GB of GPU memory.

```bash
ollama pull qwen2.5:7b-instruct
ollama pull nomic-embed-text
python3.12 -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]"

pia ask "Who deciphered Linear B?"
pia memory add "birdwatching"            # prefer
pia memory add "celebrity news" --weight -1   # avoid
pia memory show
pia memory remove 1
pia serve                                # web page at http://127.0.0.1:8791
```

Set `PIA_MODEL` to use another Ollama model. `PIA_PRICE_IN` and `PIA_PRICE_OUT` (USD per million tokens) turn token counts into a fee if you use a paid model.

## Your data

- Preferences are stored in `data/memory.json`, a plain file. Nothing is saved to it unless you add it.
- Preferences affect the reading order only. They are not sent to any source and are not shown to the model that writes the answer.
- The question and one search phrase derived from it are sent to Wikipedia and sometimes arXiv.
- Each run is logged to `data/runs.jsonl` on your computer. Delete the file to clear the history. Pages already fetched are kept in `.cache/`.

## Evaluation

Run on 23 December 2026 with `qwen2.5:7b-instruct` on one 8 GB consumer GPU. Ten questions were used for development and 30 were held out. The code and questions were hashed before any held-out result was produced (`eval/results/frozen_before_test.txt`), and the held-out set was run once. All outputs are in `eval/results/`.

| Held-out test | Result |
|---|---|
| Full agent: correct first claim | 29 of 30; the other was declined, none was wrong |
| Same model without search | 27 of 30 |
| Full agent: correct first claims the checker failed to verify | **7 of 29** |
| Checker alone, given a passage: false claims flagged | 30 of 30 (10 by the number rule, 20 by the model) |
| Checker alone, given a passage: true claims passed | 29 of 30 |
| Reading order: top-3 places that fit the stated preference | 33 of 48; 24 of 48 by popularity or by relevance alone |
| Mean tokens per answer | 2,022 |
| API fee | $0, because the model runs locally |

What these numbers do and do not show:

- **Search did not clearly improve accuracy.** The difference is two questions out of 30. Most questions are well-known facts that the model already answers without search. What the agent adds here is a source and a check for each claim.
- **The checker raises too many false alarms.** In the full agent it failed to verify 7 of 29 correct answers. In five of them it returned no quotation that could be found in the source. In the other two the model wrongly said the source contradicts the claim. On the development set the count was 1 of 10. Nothing was tuned after seeing the held-out result.
- **The checker can also be too lenient.** On a development question it accepted "the design was selected in a competition held … on 13 September 1955", although the source says the competition was launched that day. The false claims in the checker test were written for the test and are plainly wrong, so 30 of 30 does not predict performance on subtle errors.
- **The checker is not independent.** The same model writes and checks the answer.
- **The ranking test is constructed.** It uses eight ambiguous words, each with two opposite preferences, so any order that ignores preferences averages exactly half. It shows that a preference changes the order in the intended direction, not that readers prefer the result. A weak match can still be given as a reason: in one manual run, a recommender-systems paper was described as matching "spacecraft and space missions".
- **Scoring is simple.** Answers are scored by string match on the first claim. The questions, claims and labels were drafted with AI assistance and have not yet been reviewed by a person. There was no human rating.
- **Timing is not reliable.** Mean model time was 22.8 s per answer on the held-out set and 6.7 s on the development set. Other programs were using the GPU, so neither is a clean measurement.

Changed after the held-out run: the default port, the message shown when a port is busy, the command-line label for a claim that fails the check, and this README. The same label was reworded on the web page while the run was in progress. None of these affects the evaluation. `pia/cli.py` and `pia/web.py` therefore no longer match the recorded hashes.

To repeat it:

```bash
export PIA_WIKI_GAP=6    # stay within Wikipedia's limit for anonymous clients
for part in fetch baseline ranking checker agent; do python eval/run.py $part test; done
```

Wikipedia changes over time, so a later run may read different revisions. The revision used is recorded with each result.

## Screenshots

A saved preference changes the reading order, and the reason is shown:

![Answer with a supporting quotation and a reading list ordered by a saved preference](docs/preference.jpg)

A preference that does not fit the question is not used:

![Answer about the Sydney Opera House with a reading list ordered by relevance only](docs/unrelated-preference.jpg)

A false alarm: the answer is correct and the source supports it, but the check failed:

![Correct answer about Linear B marked as not verified against source](docs/not-verified.jpg)

## Source text

Files in `eval/results/` contain short passages from Wikipedia, identified by question and page revision. That text is available under [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/) and is not covered by the MIT License that applies to the code.

## Tests

```bash
python -m pytest
```
