import ollama

from app.config import settings


client = ollama.Client(host=settings.OLLAMA_URL)


def generate_response(prompt: str, num_predict: int | None = None):
    try:
        options = {}
        if num_predict is not None:
            options["num_predict"] = num_predict

        response = client.chat(
            model=settings.OLLAMA_MODEL,
            messages=[
                {
                    "role": "user",
                    "content": prompt
                }
            ],
            options=options or None,
        )

        return response.message.content

    except Exception as error:
        raise RuntimeError(f"Ollama error: {str(error)}")
