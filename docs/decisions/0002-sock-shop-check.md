# 0002. Check the claims on a public polyrepo, and flag addresses built at runtime

- Date: 2026-12-29
- Status: accepted

## Problem
The token numbers in [0001](0001-query-and-blind-spots.md) come from a private workspace, so nobody else can check them. We repeated the test on [Sock Shop](https://github.com/microservices-demo): 9 small repos.

## What it showed first
`query payment` said "0 callers" and gave no hint that `orders` calls it. `orders` joins `"http://"` and `"payment"` in Java at runtime. It also said "0 manifests", because `infra_repos` was empty and nothing had been searched.

## Decision
- When a repo names another one as a plain string and also builds an address at runtime, list it as a place to check. Do not draw it as a link: the scan cannot tell whether the call happens.
- `init` fills in `infra_repos` when a repo deploys at least two others and serves no API. If it is empty, `query` says "not searched" instead of "0".

On two private workspaces (14 and 25 repos) this added 4 and 5 entries, so the answers stay short.

## Result
Tokens read per question, base prompt (33.0k) excluded. Claude Sonnet, three fresh agents per cell, one session, after the fixes above. "With map" includes reading `SKILL.md`.

| Question | No map | With `query` |
|---|---|---|
| Which repos call `payment`? | 14.9k (11.7k–18.2k), 11 s | 7.9k (7.7k–8.0k), 11 s |
| We plan to rename `catalogue`. Who calls it, and which manifests deploy it? | 8.6k (5.9k–10.4k), 15 s | 13.1k (12.5k–13.8k), 18 s |

All 12 answers found the right callers. For the second question every agent also found the Service manifests, which the map does not list.

**In a codebase this small the map does not reliably save tokens.** One search over every repo is already cheap. The second question also names a rename, where `SKILL.md` asks for a wider search on purpose, so the agent paid for both.

## To repeat it
1. Clone `front-end`, `orders`, `carts`, `catalogue`, `user`, `payment`, `shipping`, `queue-master` and `microservices-demo` into one folder, and make a second copy.
2. In one copy, run `polyrepo-map init <folder>` and `polyrepo-map build <folder>/_system-map`.
3. Ask new agents the questions above in each copy. Tell one group to follow `SKILL.md`, and the other not to use the tool.

Commits used: `front-end` 52dee65, `orders` 546a10c, `carts` f4e8005, `catalogue` 925e08e, `user` e1a79e7, `payment` 384e334, `shipping` 9c0fbfa, `queue-master` 7dc3372, `microservices-demo` 9dff06f.

## Not measured
A large public polyrepo. We do not know at what size the map starts to pay off.
