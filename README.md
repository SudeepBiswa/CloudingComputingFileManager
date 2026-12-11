# Cloud File Manager — Final Submission (Task 3)

A minimal website for files in the cloud: **upload, list, download and delete**. Flask runs on Amazon EC2 and stores files in a private Amazon S3 bucket. An IAM instance role gives the app temporary credentials, so no AWS keys appear anywhere in the code.

## AWS services used

| Service | Role in the app | Proof |
| --- | --- | --- |
| Amazon EC2 | Hosts the website (Amazon Linux 2023, t3.micro, Nginx → Waitress → Flask); IAM role attached, IMDSv2 required | `evidence/aws-ec2-instance.png` |
| Amazon S3 | Stores the files: versioned (website deletes leave recoverable versions), SSE-S3 encrypted, all public access blocked, HTTPS-only policy | `evidence/aws-s3-objects.png`, `evidence/aws-s3-encryption.png`, `evidence/aws-s3-security.png` |
| AWS IAM | Instance role limited to this bucket: list, upload, download, delete | `evidence/aws-iam-role.png` |
| AWS CloudFormation | Created the bucket, policy, role, security group and server from `deployment/cloudformation.json` | `evidence/aws-cloudformation.png` |
| AWS Systems Manager | Inspected and updated the server without SSH (3 successful runs) | `evidence/aws-ssm-run-command.png` |

Console screenshots were taken December 10, 2026, with EC2 stopped to save credits. They are cropped so the account ID and IP addresses don't show.

## The working website on AWS

Screenshots of the live EC2-hosted site, December 9, 2026:

| File | Shows |
| --- | --- |
| `evidence/07-aws-final-list.jpg` | File list, including a 2.6 MB file |
| `evidence/08-aws-upload-success.jpg` | Upload |
| `evidence/09-aws-delete-confirm.jpg` | Delete asks for confirmation |
| `evidence/10-aws-delete-success.jpg` | File deleted, other files kept |
| `evidence/11-aws-missing-file.jpg` | A missing file is handled cleanly |
| `evidence/12-aws-duplicate-protected.jpg` | An existing file is never overwritten |

Verified live on AWS: downloads are byte-for-byte identical to the original, a delete needs confirmation plus a security token, deleted files stay recoverable through S3 versioning, unrelated files stay unchanged, and EC2 passed 3/3 health checks.

## Run it

**Locally, without AWS** (uses a simulated S3):

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe preview.py
```

Open http://127.0.0.1:5050.

**On AWS:** create a CloudFormation stack from `deployment/cloudformation.json` in us-east-1. Supply a VPC, a public subnet, and your own IPv4 address followed by `/32`. When the stack finishes, open the `DemoUrl` output. The template installs everything on first boot. The website uses plain HTTP and accepts only that one address, so use it only for non-sensitive demo files.

## Files

| Path | Purpose |
| --- | --- |
| `app.py` | The Flask application |
| `templates/`, `static/` | The web pages and stylesheet |
| `requirements.txt`, `requirements-lock.txt` | Runtime dependencies (the lock file is what the server installs) |
| `deployment/cloudformation.json` | Infrastructure template; also contains the app's install script |
| `preview.py`, `requirements-dev.txt` | Local run without AWS |
| `evidence/` | AWS console and live-site screenshots |
