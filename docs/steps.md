# How a design is put together

A design in two or more parts has a button in the bar under it, *Put it together*. It opens the steps at the right and a line of time below. Each step moves one part, or a few equal ones, from beside the design to its place. *What you need* lists what to buy, the tools, and each printed part with its filament. The list can be copied, or saved as a text file.

- **An AI writes the steps as plain data,** with the tool `steps`: `{do, parts, from, says, careful, needs}`. `do` is put, slide, press, screw, glue or fasten. A part that is screwed in turns. With fasten no part moves: something bought holds what is there already. `from` is a direction with millimetres, such as `{"up": 40}`. `needs` are things to buy and tools. The page adds them up.
- **Nothing of it is believed unread** (`open_maker/steps/said.py`). Every part comes in exactly one step, by its name, and all words and numbers have limits. When a part that is there already is in the way of the next one, the steps are kept, and the AI hears which side is freer.
- **If no AI has written any, an order is worked out from the shapes** (`order.py`). The design is taken apart in the mind, one part at a time, so that the rest always hangs together. The other way round is the order. It has no sentences, and one press lets the AI write them.
- **How far away a part begins** is worked out for the version that is shown, clear of everything that is there by then. So it is right for other sizes too.
- **The steps lie in `steps.json` beside their version.** An older Open Maker leaves that file alone. A version without one takes the steps of the last version before it that has some, and says so, with one press to bring them up to date. Parts that are gone are left out, and new ones come at the end.
- **On the page** (`web/src/steps`), `walk.ts` knows where one is and where each part is at that moment. It lives outside of React, so only the line and the 3D view are drawn anew. What is there stands on the table. It is lifted while something comes from below. The eye steps back once, and is calm after that. Whoever has *Reduce motion* on sees each part at its place at once.

What it doesn't do: it shows no screws and other bought things, only the part that they go into. It knows only the ways along x, y and z. It doesn't turn the design over. And it doesn't stop an AI that says something wrong in its sentences.

## Wiring

Wires, cables and hoses aren't drawn as parts of a design. So an AI says them beside the steps, with `wiring` of the same tool: which thing is connected to which, with what wire, and along which way. After the last step the list has a section *Wiring*. While it is open, the design stands there whole, and each wire is drawn over it as a thin line with a dot at each end. The pointer or the keyboard on a row lights its wire, and a press keeps it lit. *What you need* gets the length of each kind of wire.

- **One wire is `{from, to, wire, colour, through, says, spare}`.** `from` and `to` are `{what, part, at}`: the terminal in words, the named part that it is on, and where it is, as `[x, y, z]` in millimetres as the design is drawn. `wire` is what to use, as one would buy it: “12 AWG red”, “CAN, twisted pair”. `through` are up to 20 places between the two ends, so that it runs along the frame and not through the air. `says` is what to watch out for, such as “Leave a loop so the arm can fold”. There are 80 wires at most.
- **Nothing of it is believed unread** (`open_maker/steps/wires.py`). A `part` that the design doesn't have is refused, with the names that it has. A place that is more than twice the size of the design away from its box is refused too: that is nearly always a mistake of units. When the wiring is wrong, nothing is kept, and the steps that came with it aren't either.
- **A wire is as long as its way** from end to end through its places, and something to spare. Without `spare` that is a tenth of the way, and at least 50 mm. A wire with an end that has no place has no length: it stands in the list, and isn't drawn. The AI hears how many wires there are, how much of each kind, and which ones have no length.
- **Wires with the same words are added up** for the list of what one needs, like the things that the steps take: “12 AWG red: 1.4 m”, rounded up to a tenth of a metre. A row of the wiring says the length of its one wire, rounded up to a whole centimetre.
- **The wiring lies in `steps.json`, with the steps.** Each call of `steps` takes the place of all that was there. So steps without `wiring` take the wires away, and the AI hears that. A file without wiring is as it always was, and one from before there was any opens as before. For a later version the wires stay as they were said, and only the name of a part that is gone is left out.
- **Each kind of wire has a colour,** unless the AI gives one. A colour that can't be told from the ground, such as black at night, is drawn lighter or darker.

What it doesn't do: it is no circuit diagram, and it checks no current, no fuse and no gauge. It doesn't look whether a wire goes through a part. And a wire doesn't go along with a joint: while the wiring is shown, the design stands as it is drawn.

## What it touches elsewhere

| File | What |
| --- | --- |
| `open_maker/turn.py`, `mcp_server.py` | The tool, for the AI in the window and for agents from outside |
| `open_maker/server.py` | The address `/api/designs/<design>/<number>/steps` |
| `open_maker/ai/instructions.md` | One line on when to use it, and three words on bought things |
| `open_maker/parts/measure.py`, `apart.py` | `Measured.how` keeps what was found out anyway, and `until_clear` has no underscore any more |
| `open_maker/designs.py`, `CONTRIBUTING.md` | One line each, which names the file and the folder |
| `web/src/App.tsx`, `viewer/Stage.tsx` | The button, the list, the line, and what the list needs to know |
| `web/src/viewer/View.tsx` | `wired`: the wires, drawn where the loose things of a trial are |
| `web/src/parts/useParts.ts`, `Several.tsx` | `walk`: while it is there, it says where the parts are, and not the slider |
| `tests/test_ai.py`, `test_mcp.py` | One tool more |
