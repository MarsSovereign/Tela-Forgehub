# When something goes wrong

Click the red message first; most of them take you to where it can be solved. If that does not help, look at “Log” of the job in the queue.

## Starting and installing

**Windows says "Unknown publisher"**
The program is not signed. Choose "More info", then "Run anyway". To be sure, compare the file with the SHA-256 on the download page.

**It opens but never connects to its core service**
Make sure that the whole folder was unpacked, and not into `C:\Program Files`. An antivirus program may have taken files away; add the folder to its exceptions.

**It finds no graphics card, or the driver is too old**
You need an NVIDIA RTX 30 series card or newer. Get a driver from NVIDIA that supports CUDA 12.8 or newer, and restart the computer.

**Downloads are slow or break off**
Choose another source under “⚙ → Get models”. Click again and it goes on where it stopped.

## A render fails

**A model is missing**
Click the message; it leads to the model in the library.

**Not enough video memory**
The message says who is using it. Close that, or lower size and length. More in [Not enough video memory](models.md#not-enough-video-memory).

**Not enough memory**
Close browsers and other large programs, and use INT4 for the text encoder and the main model.

**Two settings do not go together**
That is a limit of the engine. Turn one of them off. Common ones: a control video with “Go on from it”, and a control video with the latent second pass.

**Enlarging failed. Was it all for nothing?**
No. The first pass is already kept as a version; enlarge that again.

## The result is wrong

**It ignores the prompt, or the picture is a mess**
Most often model and LoRA do not fit together. Try a Starter recipe; if that works, it was the settings.

**The person changes every time**
Words alone cannot prevent it. [Make a character](characters.md).

**It cuts by itself**
Make the shot shorter, write `one continuous take`, and only one or two things per shot.

**What I said it should not show appears**
Take that sentence out and write what is there instead.

**The start does not match my first frame, or jumps**
The light in the picture should match the prompt. Move the in point a few frames later to hide a jump.

**Lines are repeated, or lips do not match**
Use [voices first](whole-film.md#voices-first), with the sound used as “Lock”.

**Faces are blurred**
They are too small in the picture. Right-click, “Repair a small face”, or make a close-up as a shot of its own.

**It gets darker and less alike from shot to shot**
See [Long films that keep their look](joining.md#long-films-that-keep-their-look).

**The swap did not happen**
For Viggle, make a “Painted first frame” first. For the classic swap, check that the picture of the character is a clear one from the front.

## The program itself

**AI writing does nothing or fails**
“⚙ → LLM → Test connection”. If only pictures fail, the model probably cannot see them.

**Songs and speech do not work**
They need [programs of their own](sound.md#install-two-programs-first), with models downloaded inside them.

**The power went out. Is my project still there?**
Yes. Every change is saved. Jobs that were not finished can go on the next time.

## Still stuck
1. “⚙ → Check and repair → Full report”, and copy it.
2. Open an [issue](https://github.com/MarsSovereign/Tela-Forgehub/issues) with your graphics card, the program's version and what you did, and add the report and the log of the job.

The report may contain folder names from your computer; remove them if you mind. **Never post keys.**

[Known issues](../../KNOWN_ISSUES.md) lists what we know about and have not solved yet.
