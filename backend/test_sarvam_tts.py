"""One-call Sarvam TTS smoke test. Run from the backend directory."""
import os
from pathlib import Path

from dotenv import load_dotenv
from sarvamai import SarvamAI
from sarvamai.play import save

load_dotenv()

api_key = os.getenv("SARVAM_API_KEY")
if not api_key:
    raise SystemExit("SARVAM_API_KEY is missing from backend/.env")

client = SarvamAI(api_subscription_key=api_key)
response = client.text_to_speech.convert(
    text="Welcome to Publicnewsbrief.com. Here are today's top stories from across India.",
    language_code="en-IN",
    model="bulbul:v4-flash",
    speaker="simran_en_customer",
    output_audio_codec="wav",
    speech_sample_rate=22050,
)

output = Path("storage") / "sarvam_first_test.wav"
output.parent.mkdir(parents=True, exist_ok=True)
save(response, str(output))
print(f"SUCCESS: {output.resolve()}")
print(f"FILE SIZE: {output.stat().st_size:,} bytes")
