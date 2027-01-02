# How to use the assistant

The assistant works in Forgehub for you: it splits stories, makes characters, writes and changes shots, renders, looks at the results, adds music and exports. Tell it what you want the way you would tell a person.

> This page is about versions after v0.1.0.

## Before you start
1. [Connect an AI](ai.md); choose a model that can see pictures.
2. Open a project and click “Assistant” at the top right.

It works on the project that is open. Select a shot before you write, and it knows what "this shot" is.

## A first talk

> **You:** I'd like a short film about meeting again on a rainy night
>
> **Assistant:** Three things first: who meets whom? How long? Wide or upright? (each with a suggestion)
>
> **You:** A courier and his lost sister, you decide the rest
>
> **Assistant:** shows a plan with the people, every shot, and what comes first.
>
> **You:** click “Do it”, or just write "make her a customer buying an umbrella"
>
> **Assistant:** makes characters and shots, stops, and asks whether to draw the people.

It goes step by step, and at each one you can look, change or stop.

## Examples to copy

| What you want | Say |
|---|---|
| Start from a story | Split this story into 6 shots: … |
| A character | Make a character called Joe, an old cobbler, says little, clever hands |
| Another shot | Add a close-up of her hands after shot 2 |
| Change a shot | Make shot 3 a sunset, change nothing else |
| Render | Drafts of everything that has none, keep them small |
| Find faults | Look at the new shots. What is not good? |
| Advice | Shot 4 feels flat. How could it be better? |
| Finish | Add quiet piano music and export it upright with subtitles |
| The program | Not enough video memory, where do I click? |

## Say it well
- **What it should feel like and who it is for** helps more than settings.
- **One thing at a time.** Look at the result, then go on.
- **Say which shot**: "shot 3", or select it first.
- Put reference pictures into the media, drag them into the text field and say what they are for.
- Say what is wrong: "she is too young" works better than "I don't like it".
- If you cannot decide: "which one would you take?"

## When it asks
Before it renders, draws, records or exports it always shows a card, and starts when you click. Everything else can be undone with `Ctrl+Z`.

If it asks too much or too little, choose under “⚙ → LLM → How the assistant works”:

| Choice | Effect |
|---|---|
| “Larger things first as a plan” | Small clear changes right away, everything else as a plan. This is the default |
| “Ask about everything” | Even a word in a prompt is only changed after your yes |
| “Get on with it” | Changes are made, then told |

Or just say so: "no need to ask about small changes".

## What it cannot do
- Swapping people, repainting a part, changing the shape: you do these on their pages; it tells you where.
- It cannot download models for you.
- It sees a few frames. Whether movement and sound are right is for you to judge.
- It makes mistakes. Go over what matters.

## What is the skill?
A skill is a manual for an AI: what Forgehub can do, how a good shot is written, what was tried and did not work, and how to talk things over with you. Without it an AI has to guess.

**The assistant has it already.** There is nothing to do.

**To let Claude Code, Codex and the like work in Forgehub**, there are two steps:
1. Connect it: see [Let Claude and other programs work in it](ai.md#let-claude-and-other-programs-work-in-it). Once connected it can read this manual for AIs.
2. If it should know what to do as soon as you say "make a film in Forgehub", also copy the whole folder `skills/tela-forgehub` from the program's folder to where it keeps its skills; for Claude Code that is `~/.claude/skills`.

Then open Forgehub, and say over there:

> Make a new project in Forgehub and turn this story into a short film: …

When it wants to render, Forgehub asks you in a window. It starts when you click “Allow”.

## Rules of your own
What you keep repeating goes into a text file, for example:

```
The narrator speaks Scottish English.
No perfect model faces.
No shot longer than 4 seconds.
```

Under “⚙ → LLM → Uses”, find the assistant and add it with “Choose files”. It follows the file from then on, and changes to it count at once.

## Having a shot staged
When a shot has people and a place, just say how it goes: "make shot 3 her coming in by the door and sitting down, the camera turning with her; stage it and show me first". It is set up on the [3D stage](stage.md), you are told what each camera shows, and when you agree the walk is filmed for the shot. The program's window has to be open with this project in it.
