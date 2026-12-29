import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

from video_generator_turbo.domain.errors import ConfigurationError

PROJECT_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_LIBRARY = "/opt/lemo-opuscar"


@dataclass(frozen=True)
class Settings:
    claude_oauth_token: str = field(repr=False)
    library: Path
    # Set only on AWS Batch, where the video is uploaded.
    s3_bucket: str | None = None
    s3_prefix: str = ""

    @property
    def on_aws(self) -> bool:
        return self.s3_bucket is not None

    @classmethod
    def load(cls, environment: Mapping[str, str] = os.environ) -> "Settings":
        token = environment.get("CLAUDE_CODE_OAUTH_TOKEN", "").strip()
        if not token:
            raise ConfigurationError(
                "CLAUDE_CODE_OAUTH_TOKEN is missing: create it with `claude setup-token`; "
                "locally set it in .env, on AWS Batch inject it from Secrets Manager."
            )
        # HTTP libraries quote an invalid header value, here the secret, in their errors.
        if not (token.isascii() and token.isprintable()):
            raise ConfigurationError("CLAUDE_CODE_OAUTH_TOKEN contains invalid characters.")
        bucket = None
        if environment.get("AWS_BATCH_JOB_ID"):
            bucket = environment.get("VIDEO_S3_BUCKET", "").strip()
            if not bucket:
                raise ConfigurationError("VIDEO_S3_BUCKET is required on AWS Batch.")
        return cls(
            claude_oauth_token=token,
            library=Path(environment.get("LEMO_OPUSCAR_HOME") or DEFAULT_LIBRARY),
            s3_bucket=bucket,
            s3_prefix=environment.get("VIDEO_S3_PREFIX", "").strip().strip("/"),
        )
