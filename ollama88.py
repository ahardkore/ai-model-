"""Optional server-side Ollama chat adapter. No downloads or discovery requests."""

from http.client import HTTPConnection, HTTPException
import json


def complete(tag, question, policy, recent, context=8192, max_tokens=None):
    if not tag.strip():
        raise ValueError("Specify an installed model after ollama:")
    messages = [{"role": "system", "content": policy}] if policy else []
    for q, a in reversed(recent):
        messages.extend(
            [{"role": "user", "content": q}, {"role": "assistant", "content": a}]
        )
    messages.append({"role": "user", "content": question})
    payload = dict(
        model=tag,
        messages=messages,
        stream=False,
        options=dict(num_ctx=int(context), temperature=0),
    )
    if max_tokens is not None:
        payload["options"]["num_predict"] = int(max_tokens)
    conn = HTTPConnection("127.0.0.1", 11434, timeout=180)
    try:
        conn.request(
            "POST",
            "/api/chat",
            json.dumps(payload).encode(),
            {"Content-Type": "application/json"},
        )
        response = conn.getresponse()
        data = json.loads(response.read())
        if not isinstance(data, dict):
            raise ValueError("Unexpected Ollama response.")
        if response.status != 200 or data.get("error"):
            raise ValueError(f"Ollama: {data.get('error') or response.status}")
        message = data.get("message")
        content = message.get("content") if isinstance(message, dict) else None
        if not isinstance(content, str) or not content.strip():
            raise ValueError("Ollama returned no answer.")
        return content.strip()
    except (OSError, HTTPException, json.JSONDecodeError) as exc:
        raise ValueError(
            "Cannot read Ollama chat. Check ollama serve and ollama list on the Grove host."
        ) from exc
    finally:
        conn.close()
