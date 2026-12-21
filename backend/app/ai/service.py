import ollama

from app.config import settings


client = ollama.Client(host=settings.OLLAMA_URL)


def generate_response(prompt: str) -> str:
    """
    Send a prompt to Ollama and return its response text.

    Guarantees:
    - Returns a non-empty string.
    - Raises RuntimeError if Ollama fails or returns empty content.
    """
    try:
        response = client.chat(
            model=settings.OLLAMA_MODEL,
            messages=[
                {
                    "role": "user",
                    "content": prompt,
                }
            ],
        )

        content = response.message.content

        if not isinstance(content, str) or not content.strip():
            raise RuntimeError("Ollama returned an empty response.")

        return content.strip()

    except RuntimeError:
        raise

    except Exception as error:
        raise RuntimeError(f"Ollama error: {error}") from error