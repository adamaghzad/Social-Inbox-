import time
from botocore.exceptions import ClientError, BotoCoreError
from .config import settings
from .providers.files import ObjectStore


def main():
    client = ObjectStore().client()
    for attempt in range(90):
        try:
            try:
                client.head_bucket(Bucket=settings().s3_bucket)
            except ClientError as exc:
                if exc.response["Error"]["Code"] not in {"404", "NoSuchBucket"}:
                    raise
                client.create_bucket(Bucket=settings().s3_bucket)
            client.put_bucket_encryption(Bucket=settings().s3_bucket, ServerSideEncryptionConfiguration={"Rules": [{"ApplyServerSideEncryptionByDefault": {"SSEAlgorithm": "AES256"}}]})
            print("Private encrypted attachment bucket is ready.")
            return
        except (ClientError, BotoCoreError):
            if attempt == 89:
                raise RuntimeError("object_store_initialization_failed") from None
            time.sleep(2)


if __name__ == "__main__":
    main()
