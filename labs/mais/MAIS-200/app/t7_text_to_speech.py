#!/usr/bin/env python
"""Task 7 (SOLUTION) - Text to speech with Voxtral.

Behavior (maps to MAIS-200 Lesson 9): turn a written support answer into a playable audio file
in one consistent voice. Generate speech with voxtral-mini-tts-3-0 and a voice_id, decode the
base64 `audio_data`, write the bytes, and check they are no longer base64 text.

Grounded SDK calls (mistralai 3.x, installed by mistralai-agents>=1.2.1,<1.3; model ID and preset
voice from the pinned docs speech.mdx):
  - client.audio.voices.search(page_size=50) -> a page; .result.data lists voices (.id, .slug,
    .name, .type), as in voices.mdx. voices.search replaces voices.list, which is deprecated in
    mistralai 3.x (offset pagination) and warns on every call.
  - client.audio.speech.complete(model="voxtral-mini-tts-3-0", input=<text>,
        voice_id=<preset slug or saved voice ID>, response_format="mp3")
        -> .audio_data (base64-encoded string)
Source: platform-docs-public speech.mdx + voices.mdx + the installed package.
Live only: needs MISTRAL_API_KEY in this folder's .env or the environment.
Run from this folder (the course's one lab environment):
  uv run --no-project --python 3.12 --with 'mistralai-agents>=1.2.1,<1.3' \
      --with python-dotenv python t7_text_to_speech.py
"""
import base64
import os
import sys
from pathlib import Path

from dotenv import load_dotenv
from mistralai.client import Mistral

load_dotenv(Path(__file__).with_name(".env"))  # this folder's .env only, never a parent folder's

MODEL = "voxtral-mini-tts-3-0"
VOICE_ID = "gb_jane_neutral"  # a preset voice slug; swap in a saved voice's ID when the team has one
TEXT = "Thanks for calling. Your request is on its way to the right team."
RESPONSE_FORMAT = "mp3"  # set to "wav" and the file is saved as reply.wav


def looks_like_base64(data):
    """True if the bytes are still base64 text, the sign the decode step was skipped."""
    try:
        base64.b64decode(data[:64], validate=True)
        return True
    except ValueError:
        return False


def list_voices(client):
    """The voices available to you: presets and voices saved in your workspace."""
    return client.audio.voices.search(page_size=50).result.data


def synthesize(client, text, voice_id, fmt=RESPONSE_FORMAT):
    """Generate speech and return the decoded audio bytes."""
    response = client.audio.speech.complete(
        model=MODEL,
        input=text,
        voice_id=voice_id,
        response_format=fmt,
    )
    return base64.b64decode(response.audio_data)  # audio_data is base64 text, not audio bytes


def main():
    client = Mistral(api_key=os.environ["MISTRAL_API_KEY"])
    print(f"voices available: {len(list_voices(client))} (first page)")

    audio = synthesize(client, TEXT, VOICE_ID)
    out = Path(__file__).with_name(f"reply.{RESPONSE_FORMAT}")
    out.write_bytes(audio)
    print(f"wrote {len(audio)} bytes to {out.name}, first four bytes {audio[:4]!r}")

    assert len(audio) > 1000, "audio output suspiciously small"
    assert not looks_like_base64(audio), "file holds base64 text: decode before you write"
    print("TASK7 PASS")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:  # noqa: BLE001
        print(f"TASK7 FAIL: {e}")
        sys.exit(1)
