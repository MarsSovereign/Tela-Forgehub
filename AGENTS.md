# For whoever works on this code, people and AI agents

Tela Forgehub is a Windows desktop program (Tauri + React, Python core) that makes films with the tela engine. The maintainers' knowledge base is in [docs/wiki](docs/wiki/README.md), in Chinese. Read there before changing something:

| You want to | Read |
|---|---|
| understand how it fits together | [architecture](docs/wiki/architecture.md), [code map](docs/wiki/code-map.md) |
| change how something is rendered | [lessons: H3 and tela](docs/wiki/lessons-h3.md) - most "obvious" ideas were measured already |
| change interface, core or packaging | [lessons: development](docs/wiki/lessons-dev.md) |
| know why something is the way it is | [decisions](docs/wiki/decisions.md) |
| take over or update something from outside | [sources](docs/wiki/sources.md), `python tools/sources.py` |
| build, test, release | [DEVELOPMENT](docs/DEVELOPMENT.md), [release](docs/wiki/release.md) |

Rules that hold everywhere:

1. The program never decides for the user: what is left on "auto" is not passed to tela, prompts go out as they are written, no model or recipe is picked silently.
2. Remind, don't block. The only hard stops are inputs without which tela cannot run at all.
3. Nothing about one computer (paths, card, installed models) becomes a default.
4. Undoable edits go through `ProjectStore.apply`; files are written with `safe_files`; deleting goes to the trash.
5. Interface texts exist in Chinese and English: edit `app/src/i18n/create.txt`, then run `tools/mkstr.py`.
6. Read how upstream does it before trying things out, and do few, short, low-resolution test renders.
7. With a change goes its record: a lesson with date, version and numbers; a decision with its reason; a source in `docs/wiki/sources.json`. One fact is written in one place. `core/tests/test_docs.py` checks what can be checked.
8. `skills/tela-forgehub` is what an AI reads that *uses* the program. A new tool or a changed way of working goes in there too.
9. Nothing private in the repository: no paths, names or keys of somebody's computer.
