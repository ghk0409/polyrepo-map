# 0001. Answer one question, and say what the map cannot see

- Date: 2026-12-29
- Status: accepted

## Problem
Agents that used the map still re-read most of the source. In a private workspace of about 25 repos, 70–85% of what they read was a second search of raw code. The map did not say where it was blind, so they searched everything again. They also read whole index files (about 55 KB) for an answer that fits in 3 KB.

## Options
1. Shrink the Markdown files. Small gain: most of the reading was not the map.
2. Resolve more links statically. Addresses set at deploy time can never be resolved this way.
3. Report the blind spots, and return only the part a question needs.

## Decision
Option 3: `polyrepo-map query`, `index/blind-spots.md`, and a rule in `SKILL.md` for when to stop checking.

## Tried and dropped
- **Printing a shell command that searches newer commits.** It worked, but it put directory names from scanned repos into a command an agent is told to run. The query now searches by itself.
- **Printing the matching line of a newer commit.** A line can hold a password in a URL. The query prints the file and line number only, and skips the files the scan never reads, such as `.env`.
- **No stopping rule.** Agents looped over every branch of every repo and took 10 minutes. With the rule, the same question took 32 and 47 seconds.

## Result
Tokens read per question, base prompt excluded. The answers reached the same conclusions.

| Question | No map | Map only | With `query` (mean of 2) |
|---|---|---|---|
| Who calls this API? | 148k | 114k | 78k |
| Who uses this table? | 69k | 56k | 41k |

The first two columns are single runs, so read this as a direction, not a precise ratio. It was measured before the query searched newer commits by itself. Long-term use in daily work: not measured yet.
