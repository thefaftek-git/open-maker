# What it weighs, and where it balances

A design of several parts has *Weight*, under *Find out* in the bar below it, whether its parts come out of a STEP file or your AI drew them. It opens a card at the right, with the sum, the point where it balances, the heaviest parts and materials, and everything whose weight nobody knows. A ball in the 3D view marks the balance point, with a line from it to the ground. Both move along when a joint is moved.

- **A STEP file holds shapes and no materials.** An AI says them as plain data, with the tool `materials`: rows of `{parts, material, g_cm3, grams, together, how, sure, from}`. `parts` are names out of the file or of the design, with `*` for any letters. A later row counts more than one before it, so a rule for all can be followed by exceptions.
- **A weight is either volume times density, or what somebody says.** `grams` is for each one: a motor isn't solid. `together` is for something that the file has in many pieces, and is shared among them by volume.
- **Nothing of it is believed unread** (`open_maker/made/said.py`). A name that fits nothing is refused, with what comes close to it.
- **What is only assumed stays visible.** Each row says whether it is sure. The card and the check say how many grams rest on guesses, and name what is missing instead of leaving it out quietly.
- **The volumes** are the exact ones of the file's surfaces. Without them, and for what a program drew itself, they come from the triangles, which cut thin round parts short by up to three percent.
- **They lie in `materials.json` beside their version.** A version without one takes that of the last one before it.
- ***Push it* goes by it too.** Until somebody has said the materials, a design counts as printed plastic there.

What it doesn't do: it knows nothing that isn't in the design, such as a battery or wires. Nothing was put on a scale. And it says nothing about strength.
