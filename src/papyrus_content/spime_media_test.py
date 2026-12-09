import boto3
import pytest
from botocore.exceptions import ClientError
from botocore.stub import Stubber

from .spime_media import _get


@pytest.mark.parametrize("present", [True, False])
def test_a_forbidden_historical_picture_is_unavailable_only_if_its_key_is_missing(present):
    client = boto3.client("s3", region_name="us-east-1", aws_access_key_id="test", aws_secret_access_key="test")
    bucket, key = "publication-media", "newsroom/spimes/media/old.webp"
    with Stubber(client) as s3:
        s3.add_client_error("get_object", "AccessDenied", http_status_code=403, expected_params={"Bucket": bucket, "Key": key})
        contents = [{"Key": key if present else key + ".another"}]
        s3.add_response("list_objects_v2", {"Contents": contents}, {"Bucket": bucket, "Prefix": key, "MaxKeys": 1})
        if present:
            with pytest.raises(ClientError, match="AccessDenied"):
                _get(client, bucket, key)
        else:
            assert _get(client, bucket, key) is None
