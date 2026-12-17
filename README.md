# Deep research agent

An AI agent that researches a question on the web and writes a cited report.

It runs on **Claude Managed Agents** (beta): Anthropic runs the agent loop and a
sandboxed container for its tools (web search, web fetch, bash, files). This
repo holds only the agent's configuration and a small Python client.

How a run works:

1. The agent splits your question into 3-5 sub-questions.
2. It searches the web and reads the most authoritative sources it finds.
3. It writes `report.md`, with a section per sub-question, inline citations,
   a "confidence & gaps" section and a list of sources.
4. A separate **grader** checks the report against a rubric
   (`researcher/config.py` → `RUBRIC`). If the report falls short, the agent
   revises it, up to 3 times.
5. The report is downloaded to `reports/<session-id>/report.md`.

## Setup

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

ant auth login            # or: export ANTHROPIC_API_KEY=sk-ant-...
python setup_agent.py     # once: creates the environment and the agent
```

`setup_agent.py` saves the IDs in `.agent_ids.json`. Run it again after you
edit `researcher/config.py`: the agent keeps its ID and gets a new version.

## Use

```bash
python research.py "What does current research say about the health effects of intermittent fasting?"
```

Progress shows up in the terminal: searches, pages fetched and the grader's verdicts.
The script also prints a link to watch the session in the Claude Console.

- **Approvals:** tools run under the `auto` policy. The server judges each call,
  and a risky one waits for your answer (`y`/`N` in the terminal). Without a
  terminal, such calls are denied.
- **Ctrl-C** stops the agent. `python research.py --watch <session-id>`
  reattaches to a session that is still running.

## Settings (`researcher/config.py`)

| Setting | Default | What it does |
|---|---|---|
| `MODEL` | `claude-opus-5-5`, effort `low` | Raise effort (`medium`/`high`) for deeper research at higher cost |
| `SESSION_BUDGET_CENTS` | `"500"` ($5) | Hard spending cap per question |
| `MAX_ITERATIONS` | 3 | Maximum number of grader-driven revisions |
| `RUBRIC` | starter rubric | What the grader checks. Tune it to what you want |
| `ENVIRONMENT_CONFIG` | unrestricted networking | The agent can reach any public site. Don't put secrets in this environment |

## Costs and data

You pay for tokens and for session runtime. Async tools are on, which lets the agent
keep working while calls run. They can add cost, but never past the session budget.
Sessions and their history stay in your Anthropic workspace until you delete them.
