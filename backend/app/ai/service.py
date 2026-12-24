from typing import Any, Literal

import ollama

from app.config import settings


# ==================================================
# OLLAMA CLIENT
# ==================================================

client = ollama.Client(
    host=settings.OLLAMA_URL
)


# ==================================================
# RESPONSE GENERATION
# ==================================================

OutputFormat = dict[str, Any] | Literal["", "json"] | None


def generate_response(
    prompt: str,
    num_predict: int | None = None,
    output_format: OutputFormat = None,
) -> str:
    """
    Generate one non-streaming Ollama response.

    Args:
        prompt: Input prompt for the model.
        num_predict: Optional maximum number of generated tokens.
        output_format: Optional JSON output format or JSON schema.

    Returns:
        Generated response text.

    Raises:
        RuntimeError: If the Ollama request fails or returns no content.
        ValueError: If the supplied prompt is empty.
    """

    if not isinstance(prompt, str) or not prompt.strip():
        raise ValueError("Prompt cannot be empty.")

    try:
        options: dict[str, Any] = {
            "temperature": 0,
        }

        if num_predict is not None:
            if num_predict <= 0:
                raise ValueError(
                    "num_predict must be greater than zero."
                )

            options["num_predict"] = num_predict

        request_arguments: dict[str, Any] = {
            "model": settings.OLLAMA_MODEL,
            # Qwen3 can place its output in the thinking channel unless disabled.
            # Script Studio reads message.content, so explicitly disable thinking.
            "think": False,
            "messages": [
                {
                    "role": "user",
                    "content": prompt,
                }
            ],
            "options": options,
        }

        if output_format is not None:
            request_arguments["format"] = output_format

        response = client.chat(**request_arguments)

        content = response.message.content

        if not isinstance(content, str) or not content.strip():
            raise RuntimeError(
                "Ollama returned an empty response."
            )

        return content.strip()

    except ValueError:
        raise

    except Exception as error:
        raise RuntimeError(
            f"Ollama error: {error}"
        ) from error
