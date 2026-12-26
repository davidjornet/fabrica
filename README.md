# Fábrica

> 🇪🇸 [Versión en español](README.es.md)

Hands-off software building for anyone. You say what you want to build; two AIs write it, test it
and review it on their own. You decide, and you try the result.

Made by [David Jornet](https://davidjornet.com). Free and open source. Built on top of Eric Risco's
harness (see [CREDITS.md](CREDITS.md)).

## How it works

```
        YOU                   say what you want to build
        │
   THE DIRECTOR               Claude in the app: plans the work and reviews it
        │
   THE MAILBOX                a folder on your computer with orders and replies
        │
 THE PROGRAMMER               Claude Code: writes the code and the tests
        │
 THE GATEKEEPER ─────────►    SENSITIVE CHANGES wait for your permission
        │                     (automatic checks, at no cost)
     GITHUB                   stores what has been approved
```

The loop repeats by itself, delivery after delivery. When the gatekeeper gives the green light, the
director reviews, approves, and leaves the next order in the mailbox.

**Your part is three things:** tell the director what you want, type `/turno`, and try the result
when a block of work is finished.

## What you need

- A computer (tested on Mac).
- A [Claude](https://claude.ai) account with Claude Code and the desktop app.
- A free [GitHub](https://github.com) account.

You don't need to know how to code. The installer checks your computer and tells you what is
missing.

## Install

1. Open Claude Code inside your project folder (it can be empty).
2. Type these two lines, one after the other:

   ```
   /plugin marketplace add davidjornet/fabrica
   /plugin install fabrica@davidjornet
   ```

3. Type:

   ```
   /fabrica:instalar
   ```

The installer asks one question, in plain language: what you want to build. It decides everything
else with the recommended option and tells you. At the end it runs a real test and tells you whether it works.

## Use

| What you want | What you type | Where |
|---|---|---|
| Ask for something new | What you want, in your own words | The «Director» thread of your project (Claude app) |
| Put the factory to work | `/turno` | Claude Code |
| Put a second programmer to work | `/turno 2` | Another Claude Code window, same folder |
| See what it is doing | Open `.fabrica/estado.md` | Your project folder |
| Check everything is fine | `/fabrica:comprobar` | Claude Code |
| Invite someone to work from their computer | `/fabrica:invitar` | Claude Code |
| Update the factory in your project | `/fabrica:actualizar` | Claude Code |
| Manage the gatekeeper | `/fabrica:portero` | Claude Code |

## Works for any project

The system does not depend on what you build. Only the "recipe" of checks changes:

| Recipe | For | Status |
|---|---|---|
| `python-uv` | Web apps, APIs and programs in Python | Tested on real projects |
| `node` | Web apps in JavaScript or TypeScript | Written, not tested yet |
| `otra` | Everything else: the programmer writes the checks during install | Written, not tested yet |

## Three things you should know

**1. The gatekeeper runs on your computer only for private projects.** It runs the code of every
delivery on your machine, so the installer refuses to set it up on a public project. If your
project is public, it uses GitHub's machines instead.

**2. "24/7" has two conditions.** The factory works while your computer is on and your Claude
account has usage left. If either runs out it stops, and picks up where it left off when you type
`/turno` again.

**3. Two people, or two programmers.** Each one gets their own mailbox. Briefs are reserved before
work starts, only one at a time touches the database, and deliveries enter one by one and up to
date. Anyone you invite can run code on the computers that have a gatekeeper, so invite only people
you trust.

## Language

The commands, the mailbox orders and the tool's messages are in Spanish for now (`/turno` = shift,
`APROBAR` = approve, `CAMBIOS` = changes). The installer and the director talk to you in your own
language. A full English version will follow.

## Glossary

| Word | In the system | What it is |
|---|---|---|
| **Director** | director | Claude in the app. Plans the work, reviews each delivery and approves it |
| **Programmer** | programador | Claude Code. Writes the code and the tests |
| **Mailbox** | buzón | A folder (`.fabrica/`) where the director leaves orders and the programmer replies |
| **Shift** | turno | The time the programmer spends serving the mailbox. Opened with `/turno` |
| **Delivery** | entrega | A finished piece of work, ready for review |
| **Gatekeeper** | portero | The automatic checks every delivery goes through: style, tests and leaked keys |
| **Sensitive** | lo delicado | What never changes without your permission: the system's own rules, plus whatever you add |
| **Label** | etiqueta | Your signature on GitHub to let a sensitive delivery through |
| **Brief** | encargo | What the director writes so the programmer knows what to build |

## License

MIT. See [LICENSE](LICENSE) and [CREDITS.md](CREDITS.md).
