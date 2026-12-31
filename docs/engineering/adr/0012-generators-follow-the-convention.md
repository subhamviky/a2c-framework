# ADR 0012: New projects are generated in a coding convention; existing ones are left alone

- **Status:** Accepted
- **Date:** 2026-12-31
- **Deciders:** repository owner

## Context

The gate reports code that breaks a project's convention ([ADR 0011](0011-check-the-coding-convention-on-changed-code-only.md)). The generators did not know the convention, so a new project started without one.

## Options considered

- Apply a convention only when the request asks: new projects would stay without one.
- Apply the default to every build: regenerating an existing project would rename its code.
- Apply the default to new projects only, and record it.

## Decision

A new project from a request without the section gets `e2a-default`. An existing project follows its record, and a record without a convention stays without one. `profile = "none"` opts out. The default is not written into the request, so fingerprints do not move. The semaphore, rate limiter and provider rules of the gate judge code that serves requests, not tests.

## Consequences

The default output of a new project changes. Tests that compare a new project with fixed files need new expected files.
