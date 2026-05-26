"""
Perplexity Quickstart
Replicates Perplexity-style AI search with web search and cited answers.

Perplexity is an AI-powered search engine that combines real-time web search
with LLM synthesis to deliver comprehensive answers with cited sources.
This example replicates that behavior using txtai agents.

TxtAI has many example notebooks covering everything the framework provides
Examples: https://neuml.github.io/txtai/examples

Install TxtAI
  pip install txtai[agent]
"""

# pylint: disable=C0103
import sys

from txtai import Agent

# Step 1: Define Perplexity-style prompt template
#
# The agent is instructed to search the web, read relevant pages,
# synthesize a comprehensive answer, and cite sources inline.
# Jinja2 templating: {{ text }} is the user's query, {{ memory }} is conversation history.
TEMPLATE = """\
{{ text }}

Search the web for up-to-date information. Read the most relevant pages you find.
Write a comprehensive answer that directly addresses the question.
Include inline citations [1], [2], etc. for every factual claim.
End the response with a numbered Sources section listing each cited URL.

{% if memory %}
Use the following conversation history to help answer the question above.

{{ memory }}

If the history is not relevant to the current question, ignore it and search the web.
{% endif %}
"""

# Step 2: Select model
#
# LLM APIs
#  model = "gpt-4.1"
#  model = "claude-opus-4-5-20251101"
#  model = "gemini/gemini-2.0-flash"
#
# Local LLMs
#  model = "ollama/llama3.2"
#  model = "openai/qwen3:4b"
#
# HuggingFace (default)
#  model = "Qwen/Qwen3-4B-Instruct-2507"
model = sys.argv[1] if len(sys.argv) > 1 else "Qwen/Qwen3-4B-Instruct-2507"

# Step 3: Create agent
#
# - websearch: finds current search results for the query
# - webview:   reads full page content from URLs
# - memory=5:  retains last 5 turns for follow-up questions
# - max_steps: number of tool-use iterations before generating the final answer
agent = Agent(
    template=TEMPLATE,
    tools=["websearch", "webview"],
    model=model,
    max_steps=10,
    memory=5,
)

# Step 4: Run interactive search loop
#
# Each query triggers web search + page reading + cited synthesis.
# Follow-up questions use conversation history stored in memory.
print("Perplexity-style AI Search  (type 'quit' or press Ctrl-C to exit)\n")
session = "user"

while True:
    try:
        query = input("Search: ").strip()
    except (EOFError, KeyboardInterrupt):
        print()
        break

    if query.lower() in ("quit", "exit", "q"):
        break
    if not query:
        continue

    print()
    print(agent(query, maxlength=16384, session=session))
    print()
