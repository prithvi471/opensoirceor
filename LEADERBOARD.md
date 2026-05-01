# Aegis PM — Eval Leaderboard

Generated from: `eval/results.json`, `eval/results_local.json`, `eval/results_rules.json`
Cloud eval ran at: 2026-05-01T08:09:31.022400Z
Local eval ran at: 2026-04-29T11:07:07.631132Z
Rules-only eval ran at: 2026-04-29T09:46:38.104446Z

## Summary

| Mode | Pass rate | Mean score | Latency (50 fixtures) | Cost / eval |
|---|---|---|---|---|
| Cloud (OpenRouter) — `minimax/minimax-m2.5:free` | **78%** | 47.4/100 | 8000.0s (160.0s/fixture) | $0.00 (cloud free tier) |
| Local (Ollama llama3.1:8b) | **84%** | 57.2/100 | 20954.6s (419.1s/fixture) | — |
| Rules-only — `regex+heuristics_v1` | **82%** | 55.2/100 | 0.2s (0.0s/fixture) | $0.00 (no API call) |

## Per-fixture comparison

`✓` = score within expected band ±5; `✗` = outside band; `-` = mode not run.

| Fixture | Expected | Cloud (LLM) | Local (Llama) | Rules-only |
|---|---|---|---|---|
| `A01_incomplete_stub.v0` | 0-24 | ✓   9 | ✓  17 | ✓   1 |
| `A01_incomplete_stub.v1` | 0-24 | ✓   6 | ✓  13 | ✓   1 |
| `A01_incomplete_stub.v2` | 0-24 | ✓   9 | ✓  18 | ✓   1 |
| `A01_incomplete_stub.v3` | 0-24 | ✓  11 | ✓  17 | ✓   1 |
| `A01_incomplete_stub.v4` | 0-24 | ✓   9 | ✓  13 | ✓   1 |
| `A02_poor_vague_throughout.v0` | 25-39 | ✓  22 | ✓  23 | ✓  27 |
| `A02_poor_vague_throughout.v1` | 25-39 | ✗  18 | ✓  22 | ✓  27 |
| `A02_poor_vague_throughout.v2` | 25-39 | ✓  22 | ✓  22 | ✓  27 |
| `A02_poor_vague_throughout.v3` | 25-39 | ✓  25 | ✗  18 | ✓  27 |
| `A02_poor_vague_throughout.v4` | 25-39 | ✓  21 | ✓  22 | ✓  27 |
| `A03_weak_basic_structure.v0` | 40-54 | ✓  43 | ✓  59 | ✗  61 |
| `A03_weak_basic_structure.v1` | 40-54 | ✓  47 | ✓  51 | ✓  54 |
| `A03_weak_basic_structure.v2` | 40-54 | ✓  41 | ✓  57 | ✓  55 |
| `A03_weak_basic_structure.v3` | 40-54 | ✗   0 | ✗  62 | ✓  55 |
| `A03_weak_basic_structure.v4` | 40-54 | ✓  44 | ✓  57 | ✓  54 |
| `A04_adequate_most_sections.v0` | 55-69 | ✓  65 | ✗  82 | ✗  80 |
| `A04_adequate_most_sections.v1` | 55-69 | ✓  68 | ✗  78 | ✓  69 |
| `A04_adequate_most_sections.v2` | 55-69 | ✓  71 | ✗  82 | ✓  74 |
| `A04_adequate_most_sections.v3` | 55-69 | ✓  66 | ✗  82 | ✓  69 |
| `A04_adequate_most_sections.v4` | 55-69 | ✓  71 | ✗  82 | ✓  69 |
| `A05_strong_evidence_backed.v0` | 70-84 | ✓  86 | ✓  85 | ✗  96 |
| `A05_strong_evidence_backed.v1` | 70-84 | ✓  88 | ✓  88 | ✗  96 |
| `A05_strong_evidence_backed.v2` | 70-84 | ✓  83 | ✓  84 | ✗  96 |
| `A05_strong_evidence_backed.v3` | 70-84 | ✗   0 | ✓  85 | ✗  91 |
| `A05_strong_evidence_backed.v4` | 70-84 | ✓  84 | ✓  85 | ✓  79 |
| `A06_exceptional_executive_ready.v0` | 85-100 | ✓  91 | ✓  89 | ✓  98 |
| `A06_exceptional_executive_ready.v1` | 85-100 | ✓  93 | ✓  88 | ✓  98 |
| `A06_exceptional_executive_ready.v2` | 85-100 | ✗   0 | ✓  90 | ✓  87 |
| `A06_exceptional_executive_ready.v3` | 85-100 | ✓  97 | ✓  92 | ✓  93 |
| `A06_exceptional_executive_ready.v4` | 85-100 | ✓  91 | ✓  89 | ✓  92 |
| `A07_finserv_mnpi_aware.v0` | 70-84 | ✓  80 | ✓  86 | ✓  77 |
| `A07_finserv_mnpi_aware.v1` | 70-84 | ✓  81 | ✓  86 | ✓  77 |
| `A07_finserv_mnpi_aware.v2` | 70-84 | ✓  80 | ✓  84 | ✓  77 |
| `A07_finserv_mnpi_aware.v3` | 70-84 | ✓  80 | ✓  79 | ✓  72 |
| `A07_finserv_mnpi_aware.v4` | 70-84 | ✓  78 | ✓  86 | ✓  71 |
| `A08_it_services_engagement.v0` | 55-74 | ✗  49 | ✗  45 | ✓  58 |
| `A08_it_services_engagement.v1` | 55-74 | ✗   0 | ✓  58 | ✓  53 |
| `A08_it_services_engagement.v2` | 55-74 | ✓  54 | ✓  54 | ✗  40 |
| `A08_it_services_engagement.v3` | 55-74 | ✓  59 | ✓  50 | ✓  53 |
| `A08_it_services_engagement.v4` | 55-74 | ✓  56 | ✓  59 | ✓  52 |
| `A09_startup_lean_one_pager.v0` | 50-70 | ✓  66 | ✓  68 | ✓  75 |
| `A09_startup_lean_one_pager.v1` | 50-70 | ✓  61 | ✓  64 | ✓  72 |
| `A09_startup_lean_one_pager.v2` | 50-70 | ✓  62 | ✓  66 | ✓  75 |
| `A09_startup_lean_one_pager.v3` | 50-70 | ✓  58 | ✓  71 | ✓  75 |
| `A09_startup_lean_one_pager.v4` | 50-70 | ✓  62 | ✓  64 | ✓  71 |
| `A10_feature_list_disguised.v0` | 20-40 | ✗  11 | ✓  17 | ✓  15 |
| `A10_feature_list_disguised.v1` | 20-40 | ✗  13 | ✓  17 | ✗   9 |
| `A10_feature_list_disguised.v2` | 20-40 | ✗  13 | ✓  18 | ✓  15 |
| `A10_feature_list_disguised.v3` | 20-40 | ✗  11 | ✓  19 | ✗   3 |
| `A10_feature_list_disguised.v4` | 20-40 | ✗  14 | ✓  17 | ✓  15 |
