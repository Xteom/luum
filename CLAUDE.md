# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

A web tool where entrepreneurs describe their business in natural language and receive a ranked map of **colonias in CDMX** with a composite score, explained reasons, and data-backed recommendations. The target user knows nothing about data or urban planning.

## Core architecture (three layers)

**1. Interpretation layer** — Claude translates a freeform description ("quiero una ferretería para familias de nivel medio") into measurable variables: SCIAN codes, NSE profile, equipment signals. This runs per-query. Approach: hybrid — use a catalog of ~50 pre-mapped business types for known cases, Claude for edge cases.

**2. Scoring layer** — Each colonia gets a 0–100 composite score from a pre-computed flat table:

```
colonia_id | giro_scian | supervivencia_3yr | flujo_neto | rating_avg |
rating_count | perfil_nse | densidad_competencia | dist_transporte
```

Five weighted components:
- **Demanda real** (DENUE 2016–2025): survival rate + net open/close flow per giro per colonia
- **Demanda potencial** (INEGI Censo 2020): population density, occupied housing, growth 2010→2020
- **Calidad de la demanda** (Google Places API): avg rating + review count per giro per colonia — cached per colonia+giro
- **Público objetivo** (DENUE SCIAN + CDMX open data): NSE inferred from equipment presence (gyms→mid-high, mercados→low-mid, private schools→mid+ families, etc.)
- **Competencia** (DENUE latest snapshot): competitor density per km² with non-linear curve — 0 = unproven market, 3–8 = validated, 15+ = saturated
- **Accesibilidad** (CDMX open data + OSM): distance to Metro/Metrobús/Trolebús; hard penalty >800m from mass transit

**3. Presentation layer** — Choropleth map + lateral ranking of top 5–10 colonias + per-colonia card (score, why yes, why no, one standout fact). Language is 100% human, no technical jargon.

## Data sources & join key

All datasets are preprocessed once and joined by `CVEGEO` (colonia polygon key from INEGI). Sources:
- **DENUE** — INEGI's business directory, snapshots 2016–2025 (free download, static)
- **Censo INEGI 2020** — population, housing, socioeconomic (free, static)
- **CDMX open data** — Metro/Metrobús lines, primary roads, parks (free, static)
- **OSM** — accessibility fallback (free, static)
- **Google Places API** — ratings only; requires live call but cache per colonia+giro to minimize cost

The flat pre-computed table means each user query is just a weighted query + scoring calculation. Claude does not fetch data at query time (except Google Places, which is cached).

## Key design decisions already made

- **Static data** for everything except Google Places ratings (no per-query DENUE/INEGI calls)
- **Rule-based scoring with configurable weights** (no ML until real user feedback exists)
- **Hybrid interpretation**: catalog first, Claude API fallback for unknown business types
- **CVEGEO** is the join key across all datasets — colonia-level granularity
- Competition scoring uses a non-linear (inverted-U) curve, not linear

## SCIAN equipment → NSE signal mapping

| Equipment | SCIAN | NSE signal |
|---|---|---|
| Gyms, specialty cafés | 713940, 722515 | Mid-high, young |
| Private schools | 611 | Families, mid+ |
| Daycare | 624110 | Young families |
| Public markets | 472111 | Low-mid, daily purchase |
| Catholic churches | 813110 | Consolidated community |
| Evangelical churches | 813210 | Popular colonias in transition |
| Parks (CDMX data) | — | Families; quality signals NSE |
