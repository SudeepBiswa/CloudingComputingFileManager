"""Upload, list, download and delete files in one private S3 bucket."""
import hmac
import os
import secrets

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError
from flask import Flask, flash, redirect, render_template, request, send_file, session, url_for
from werkzeug.utils import secure_filename

NOT_FOUND = {"NoSuchKey", "NotFound", "404"}
EXPIRED = "This form expired. Return to the file manager and try again."


def create_app(config=None, s3_client=None):
    app = Flask(__name__)
    app.config.from_mapping(
        S3_BUCKET=os.environ.get("S3_BUCKET", ""),
        AWS_REGION=os.environ.get("AWS_REGION", "us-east-1"),
        SECRET_KEY=os.environ.get("FLASK_SECRET_KEY", ""),
        MAX_FILE_BYTES=10 * 1024 * 1024,
        MAX_CONTENT_LENGTH=11 * 1024 * 1024,
        # MAX_FORM_MEMORY_SIZE keeps Flask's 500 KB default: Werkzeug applies it to each
        # 64 KB read chunk, so anything below that rejects all uploads over ~16 KB.
        MAX_FORM_PARTS=5,
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Strict",
        SESSION_COOKIE_SECURE=os.environ.get("COOKIE_SECURE", "false").lower() == "true",
        ENVIRONMENT_LABEL="AWS deployment",
    )
    if config:
        app.config.update(config)
    if not app.config["S3_BUCKET"]:
        raise ValueError("Set S3_BUCKET to the dedicated project bucket.")
    if len(app.config["SECRET_KEY"]) < 32:
        raise ValueError("Set FLASK_SECRET_KEY to a random value of at least 32 characters.")

    # Boto3 obtains temporary credentials from the EC2 instance role.
    # Never supply access keys in app configuration or source code.
    s3 = s3_client if s3_client is not None else boto3.client(
        "s3", region_name=app.config["AWS_REGION"],
        config=Config(connect_timeout=5, read_timeout=20,
                      retries={"mode": "standard", "max_attempts": 2}),
    )

    @app.after_request
    def security_headers(response):
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Cache-Control"] = "no-store"
        response.headers["Content-Security-Policy"] = (
            "default-src 'none'; style-src 'self'; img-src 'self'; "
            "form-action 'self'; base-uri 'none'; frame-ancestors 'none'"
        )
        return response

    def token():
        if "csrf_token" not in session:
            session["csrf_token"] = secrets.token_urlsafe(32)
        return session["csrf_token"]

    def csrf_valid():
        supplied = request.form.get("csrf_token", "")
        expected = session.get("csrf_token", "")
        return bool(expected) and hmac.compare_digest(supplied.encode("utf-8"), expected.encode("utf-8"))

    def error_code(exc):
        return exc.response.get("Error", {}).get("Code")

    @app.template_filter("filesize")
    def filesize(size):
        return f"{size / 1024 / 1024:.2f} MB" if size >= 1024 * 1024 else f"{size / 1024:.1f} KB"

    @app.get("/")
    def index():
        files = []
        error = None
        try:
            for page in s3.get_paginator("list_objects_v2").paginate(Bucket=app.config["S3_BUCKET"]):
                files.extend(page.get("Contents", []))
            files.sort(key=lambda item: item["LastModified"], reverse=True)
        except (BotoCoreError, ClientError):
            # Do not show credential, account, bucket policy, or provider error details.
            app.logger.warning("S3 listing failed; check bucket, region and instance role.")
            files = []
            error = "Files could not be loaded. Check the bucket connection and try again."
        return render_template("index.html", files=files, error=error,
                               csrf_token=token(), total_bytes=sum(f["Size"] for f in files)), 503 if error else 200

    @app.post("/upload")
    def upload():
        if not csrf_valid():
            return render_template("error.html", message=EXPIRED), 400
        uploaded = request.files.get("file")
        if uploaded is None or not uploaded.filename:
            flash("Choose a file before uploading.", "error")
            return redirect(url_for("index"), code=303)
        filename = secure_filename(uploaded.filename)
        if not filename or len(filename.encode("utf-8")) > 180:
            flash("Use a filename with letters or numbers, no longer than 180 characters.", "error")
            return redirect(url_for("index"), code=303)
        # A bounded read rejects oversize content before any S3 request.
        contents = uploaded.stream.read(app.config["MAX_FILE_BYTES"] + 1)
        if len(contents) > app.config["MAX_FILE_BYTES"]:
            return render_template("error.html", message="That file is too large. The limit is 10 MB."), 413
        if not contents:
            flash("The selected file is empty. Choose a file containing data.", "error")
            return redirect(url_for("index"), code=303)
        try:
            s3.put_object(Bucket=app.config["S3_BUCKET"], Key=filename,
                          Body=contents, ContentType="application/octet-stream",
                          ServerSideEncryption="AES256", IfNoneMatch="*")
        except ClientError as exc:
            if error_code(exc) in {"PreconditionFailed", "ConditionalRequestConflict", "412", "409"}:
                flash("A file with that name already exists or is being uploaded. Rename your file and try again.", "error")
            else:
                app.logger.warning("S3 upload failed; check bucket, region and instance role.")
                flash("Upload failed. Please try again after checking the bucket connection.", "error")
        except BotoCoreError:
            app.logger.warning("S3 connection failed during upload.")
            flash("Upload failed. Please try again after checking the bucket connection.", "error")
        else:
            flash(f"Uploaded {filename} successfully.", "success")
        return redirect(url_for("index"), code=303)

    # The key travels in the query string or form, so S3 receives the exact key unchanged.
    @app.get("/download")
    def download():
        key = request.args.get("key", "")
        try:
            obj = s3.get_object(Bucket=app.config["S3_BUCKET"], Key=key)
        except ClientError as exc:
            if error_code(exc) in NOT_FOUND:
                return render_template("error.html", message="That file no longer exists."), 404
            app.logger.warning("S3 download failed; check bucket, region and instance role.")
            return render_template("error.html", message="Download failed. Please try again."), 502
        except BotoCoreError:
            app.logger.warning("S3 connection failed during download.")
            return render_template("error.html", message="Download failed. Please try again."), 502
        # Always an attachment with a generic type, so the browser never renders uploaded content.
        response = send_file(obj["Body"], mimetype="application/octet-stream", as_attachment=True,
                             download_name=key, conditional=False, etag=False)
        response.content_length = obj["ContentLength"]
        return response

    @app.get("/delete")
    def confirm_delete():
        # GET only shows the confirmation; deleting requires the POST below.
        return render_template("delete.html", key=request.args.get("key", ""), csrf_token=token())

    @app.post("/delete")
    def delete():
        if not csrf_valid():
            return render_template("error.html", message=EXPIRED), 400
        key = request.form.get("key", "")
        try:
            # On a versioned bucket a delete of a missing key still "succeeds", so check first.
            s3.head_object(Bucket=app.config["S3_BUCKET"], Key=key)
            # No VersionId: S3 adds a delete marker and keeps earlier versions recoverable.
            s3.delete_object(Bucket=app.config["S3_BUCKET"], Key=key)
        except ClientError as exc:
            if error_code(exc) in NOT_FOUND:
                flash("That file no longer exists.", "error")
            else:
                app.logger.warning("S3 delete failed; check bucket, region and instance role.")
                flash("Delete failed. Please try again.", "error")
        except BotoCoreError:
            app.logger.warning("S3 connection failed during delete.")
            flash("Delete failed. Please try again.", "error")
        else:
            flash(f"Deleted {key}.", "success")
        return redirect(url_for("index"), code=303)

    @app.errorhandler(413)
    def request_too_large(_error):
        return render_template("error.html", message="That upload is too large. Choose one file up to 10 MB."), 413

    @app.get("/healthz")
    def health():
        # Process health only. The dashboard is the S3 connectivity check.
        return {"status": "ok"}

    return app

