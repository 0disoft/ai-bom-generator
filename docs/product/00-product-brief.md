# Product Brief

Status: Maintained guide

## Purpose

AI-BOM Generator helps maintainers describe the ingredients of an AI model
project in a machine-readable bill of materials.

A collection can describe one model or several related models in a local
project. The CLI hashes selected artifacts, records declared inputs and
exports one or more BOMs. A portable bundle keeps the graph, claims and
observations needed to explain each release. Teams can compose bundles,
compare releases and review policy decisions offline.

Missing evidence stays visible in warnings, coverage and unknown rule
results. A successful integrity check alone does not approve a release.

## Source of Truth

- Product decision: Build a small AI artifact BOM generator, not a compliance platform.
- Related ADR: docs/adr/0001-initial-architecture-boundaries.md

## Required Decisions

- Boundary: CLI and optional GitHub Action collect local project evidence and emit BOM artifacts.
- Data ownership: Callers control their source files, bundles, optional export caches and published reports.
- Failure and recovery behavior: Missing optional metadata is a warning; unreadable required input, invalid config, digest mismatch, or unsupported exporter mapping is a failure.
- Validation needed before merge: VALIDATION.md

## Review Blockers

- The change claims compliance, audit completion, or license approval without external review.
- The change silently drops model, dataset, prompt, eval, or digest evidence.
- The change weakens validation or skips required evidence.
- The change relies on generated, cache, or build output as source truth.
