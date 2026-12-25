#!/bin/bash
# Create the DuckLake bucket and a user that can reach only that bucket.
# Safe to run again: every step leaves an existing setup in the same state.
set -euo pipefail

mcli alias set silo "$SILO_ENDPOINT" "$SILO_ROOT_USER" "$SILO_ROOT_PASSWORD" >/dev/null

mcli mb --ignore-existing "silo/$DUCKLAKE_BUCKET"

cat > /tmp/ducklake-policy.json <<JSON
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": [
        "s3:GetBucketLocation",
        "s3:ListBucket",
        "s3:ListBucketMultipartUploads"
      ],
      "Resource": ["arn:aws:s3:::$DUCKLAKE_BUCKET"]
    },
    {
      "Effect": "Allow",
      "Action": [
        "s3:GetObject",
        "s3:PutObject",
        "s3:DeleteObject",
        "s3:AbortMultipartUpload",
        "s3:ListMultipartUploadParts"
      ],
      "Resource": ["arn:aws:s3:::$DUCKLAKE_BUCKET/*"]
    }
  ]
}
JSON

mcli admin policy create silo ducklake-readwrite /tmp/ducklake-policy.json
mcli admin user add silo "$DUCKLAKE_S3_ACCESS_KEY" "$DUCKLAKE_S3_SECRET_KEY" >/dev/null

# Attaching a policy that is already attached is an error, so check first.
if ! mcli admin user info silo "$DUCKLAKE_S3_ACCESS_KEY" --json \
    | { read -r info; [[ "$info" == *ducklake-readwrite* ]]; }; then
  mcli admin policy attach silo ducklake-readwrite --user "$DUCKLAKE_S3_ACCESS_KEY"
fi

echo "DuckLake bucket and user are ready."
