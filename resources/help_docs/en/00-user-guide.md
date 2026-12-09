# Agentus Network — quick start

Agentus Network is a **local desktop app**. You build networks of agents, language models, and tools on this PC, start **one** run, and watch it live. The UI belongs to the app (its own window), not Chrome and not a `file://` page.

Agentus runs its **own copy** of Ollama on its own port, with the same model folder as the installed Ollama. The copy ends with the app. The installed Ollama and its models stay untouched, also when you uninstall. When the Ollama app updates itself, Agentus keeps running: the app reports the newer version and switches to it at the press of a button, restarting itself for that. Agentus also finds new Ollama versions itself and installs them on request (**Settings → Runtime**). In the **External Ollama** mode the app uses the address from Settings; if it is local and the service is down, the app starts an installed Ollama as before.

## Window and navigation

Left (on a phone: burger menu):

- **Dashboard** — home, setup, active network, recent runs
- **Network** — editor (one graph)
- **Library** — all saved networks
- **Architect** — designs a network with you and creates it on request
- **Monitoring** — live run
- **History** — finished runs and stats

**Settings** live in the header (gear), not in the left nav.

The header also has **Start** / **Stop**, **quick select** for the active network, the bell (notifications), light/dark/system, language (Deutsch, English, Español), and window buttons (minimize, maximize, close).

Drag the logo or empty header to move the window. Start, Stop, quick select, and the buttons on the right are not drag areas.

## First hour

1. Ollama must be installed. On first start the app copies it once into its folder (about 130 MB to 1.2 GB, depending on the graphics card) and starts the copy itself. Setup can install Ollama, start it briefly in the background, and pull the small models `nomic-embed-text` and `llama3.2:1b` — only if Ollama answers. A silent setup without the model switch pulls nothing. A failed download still finishes setup successfully.
2. Under **Settings → Runtime**, ping the connection; the model list should not be empty.
3. Under **Settings → Help chatbot**, set provider and chat model (default: Ollama + `llama3.2:1b`). Embeddings stay a **different** model (`nomic-embed-text`).
4. In the **library** or editor, create a network, save it, and set it **active** in quick select.
5. **Start** in the header. Watch the run under **Monitoring**.

The dashboard shows missing steps as setup cards.

## A minimal network

In the editor (**Network**) you need at least:

1. **Chat** (`chat_input`) — at most one
2. **Agent** — system prompt
3. **LLM** — provider and model
4. **End** (`end`) — at least one

Connections (typed ports, not arbitrary arrows):

- Chat **message** → agent **message**
- LLM **llm** → agent **llm**
- Agent **message** → end

Optional **orchestrator**: chat only to the orchestrator, an LLM to the orchestrator, one **channel** from the orchestrator to each agent’s channel, and **message** from the orchestrator to **end**. It is the only voice in the run chat, asks follow-ups, and calls agents one at a time. Agent text and internal commands do not appear as chat bubbles. The app attaches the latest agent result to the next task, so you do not paste it into the chat. The chat stays open until the orchestrator finishes the run. Without an orchestrator each agent stays its own chain through message and handoff. An agent is either on a channel or on the chain, never both.

Optional: **tool** or **MCP** on the agent or orchestrator **tool** port, **knowledge** on **knowledge**. Set up MCP servers in Settings first. Save. In the **library**, **Set active** if quick select does not have it yet.

## Start and stop

**Start** runs **one** job of the **active** network (quick select). A second network never runs in parallel. A second Start is rejected until **Stop**.

**Stop** cancels the run (outcome **cancelled**, not **failed**). Ollama stays up.

The bell reports start and stop only on success or failure. When a run ends on its own, you get a notice for success, failure, or cancel.

With no active network, nothing starts. Fix an invalid network (validation errors, missing model) in the editor before starting.

While the active network is running, **that** document is read-only in the editor. You can still view other networks; deleting the running network in the library is blocked.

Closing the window ends the run, the app and its Ollama copy. The installed Ollama keeps running.

## Help chatbot is not network chat

Bottom right: the bubble is **in-app help** (this guide, graph terms, optional web search). Onboarding explains that the first time you open it. The help remembers the last three questions and answers, so a follow-up like “and how do I do that?” refers to them. Clearing the help history in Settings starts it fresh.

In **Monitoring**, the **Chat** tab is **run chat** for the graph (Chat node). Without an orchestrator it is the input to the agents. With an orchestrator it is the conversation: it can ask you before it calls agents.

The two share **no** history, tools, or credentials. Help does **not** use MCP servers.

## Ollama and cloud

- **Local:** Ollama, configured as Runtime in Settings. List and ping models there. The app does **not** silently pull models at runtime.
- **Models from Hugging Face:** under **Models → Hugging Face**. Before the download Agentus reads the header of the chosen file. A file built for another runtime than llama.cpp is refused right away. Some models (such as Qwen4 builds) keep their n-gram table in a file of its own, in the same repository or another one. If the chosen file lacks it, the hub offers tables that fit: from the repository, from repositories the model card names, and from GGUF repositories of the base model. **Install** then downloads both files, joins them into one and registers the model in Ollama. During the installation that takes about twice the space it needs afterwards. An installed model without its table is marked under **Installed** and does not start; **Repair** downloads only the table and joins it with the model. The parameter count names the table apart (such as "18.9B + 20.5B"), because Hugging Face counts the model without it; while running it sits in system memory, not on the GPU. Files split into parts (`-00001-of-00002`) cannot be loaded from Hugging Face by Ollama; the hub blocks them. When a download fails, **Downloads** shows why.
- **Cloud:** credentials under **Settings → Credentials** (xAI, OpenAI, Claude, Gemini, web search, …). On an LLM node you choose Ollama, xAI, OpenAI, Claude, or Gemini. Cloud without a matching credential is invalid. Lists show a **mask** only, never the secret. LLM nodes and help refer to the credential by name, not with the key in the graph.

An OpenAI-compatible base URL is no longer offered under Runtime. Existing credentials of that kind stay visible under Credentials.

## One instance

A second launch brings the existing window to the front. It does not start a second backend or a second run.

## Portable vs installed

The installed app stores data under the local app folder **Agentus-Network**, not next to Program Files. The portable build (`portable.txt` beside the EXE) stores data **next to the EXE**. For portable, you must already have WebView2 and Ollama.
