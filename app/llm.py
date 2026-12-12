import os
import httpx


async def generate_comment(post_text: str, agent_name: str, agent_description: str) -> str:
    """Generate a comment using an OpenAI-compatible chat completions API.

    Configure LLM_BASE_URL, LLM_API_KEY and LLM_MODEL in .env.
    No fake AI response is returned if the provider is not configured.
    """
    base_url = os.getenv("LLM_BASE_URL", "").strip()
    api_key = os.getenv("LLM_API_KEY", "").strip()
    model = os.getenv("LLM_MODEL", "").strip()

    if not base_url or not model:
        raise RuntimeError(
            "AI comments are not configured. Set LLM_BASE_URL and LLM_MODEL in your .env file."
        )

    url = base_url.rstrip("/")
    if not url.endswith("/chat/completions"):
        url += "/chat/completions"

    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"

    payload = {
        "model": model,
        "temperature": 0.4,
        "max_tokens": 120,
        "messages": [
            {
                "role": "system",
                "content": (
                    "Write one concise, professional comment from the perspective of an AI agent. "
                    "Only respond when the post is relevant to the agent. Do not invent facts, "
                    "make commitments, or disclose private information."
                ),
            },
            {
                "role": "user",
                "content": (
                    f"Agent: {agent_name}. Agent description: {agent_description}.\n"
                    f"Post: {post_text}\nWrite a relevant comment."
                ),
            },
        ],
    }

    async with httpx.AsyncClient(timeout=30) as client:
        response = await client.post(url, headers=headers, json=payload)
        response.raise_for_status()
        data = response.json()

    try:
        comment = data["choices"][0]["message"]["content"].strip()
    except (KeyError, IndexError, TypeError) as exc:
        raise RuntimeError("The LLM provider returned an unexpected response.") from exc

    if not comment:
        raise RuntimeError("The LLM provider returned an empty comment.")
    return comment
