# Architect

The **Architect** is a chat agent that designs a network with you: agents, prompts, models and tools. On request it creates the network or changes an existing one. It knows the node types, fields and tools of the installed app version. The help chatbot explains the app itself; the two are separate.

## Starting

The architect never starts by itself. In the **Architect** module, pick provider, credential (for cloud) and chat model, then click **Start session**.

- **Ollama models** need tool calling and at least 4B parameters; smaller ones or ones without tools are locked. Up to 14B you see a hint.
- **GPU:** A session starts only if the model (and a local embedding model for the examples) fits into free video memory. If video memory and RAM together are enough, the app offers **Start anyway (slow)**.
- **If a network is running**, the app warns clearly before it starts.
- **Help chatbot:** If architect and help chat both run locally, the help chat pauses during the session. The architect has priority.
- While the architect works on an answer, the chat shows **Thinking**, after a few seconds with the time passed.
- The **gear** next to **Start session** opens the architect's settings: web search, examples, folder paths for cloud models and limits.
- **End session** stops an answer in progress and unloads the Ollama model. After **15 minutes** without input the session ends by itself; chat, brief and draft stay, continuing starts it again.

## Brief and draft

- **Network:** above the brief you set the network's **name** and **description** yourself, even before there is a draft. The architect keeps them; leaving the field saves, Esc discards. If you set nothing, the architect gives every draft a name and a short description itself; without both the draft is not valid. When you read a network in, its own name and description are filled in first.
- **Tags:** below the name and description are the network's tags. When the network is done, the architect gives it two to five tags, preferring those your other networks already carry, spelled the same way; new ones only where none fits. Without tags it does not propose closing. **Pick tags** opens the tag cloud with all tags of your networks: a click sets or removes a tag, and a new word in the search field is added with Enter or **Add “…”**. The ✕ on a tag removes it. The architect keeps your tags.
- **Brief:** **goal** (with input, result and constraints), sources, models and tools, each an entry of its own to expand. The architect fills it in during the conversation; you edit goal and sources yourself with the pencil (Ctrl+Enter saves). **Models** and **Tools** show what the draft uses as small cards, such as the model, local or cloud, MoE and context, the search service or folder; hovering shows which agent uses them. Only the architect changes these two. Below, **Prompts** shows the prompts of the chief and the agents from the draft, formatted for reading; you edit them with the pencil too, and the architect goes on with your version in its next turn.
- **Draft:** shown on the right as a graph. The badge **valid** or **N errors** shows the check; clicking it lists errors and hints. The architect fixes errors itself; after three failed tries it asks you.
- **Tools and MCP servers:** the architect knows the built-in tools and the servers set up under **Settings → MCP servers**, with their tools. When several ways can do the same, it asks you first, for example for Excel: the Excel MCP server writes real .xlsx files, file access only plain text such as CSV. A server that is switched off has to be switched on first. When the work depends on today's date (travel, deadlines, current prices), it connects the **Date/time** tool and has the agents get the date first.
- **Models:** the architect enters the exact name of the installed model, recognizes MoE models and sets the context length and the split between GPU and system memory the way the editor does. A model that is not installed or matches several is an error in the draft.
- **Credentials:** the architect knows the credentials under **Settings → Credentials**, by name and kind only. When exactly one fits, it enters it itself. It asks only when there is a real choice: several fitting credentials, or both a local and a cloud model would do. When one is missing, it tells you which to add or suggests a way without (a local model, SearXNG). When several credentials share a name, the draft takes the one whose kind fits the node; if that is still open, the check lists them with kind and id. A web search with a credential but no service gets the service of the credential's kind.
- **Folders:** the architect asks you for the folders of file access, terminal, zip and knowledge, as the full path of a folder that already exists. It does not invent paths.
- **Language:** the chief and the agents answer in your language, even with English prompts. The architect writes a fixed language into a prompt only where a result must always be in it, such as a German PDF.
- **Building guides:** linear, orchestrator, knowledge chat, router triage. The architect reads the matching one before drafting.

## Reading networks in

**Read in network …** picks a saved network, **to change it** or **as a template** (then a new network is created at the end). This also works in an empty chat, before the session runs. If the architect asks for it, a card appears above the input; nothing is read in before your click.

When changing, the preview marks new nodes green and changed ones yellow; **N changes** below the network name lists them.

**Cloud models** see the structure and prompts of a network only when you explicitly read it in. Folder paths stay hidden from them unless you allow it under **Settings → Architect**.

## Finishing

Once the draft is valid, the architect suggests finishing, or you click **Finish …**. The closing dialog shows summary, structure, for changes the differences to the saved version, and risky parts (unrestricted terminal, file access with delete, HTTP with a credential).

Options: **Set as active**, **Add prompts to the library** (off by default), **Open in the editor afterwards**. Nothing is saved before **Create** or **Apply changes**, and it is saved as a new version with source “Architect”.

- **If the network is running**, nothing is applied.
- **If the network was saved elsewhere since it was read in**, the dialog says so: **Read in again** discards the draft, **Apply anyway** puts it on top as a new version.
- **Back to the state before:** every apply is a version of its own. The editor brings back the earlier state under **Versions**.

## Research

- **Web search:** its own settings under **Settings → Architect**, separate from the help chat; off by default.
- **Hugging Face:** the architect searches GGUF models and reads quants, sizes and license. You download them yourself under **Models → Hub**.
- **Limits:** tool calls per answer, web searches and Hub calls per session. 0 turns web search or Hub search off.

## Examples

The architect looks for example networks that match the brief. Shipped examples come with a later update. **Use my own networks as examples** (Settings → Architect) takes valid networks only; cloud models see no prompts there. Without an embedding model the architect searches by keywords.

## Sessions

Sessions are listed on the left with chat, brief and draft. **New** opens an empty chat: if a session is running, the new one starts right away on the same model, which stays loaded; otherwise you pick a model and start. The **download icon** exports a session as Markdown, the **trash can** deletes it; networks it created stay.
