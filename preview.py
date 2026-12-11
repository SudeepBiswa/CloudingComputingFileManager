"""Local UI demonstration using an in-memory S3 simulator; never connects to AWS."""
import secrets

import boto3
from moto import mock_aws
from waitress import serve

from app import create_app


if __name__ == "__main__":
    with mock_aws():
        s3 = boto3.client("s3", region_name="us-east-1")
        s3.create_bucket(Bucket="cloud-file-manager-local-preview")
        app = create_app({"S3_BUCKET": "cloud-file-manager-local-preview",
                          "SECRET_KEY": secrets.token_hex(32),
                          "ENVIRONMENT_LABEL": "Local preview · Simulated S3"}, s3)
        print("Local preview at http://127.0.0.1:5050 (simulated S3; no AWS resources)", flush=True)
        serve(app, host="127.0.0.1", port=5050)

