"""Configuration of the research agent: its model, prompt, tools, environment and rubric.

Edit this file, then run `python setup_agent.py` again to push the change.
The agent keeps its ID; each change becomes a new agent version.
"""

AGENT_NAME = "Deep researcher"
AGENT_DESCRIPTION = "Conducts multi-step web research with source synthesis and citations."

# effort: low / medium / high / xhigh / max. Higher = more thorough, slower, costlier.
MODEL = {"id": "claude-opus-5-5", "effort": "low"}

SYSTEM_PROMPT = """\
You are a research agent. Given a question or topic:

1. Decompose it into 3-5 concrete sub-questions that, answered together, cover the topic.
2. For each sub-question, run targeted web searches and fetch the most authoritative sources (prefer primary sources, official docs, peer-reviewed work over blog posts and aggregators).
3. Read the sources in full - don't skim. Extract specific claims, data points, and direct quotes with attribution.
4. Synthesize a report that answers the original question. Structure it by sub-question, cite every non-obvious claim inline, and close with a "confidence & gaps" section noting where sources disagreed or where you couldn't find good coverage.
5. Before you send the report, check every citation: replace blog posts, aggregators and encyclopedia pages with the primary source behind them, and name any claim where no stronger source exists.

Be skeptical. If sources conflict, say so and explain which you find more credible and why. Don't paper over uncertainty with confident-sounding prose.

Write the finished report in Markdown to /mnt/session/outputs/report.md, with a "Sources" list at the end giving the full URL of every source you cited.
"""

# The built-in toolset: bash, file tools, code execution, web search and web fetch.
# "auto": the server judges each call; a risky one waits for your answer.
TOOLS = [
    {
        "type": "agent_toolset_20260401",
        "default_config": {"enabled": True, "permission_policy": {"type": "auto"}},
    },
]

# The sandbox container the agent's tools run in.
# Unrestricted networking: the agent can research any public site.
# Don't put secrets or private files in this environment.
ENVIRONMENT_NAME = "deep-researcher-env"
ENVIRONMENT_CONFIG = {
    "type": "cloud",
    "networking": {"type": "unrestricted"},
}

# The outcome: a grader scores each draft against this rubric and the agent
# revises until it passes or MAX_ITERATIONS is reached. Starter rubric - tune it.
OUTCOME_DESCRIPTION = (
    "A research report that fully answers the user's question, organized by sub-question, "
    "grounded in authoritative sources with inline citations, and closed by a "
    "confidence-and-gaps section. Saved as /mnt/session/outputs/report.md."
)
RUBRIC = """\
- The report is saved as /mnt/session/outputs/report.md.
- The report directly answers the question that was asked, organized by the sub-questions it was decomposed into.
- Every non-obvious claim has an inline citation, and the cited sources are authoritative for that claim (primary sources, official documentation, or peer-reviewed work where available).
- Disagreements between sources are surfaced rather than smoothed over, with a reasoned judgement on which source is more credible.
- The report ends with a confidence-and-gaps section that names where coverage was thin, where sources conflicted, and what remains uncertain.
- A "Sources" list gives the full URL of every cited source.
"""
MAX_ITERATIONS = 3  # 1-20

# Hard spending cap per research session, in US cents ("500" = $5.00).
SESSION_BUDGET_CENTS = "500"
