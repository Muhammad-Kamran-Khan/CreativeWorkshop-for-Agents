# Maintainer Scoring Guide

The single org-wide scoring and labeling guide for all `imagine-art` repositories lives in [imagine-art/.github/MAINTAINERS.md](https://github.com/imagine-art/.github/blob/main/MAINTAINERS.md).

## Applying the [daily pull request limit](../CONTRIBUTING.md#daily-pull-request-limit)

Count each contributor's PRs in this repository by the time they opened them, in UTC.
Updates to an existing PR don't count. The first 10 follow the usual scoring rules.

From the 11th PR that day, review and test each change before grouping accepted work
in a separate batch. Link the source PRs, preserve the original commits where possible,
and verify contributor credits after merging.

Before merging, apply `no-points` to **each over-limit PR and the batch PR**. Replace
any existing impact tier on those PRs. OSS Hub scores merged PRs individually, so
labeling only the batch would leave the source PRs eligible for points.
