import os
from openai import OpenAI
from dotenv import load_dotenv
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(dotenv_path=ROOT / ".env", override=False)

client = OpenAI(
    base_url="https://api.tokenfactory.us-central1.nebius.com/v1/",
    api_key=os.environ.get("NEBIUS_API_KEY")
)

response = client.chat.completions.create(
    model="Qwen/Qwen3.5-397B-A17B",
    temperature=0.6,
    top_p=0.95,
    messages=[{"role": "user", "content": "Say pong in one word."}]
)

print(response.to_json())