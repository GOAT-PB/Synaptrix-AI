from ollama import Client

client = Client(host="http://localhost:11434")

MODEL = "qwen3:4b"

def ask_llm(prompt):
    response = client.chat(
        model=MODEL,
        messages=[
            {"role": "user", "content": prompt}
        ]
    )

    return response["message"]["content"]