import anthropic
from pydantic import BaseModel, ValidationError

from video_generator_turbo.domain.entities import Scene, VideoRequest
from video_generator_turbo.domain.errors import ScriptError

MODEL = "claude-sonnet-5-6"
MAX_TOKENS = 16000

SYSTEM_PROMPT = """\
You write scripts for short vertical videos (9:16). Every scene has two fields.

visual_prompt: the prompt for a text-to-video model, in English, whatever the narration \
language. One flowing paragraph that describes a single continuous shot: subject, action, \
setting, camera movement, lighting and style. Keep the subject centred for a vertical frame. \
Do not ask for on-screen text, logos, captions or cuts. The model sees one scene at a time, \
so repeat what must stay the same across scenes.

narration: the words spoken by the voice-over, in the requested language. Plain spoken text \
only: no emoji, markup, stage directions or speaker names. Write numbers and symbols as words. \
Open with something that catches attention, and end on a complete sentence. The word limit is \
strict, because the voice must fit the scene.\
"""


class _SceneOutput(BaseModel):
    # The API docs advise against ending an array item with long free text.
    visual_prompt: str
    narration: str


class _ScriptOutput(BaseModel):
    scenes: list[_SceneOutput]


class ClaudeScriptWriter:
    def __init__(self, api_key: str) -> None:
        self._client = anthropic.Anthropic(api_key=api_key)

    def write(self, request: VideoRequest) -> list[Scene]:
        response = self._ask(
            f"Topic: {request.topic}\n"
            f"Narration language: {request.language}\n"
            f"Number of scenes: exactly {request.scene_count}\n"
            f"Length of each scene: {request.scene_duration:.1f} seconds\n"
            f"Narration of each scene: at most {request.words_per_scene} words"
        )
        if response.stop_reason == "refusal":
            raise ScriptError("Claude declined to write about this topic. Try rephrasing it.")
        if response.stop_reason == "max_tokens":
            raise ScriptError("Claude's script was cut off because it was too long. Try again.")
        if response.stop_reason != "end_turn":
            raise ScriptError(f"Claude returned no script ({response.stop_reason}). Try again.")

        text = "".join(block.text for block in response.content if block.type == "text")
        try:
            script = _ScriptOutput.model_validate_json(text)
        except ValidationError:
            raise ScriptError("Claude returned an invalid script. Try again.") from None

        scenes = [
            Scene(narration=scene.narration.strip(), visual_prompt=scene.visual_prompt.strip())
            for scene in script.scenes
        ]
        if len(scenes) != request.scene_count or not all(
            scene.narration and scene.visual_prompt for scene in scenes
        ):
            raise ScriptError("Claude returned an incomplete script. Try again.")
        return scenes

    def _ask(self, prompt: str) -> anthropic.types.Message:
        try:
            return self._client.messages.create(
                model=MODEL,
                max_tokens=MAX_TOKENS,
                system=SYSTEM_PROMPT,
                messages=[{"role": "user", "content": prompt}],
                output_config={
                    "effort": "medium",
                    "format": {
                        "type": "json_schema",
                        "schema": anthropic.transform_schema(_ScriptOutput),
                    },
                },
            )
        except anthropic.AuthenticationError:
            raise ScriptError("Claude rejected the API key: check CLAUDE_API_KEY.") from None
        except anthropic.RateLimitError:
            raise ScriptError("Claude's rate limit was reached. Try again later.") from None
        except anthropic.APIStatusError as error:
            raise ScriptError(
                f"Claude API error {error.status_code}: {error.message}"
            ) from error
        except anthropic.APIConnectionError as error:
            raise ScriptError("Cannot reach the Claude API: check the connection.") from error
        except anthropic.APIError as error:
            raise ScriptError(f"Unexpected Claude API response: {error.message}") from error
