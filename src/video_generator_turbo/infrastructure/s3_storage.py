import os
from pathlib import Path

import boto3
from boto3.exceptions import S3UploadFailedError
from botocore.exceptions import BotoCoreError, ClientError

from video_generator_turbo.domain.errors import ConfigurationError, UploadError


class S3Storage:
    def __init__(self, bucket: str, prefix: str = "", client=None) -> None:
        self._bucket = bucket
        self._prefix = prefix
        # Built before Claude runs: no configuration is loaded after the agents could have acted.
        self._client = client or self._connect()

    @staticmethod
    def _connect():
        try:
            session = boto3.session.Session()
            if session.get_credentials() is None:
                raise ConfigurationError("No AWS credentials: check the job role.")
            return session.client("s3")
        except BotoCoreError as error:
            raise ConfigurationError(f"AWS setup failed: {error}") from error

    def upload(self, video: Path) -> str:
        key = f"{self._prefix}/{video.name}" if self._prefix else video.name
        try:
            # No symlinks: a leftover agent process must not make us upload another file.
            with open(video, "rb", opener=_no_follow) as file:
                self._client.upload_fileobj(
                    file, self._bucket, key, ExtraArgs={"ContentType": "video/mp4"}
                )
        except (BotoCoreError, ClientError, S3UploadFailedError) as error:
            raise UploadError(f"Upload to s3://{self._bucket}/{key} failed: {error}") from error
        return f"s3://{self._bucket}/{key}"


def _no_follow(path: str, flags: int) -> int:
    return os.open(path, flags | os.O_NOFOLLOW)
