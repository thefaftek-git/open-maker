# A rough picture while your AI thinks

A new design takes your AI a minute or two. So that you see at once where it is heading, a rough picture of a few plain shapes stands in the view after a few seconds, faintly. When the real drawing is there it takes the sketch's place. If the sketch is heading the wrong way, press Stop and say what you meant.

- **With your own Anthropic key,** a small and quick model draws the sketch while the large one works on the design (`open_maker/ai/api_key.py`). It gets your message and nothing else, and costs a fraction of a cent. It is only asked for a design that has nothing yet and none of your files.
- **With an agent on your computer,** such as Claude Code or Codex, the AI itself begins a new design with the tool `sketch`. How soon that comes depends on how long it thinks first.
- **With an agent in its own window,** such as Claude with the Open Maker plugin, the agent has the same tool (`open_maker/mcp_server.py`). When Open Maker's window is open it goes to the new design and shows the sketch, unless you are in the middle of something: then a line says that the agent is drawing, with a button. The sketch stays for up to five minutes while the agent writes its program.
- **It is a guess,** and binds nobody: boxes, round bars and balls in rough sizes. Nothing of it is kept, and it is in no version.
- **Not for a machine out of a STEP file,** whose real parts are there from the start, and not for a small change.
