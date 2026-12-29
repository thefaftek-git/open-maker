# Which AI you can use

Open Maker works with an AI you already have. You choose it right where you type, and your messages go straight from your computer to that AI. The rules and prices of the company behind it apply.

| | How it works | Have we tried it? |
| --- | --- | --- |
| **Claude Code** | Open Maker starts the Claude Code you've installed and signed in to. It never sees your sign-in. A sign-in from your Claude Code settings, such as a company gateway, works too | Yes |
| **Codex** | The same | Yes |
| **Cursor, OpenCode** | Open Maker starts them through the [Agent Client Protocol](https://agentclientprotocol.com) | Yes |
| **Copilot CLI, Qwen Code** | The same. They only get Open Maker's tools and none of their own | Not with a real design yet |
| **Gemini CLI** | It isn't in the list yet | When we tried, it told us that Google no longer supports it for personal accounts |
| **Any other agent** that speaks the protocol | You give Open Maker the command that starts it | |
| **A model on your own computer** | Open Maker asks its server directly, without the internet. [How to set it up](#a-model-on-your-own-computer). Small models often can't manage it | Qwen4 35B on llama.cpp's server |
| **Your own Anthropic API key** | Open Maker sends your messages to Claude with it, and Anthropic bills you | Yes, the test cube and a change of colours. Not a whole new design yet |
| **Afterlight Studio's AI, with credits** | We're planning this for people who don't have an AI of their own | |

**An account for a chat website isn't enough on its own.** Open Maker needs a program on your computer that it can start, or an API key.

**How do I know it works?** *Settings*, *Your AI* says when an AI last drew something on your computer. The first time you choose one, it draws a small cube as a test, which uses a little of your plan or credit. Open Maker never opens a sign-in page to find out whether an AI is ready. You sign in yourself, in the Terminal.

**You can also choose the model and how hard it thinks.** We don't keep a list of models. Open Maker asks your AI which ones it has, so a new model shows up as soon as your AI knows about it. More thinking often gives you better shapes, but it takes longer and uses more of your plan.

**Why isn't Goose on the list?** When Open Maker starts Goose, it runs commands on your computer without asking you first. You can still use Open Maker [from inside Goose](connect.md).

Have you tried an agent that we haven't? Please tell us in [Discussions](https://github.com/afterlight-engineering/open-maker/discussions) which model you used and how it went.

## A model on your own computer

Open Maker can ask a model that runs on your own computer, or on another one of yours, and then nothing you say leaves for anybody else. It needs a server that speaks the Messages API as Anthropic's does. Newer versions of llama.cpp's server, LM Studio and Ollama do.

1. Start the server with your model, with tool calling turned on (`--jinja` for llama.cpp) and a long context: Open Maker's own words and tools take about 16,000 tokens before you have said anything, and a large STEP file many more. 64,000 is a good start.
2. In *Settings*, *Your AI*, *A model on this computer*, press *Set it up* and write the server's address, such as `http://127.0.0.1:8080`. Open Maker asks it which models it has, and draws a small cube as a test.

- **No key is sent,** and Open Maker goes straight there, past any proxy that your computer uses for the internet. A server that wants a key isn't one for this: reach it only from your own computers instead.
- **Pictures.** If the model can't see pictures, Open Maker notices when the server says so and sends words from then on. Such a model can't look at its own drawing, so it checks by numbers only, and gets less right.
- **Small models often can't do it.** The AI has to write a program, call tools in the right order and read long reports. Models of about 30 billion parameters and more manage simple parts. For a machine out of a STEP file use the largest one you can run.
- You can also still set a model up in OpenCode and choose OpenCode here.
