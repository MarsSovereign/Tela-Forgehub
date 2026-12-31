# Development

How it fits together, what was learned and where things come from: [docs/wiki](wiki/README.md) (Chinese).

- `app/`: the desktop program. Tauri 2 shell (`src-tauri/`, Rust) and a React / TypeScript interface (`src/`). Interface texts are in `src/i18n/create.txt` (`key|中文|English`); after a change run `python tools/mkstr.py app/src/i18n/create.txt app/src/i18n/create.ts`.
- `core/`: the core service, Python 3.11 and FastAPI. The shell starts it; it listens on a random port of this computer only and asks for a one-time token.
- `data/`, `models/`, `tela/`: what a user makes, sets and downloads. Not in the repository.

You need Node.js, Rust, [uv](https://docs.astral.sh/uv/) and the C++ build tools of Visual Studio. Commands are for PowerShell.

```powershell
uv sync --project core
npm --prefix app install
npm --prefix app run tauri dev
```

The interface alone in a browser: start the core with `core\.venv\Scripts\python -m forgehub_core --port 17901 --token devtest` from `core`, run `npm run dev` in `app` and open `http://localhost:1420/?port=17901&token=devtest`.

Tests:

```powershell
uv run --directory core pytest
npm --prefix app test
```

Package (the folder `release\Tela Forgehub`, with `--zip` also an archive):

```powershell
core\.venv\Scripts\python tools\pack.py --zip
```
