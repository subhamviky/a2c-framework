# Design documents

<!-- e2a-docs-link -->
**Documentation:** [Enterprise-to-Agentic (E2A) Framework Documentation](https://subhamviky.github.io/e2a-docs/) · [Build a service (AI-DLC, P0, G2C, A2C)](https://subhamviky.github.io/e2a-docs/build/) · [Build manual (PDF)](https://github.com/subhamviky/e2a-docs/blob/main/pdf/E2A_Build_Manual.pdf)
<!-- /e2a-docs-link -->

Detailed HLD and LLD documents for the frameworks in this repository. Each folder holds the document as Markdown, its diagrams (PNG images plus PlantUML and Graphviz sources) and a PDF copy. They describe v1.21.0.

| Folder | Framework | Read it for |
|---|---|---|
| [`p0/`](p0/P0_FRAMEWORK_DESIGN.md) | P0 — Project Bootstrap | `BaseProjectBootstrapper`, the 16-step scaffold, the `dev_request` hand-off |
| [`g2c/`](g2c/G2C_FRAMEWORK_DESIGN.md) | G2C — Generator-to-Class | `BaseGeneratorAgent`, abstract and inherited generators, the critic, the workflow and router |
| [`a2c/`](a2c/A2C_FRAMEWORK_DESIGN.md) | A2C — Architecture-to-Code | `SDLCAssistantAgent`, the specialist agents, `CodeCriticAgent`, `SDLCWorkflow` |

The family-level document that ties these together with E2A and AI-DLC is in the `e2a-framework` repository under `docs/design/system/`.

The Python files remain the reference for line-level detail.

## PDF copies and diagrams

The images and PDFs are built from the present sources and Markdown with `tools/build_docs.py` of [e2a-framework](https://github.com/subhamviky/e2a-framework); [`docs/pdfs.json`](../pdfs.json) lists the PDFs. After a change, from a checkout of e2a-framework:

```bash
python tools/build_docs.py ../a2c-framework          # --check says whether a PDF lacks text of its Markdown
```

## Current developer consumption

The P0, G2C and A2C HLD/LLD documents describe v1.21.0; the A2C document also describes the v1.22.0 convention check. For the commands and
their options, use the [framework reference](../A2C_FRAMEWORK_REFERENCE.md); for
the versions of the dependencies, the [package manifest](../../pyproject.toml).

P0 lays out the project and manifest, G2C generates inherited classes and
contracts, and A2C generates SDLC artifacts for review. AI-DLC coordinates
these steps and verifies the resulting project. Interactive investigation
uses authorized snapshot reads through the same host. A reviewed material
change delegates to the existing change command. Repository state, exact
specification and workflow evidence remain authoritative across turns.
