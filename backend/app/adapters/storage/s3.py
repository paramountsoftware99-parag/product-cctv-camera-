from .base import StorageProvider


class S3Storage(StorageProvider):
    """AWS S3 / S3-compatible storage. Requires `pip install boto3` and AWS credentials in env
    (AWS_ACCESS_KEY_ID / AWS_SECRET_ACCESS_KEY or an instance role). Status: implemented, untested without credentials."""
    key = "s3"

    def __init__(self, bucket: str, region: str | None = None):
        import boto3  # optional dependency
        if not bucket:
            raise ValueError("S3_BUCKET is not configured")
        self.bucket = bucket
        self.client = boto3.client("s3", region_name=region or None)

    def put(self, key, data, content_type="application/octet-stream"):
        self.client.put_object(Bucket=self.bucket, Key=key, Body=data, ContentType=content_type, ServerSideEncryption="AES256")

    def get(self, key):
        return self.client.get_object(Bucket=self.bucket, Key=key)["Body"].read()

    def delete(self, key):
        self.client.delete_object(Bucket=self.bucket, Key=key)

    def exists(self, key):
        try:
            self.client.head_object(Bucket=self.bucket, Key=key)
            return True
        except Exception:
            return False
