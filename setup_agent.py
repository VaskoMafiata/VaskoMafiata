"""One-time setup: create the environment and the agent, and save their IDs.

Run it again after editing researcher/config.py to push the change to the agent
(a new agent version; sessions already running keep the old one).

    python setup_agent.py
"""

import json
from pathlib import Path

import anthropic

from researcher import config

IDS_FILE = Path(__file__).parent / ".agent_ids.json"


def load_ids() -> dict:
    return json.loads(IDS_FILE.read_text()) if IDS_FILE.exists() else {}


def save_ids(ids: dict) -> None:
    IDS_FILE.write_text(json.dumps(ids, indent=2) + "\n")


def agent_fields() -> dict:
    return {
        "name": config.AGENT_NAME,
        "description": config.AGENT_DESCRIPTION,
        "model": config.MODEL,
        "system": config.SYSTEM_PROMPT,
        "tools": config.TOOLS,
    }


def main() -> None:
    client = anthropic.Anthropic()
    ids = load_ids()

    if "environment_id" not in ids:
        environment = client.beta.environments.create(
            name=config.ENVIRONMENT_NAME, config=config.ENVIRONMENT_CONFIG
        )
        ids["environment_id"] = environment.id
        save_ids(ids)
        print(f"Created environment {environment.id}")
    else:
        print(f"Using environment {ids['environment_id']}")

    if "agent_id" not in ids:
        agent = client.beta.agents.create(**agent_fields())
        print(f"Created agent {agent.id} (version {agent.version})")
    else:
        current = client.beta.agents.retrieve(ids["agent_id"])
        agent = client.beta.agents.update(
            ids["agent_id"], version=current.version, **agent_fields()
        )
        if agent.version == current.version:
            print(f"Agent {agent.id} unchanged (version {agent.version})")
        else:
            print(f"Updated agent {agent.id} to version {agent.version}")
    ids["agent_id"] = agent.id
    ids["agent_version"] = agent.version
    save_ids(ids)
    print(f"Saved IDs to {IDS_FILE.name}. Now run: python research.py \"your question\"")


if __name__ == "__main__":
    main()
