from dotenv import load_dotenv
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(dotenv_path=ROOT / ".env", override=False)

from deepagents import create_deep_agent
from langchain_nebius import ChatNebius
from langchain_tavily import TavilySearch



#api_key=os.environ.get("TAVILY_API_KEY")


tavily_search = TavilySearch(max_results=5, search_depth="advanced")
model = ChatNebius(model="MiniMaxAI/MiniMax-M3")
agent = create_deep_agent(model=model, tools=[tavily_search])

result = agent.invoke({
    "messages": [
        {
            "role": "user",
            "content": "Research GPUs available in the US in 2026 and write a detailed report.",
        }
    ]
})

print(result["messages"][-1].content)

import json
print(json.dumps(result, indent=2, default=str))
