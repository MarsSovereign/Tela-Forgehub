# Connect an AI

Writing prompts, splitting scripts, looking at pictures, translating and the assistant all need a language model. **The program works without one**; you then write these things yourself.

## Connect one
“⚙ → LLM”, in one of three ways:

| Way | Notes |
|---|---|
| A program on this computer | If Claude Code, Codex, Gemini CLI or Qwen Code is installed and signed in, just choose it. No key needed |
| A local model | Ollama or LM Studio. Free, but it uses video memory |
| An online service | Any address in the OpenAI format: address, key and model name |

Click “Test connection”. When it says that it works, you are done.

- **Choose a model that can see pictures**, or it cannot use your references and clips.
- The key is only kept in the settings file on your computer. **Cover it before you post screenshots, and never send that file to anyone.**
- Pictures and frames of videos go to the service you choose. If you mind, use a local model.
- With a local model turn on “Free the writing model's graphics memory before a render”.

## What it does for you
- “AI write” in a shot
- [Splitting scripts, auto film](whole-film.md)
- [Characters](characters.md), and describing a reference picture
- Watching a clip to write a swap
- Lyrics, translated subtitles, titles and descriptions

Write the style and wishes for the whole film under “Project → Style, wishes and material”, and every prompt follows them.

Each task can use another model under “Uses”, with writing rules of your own (skill files) if you like.

## The assistant
Once an AI is connected, click “Assistant” at the top right and say what you want. It talks things over first and starts when you agree. How to talk to it, what it can do, and examples: [How to use the assistant](assistant.md).

## Let Claude and other programs work in it
1. “⚙ → Other programs (MCP)”, and turn it on.
2. Copy “Configuration” into the MCP settings of the other program.

It can do what the assistant can, and reads the same guide. When it wants to render, record or export, Forgehub asks you in a window, and nothing starts before you allow it. If that is too often, tick “Allow all until the program is closed”, or turn off “Ask me before renders”.

Do not give the key to anyone; if it may have leaked, click “New key”.

To have it know Forgehub better, give it the skill too: [What is the skill?](assistant.md#what-is-the-skill)

> The window that asks before renders comes with versions after v0.1.0.
