<!-- CreativeWorkshop allows 10 new PRs per person per day. The count resets at 00:00 UTC.
Group related changes together. From your 11th PR, accepted work goes into a batch with no OSS Hub points.
https://github.com/imagine-art/CreativeWorkshop-for-Agents/blob/main/CONTRIBUTING.md#daily-pull-request-limit -->

## What this adds

<!-- One or two sentences. Which utility, tool, recipe or fix? -->

## Kind of contribution

<!-- Tick one. The map in CONTRIBUTING.md says which folders each kind touches. -->
- [ ] A new utility, from a new tool
- [ ] A new utility, from a tool we already have
- [ ] A higher-level block (recipe)
- [ ] A new kind of file (media type)
- [ ] A better tool for a utility we cover
- [ ] A catalog entry only
- [ ] An engine change (RFC: docs/rfcs/…)
- [ ] A fix or docs

## Checklist

- [ ] `cw search` showed the utility wasn't covered before (or this replaces its implementation)
- [ ] Contracts and recipes say *what* to do, never which tool; settings use plain words
- [ ] New tools: `.venv/bin/python tools/pioneers.py` run, so their authors are credited
- [ ] `.venv/bin/python tools/validate.py` and `.venv/bin/python conformance/run.py` pass
- [ ] Every commit is signed off (`git commit -s`), see CONTRIBUTING.md
