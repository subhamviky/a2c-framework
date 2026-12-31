# 0014. Names follow Python and Java style

Date: 31 December 2026
Status: Accepted

## Context
The convention offered two built-in name sets: `e2a-default` (Python, with the same words in camelCase for Java) and a second one that put a role prefix before every name. The second one follows neither language's usual style, and added eight roles that only it used.

## Decision
The owner decided on 31 December 2026 that names follow Python and Java style only. The second profile and its eight roles are removed. `e2a-default` and `custom` stay.

## Consequences
- A file or request that names the removed profile or one of its roles is refused with the list of what is allowed.
- A breaking change for such a project. No service of the portfolio used the profile.
- Earlier records and changelog entries keep its name.
