# Fábrica

Hands-off software building for anyone. A director (Claude in the app) plans and reviews the work;
a programmer (Claude Code) writes and tests it; a gatekeeper checks every delivery; and sensitive
changes always wait for your permission. You say what you want, type `/turno`, and try the result.

## Commands

- `/fabrica:instalar` — installs the factory in your project, step by step, in plain language.
- `/fabrica:comprobar` — checks everything is in place and explains how to fix what is missing.
- `/fabrica:actualizar` — brings an installed factory up to date without losing your configuration.
- `/fabrica:invitar` and `/fabrica:unirse` — invite someone to work with you from another computer, and join.
- `/fabrica:portero` — installs, starts, stops or removes the gatekeeper on your computer.

Once installed, your project gets `/turno`, `/siguiente` and `/maraton`.

## Requirements

Python 3.11 or newer, git, GitHub's `gh` tool and Node. The installer checks them and explains how
to install whatever is missing. Built on Eric Risco's harness, which is installed
from its official source.

The full guide is in the repository README. Commands and messages are in Spanish for now.
