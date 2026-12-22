import contextlib
import io
import math
import re
import shutil
from functools import cached_property
from pathlib import Path

from gradio_client import Client
from gradio_client.exceptions import AppError

from video_generator_turbo.domain.errors import ClipError, QuotaExceededError

SPACE = "Lightricks/LTX-2.5"
WIDTH = 832
HEIGHT = 1472
FPS = 24
FRAME_STEP = 8
# The Space sends a heartbeat every few seconds even while the job is queued.
READ_TIMEOUT = 120

# How the `spaces` library that runs on ZeroGPU labels an exhausted quota.
QUOTA_TITLE = "ZeroGPU quota exceeded"
QUOTA_MESSAGE = re.compile(r"exceeded your .*(quota|runs limit)", re.IGNORECASE)


class LtxClipGenerator:
    def __init__(self, hf_token: str) -> None:
        self._hf_token = hf_token

    @cached_property
    def _client(self) -> Client:
        return Client(
            SPACE,
            token=self._hf_token,
            verbose=False,
            httpx_kwargs={"timeout": READ_TIMEOUT},
        )

    def generate(self, prompt: str, duration: float, destination: Path) -> None:
        # The Space rounds down to its frame grid: ask for the next step, not a shorter clip.
        frames = math.ceil(duration * FPS / FRAME_STEP) * FRAME_STEP
        try:
            # gradio_client prints a traceback from its own thread when the stream breaks.
            with contextlib.redirect_stderr(io.StringIO()):
                video, *_ = self._client.predict(
                    prompt=prompt,
                    image_path=None,
                    height=HEIGHT,
                    width=WIDTH,
                    duration_s=frames / FPS,
                    decoder="conv",
                    auto_len=False,
                    randomize_seed=True,
                    do_enhance=False,
                    api_name="/run",
                )
        # gradio_client has no common base error: it also lets httpx and Hub errors through.
        except Exception as error:
            if self._is_quota_error(error):
                raise QuotaExceededError(
                    f"The free Hugging Face GPU quota is not enough for this clip. {error}"
                ) from error
            # A dropped connection surfaces as a CancelledError without any text.
            details = str(error) or f"the connection may have dropped ({type(error).__name__})"
            raise ClipError(f"The {SPACE} Space failed: {details}") from error
        shutil.move(video, destination)

    @staticmethod
    def _is_quota_error(error: Exception) -> bool:
        return isinstance(error, AppError) and (
            error.title == QUOTA_TITLE or QUOTA_MESSAGE.search(str(error)) is not None
        )
