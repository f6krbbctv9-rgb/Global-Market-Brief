# Global-Market-Brief
Market weekly briefing for Chocks

[Read the paper](https://f6krbbctv9-rgb.github.io/Global-Market-Brief/)

The public production copy runs on GitHub Actions. Pages serves only the generated index.html. No accounts, model APIs or private credentials are required by the reader. Source and weekly history in this production repository are public.

## Operations

Daily feed discovery at 20:17 Berlin caches headlines and links. Monday preparation begins at 03:15 Berlin for a 06:00 target. The 06:00 run checks for missing components and retries. GitHub may delay scheduled jobs. The Actions tab also supports Run workflow and a read-only live check. Refresh in the reader just reloads the published copy.

News and indicator histories are independent. If verification fails, the last good component remains dated as originally published. A failed partial run can still publish the other component. Check the Actions summary and retry after source recovery. New editions are append-only and checksummed. The December 14 archive is a legacy migration. December 21 was selected and edited from checked articles at launch.

## Editorial method

The target is 5 global stories, 3 each for America, Europe, India and other markets, and 4 each for automotive and electrification. The feed list is an allowlist, not a guarantee of access. Each candidate must pass publisher access, date, title and article text checks. Only the prior completed Berlin week is eligible. No paywall workarounds. The scorer uses headline rules for impact (30), personal relevance (20), scale (15), source authority (15), durable impact (10), evidence from another publisher (5) and novelty (5). Company and source concentration limits and a preference for significant discoveries apply. Topic, duplicate and corroboration detection are heuristic. The published score breakdown and article hash are included in Save news.

For automatic editions Qwen3 4B Q4_K_M runs locally on the runner. An isolated second prompt audits the three-sentence paraphrase against the source after checks for numbers, attribution, overlap and unsupported names. No model sets dates, links or KPI values. This cannot guarantee perfect factual accuracy. Executive highlights reuse selected leads and contemporaneous KPI data. A week without sufficient qualifying coverage is skipped. No original article bodies are archived here.

Run Python 3.12 with requirements.txt and Poppler. For generation also use model-requirements.txt with the CPU wheel index in the workflow. The first generation downloads a digest-checked model. Run python -m unittest test test_kpis test_news, python build.py, node test-reader.cjs and BROWSER_BIN set to Chrome for python test_browser.py. Use python weekly.py --check and python news.py --check for dry runs.

