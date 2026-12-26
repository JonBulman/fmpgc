# For sending emails using Gmail API
import base64
from email import encoders
from email.mime.base import MIMEBase
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
import os
import threading
import time
from typing import Any, Callable

import google.auth.transport.requests
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
import pandas as pd

from fmpgc_package import config_utils, fmpgc_classes

# If modifying these scopes, delete the file token.json.
SCOPES = ["https://www.googleapis.com/auth/gmail.send"]


def send_email(
    credentials,
    token_file,
    to,
    subject,
    body,
    cc=None,
    bcc=None,
    attachment=None,
):
    creds = None
    if os.path.exists(token_file):
        creds = Credentials.from_authorized_user_file(token_file, SCOPES)

    if not creds or not creds.valid:
        print("No credentials or valid token")
        if creds and creds.expired and creds.refresh_token:
            print("Refreshing auth token")
            request = google.auth.transport.requests.Request()
            try:
                creds.refresh(request)
            except OSError as e:
                print(f"How exceptional! {e}")
                result = f"A refresh error occurred - new token needed - delete {token_file}"
                print(result)
                return result
        else:
            print("Creating credentials token", credentials)
            flow = InstalledAppFlow.from_client_secrets_file(credentials, SCOPES)
            creds = flow.run_local_server(port=0)
        with open(token_file, "w") as token:
            print("Writing token", token_file)
            token.write(creds.to_json())

    try:
        service = build("gmail", "v1", credentials=creds, cache_discovery=False)
        message = MIMEMultipart()
        message.attach(MIMEText(body, "html"))

        if attachment and os.path.exists(attachment):
            with open(attachment, "rb") as fh:
                part = MIMEBase("application", "octet-stream")
                part.set_payload(fh.read())
            encoders.encode_base64(part)
            part.add_header(
                "Content-Disposition",
                f'attachment; filename="{os.path.basename(attachment)}"',
            )
            message.attach(part)

        if to is not None and len(to) > 0:
            message["to"] = to
        if cc is not None and len(cc) > 0:
            message["cc"] = cc
        if bcc is not None and len(bcc) > 0:
            message["bcc"] = bcc
        message["subject"] = subject

        raw = base64.urlsafe_b64encode(message.as_bytes()).decode()
        service.users().messages().send(userId="me", body={"raw": raw}).execute()

        result = f"Message sent to {to}, Subject: {subject}"

    except HttpError as error:
        result = f"An error occurred: {error}"
        print(result)

    return result


def get_sender_details(
    option: fmpgc_classes.Option,
    settings: config_utils.AppSettings,
) -> tuple[str, str, str, str | None]:
    """Return (credentials, token_file, from_email, cc) for the given option."""
    cc = None
    if option in fmpgc_classes.IT_OPTIONS:
        credentials = settings.it_credentials
        token_file = settings.it_token_file
        from_email = settings.fmpgc_it_email
        if option in fmpgc_classes.CC_MEMBERSHIP_OPTIONS:
            cc = settings.fmpgc_membership_email
    else:
        credentials = settings.membership_credentials
        token_file = settings.membership_token_file
        from_email = settings.fmpgc_membership_email
    return credentials, token_file, from_email, cc


def resolve_recipients(
    row: pd.Series,
    option: fmpgc_classes.Option,
    email_bcc: bool,
    bcc_emails: str,
) -> tuple[str | None, str | None]:
    """Return (recipient_to, bcc) for a single member row."""
    email_address = row["Email"]
    raw_type = row["Membership Type"] if "Membership Type" in row.index else ""
    membership_type = "" if pd.isna(raw_type) else str(raw_type)

    is_new_member_opt = option in (
        fmpgc_classes.Option.ADD_NEW_MEMBER,
        fmpgc_classes.Option.ADD_NEW_MEMBER_EASYTEAM,
    )

    if email_bcc:
        bcc = f"{email_address},{bcc_emails}" if is_new_member_opt else email_address
        return None, bcc

    if membership_type not in ("Concessionary (FXU)", "") and is_new_member_opt:
        bcc = bcc_emails
    else:
        bcc = None
    return email_address, bcc


def send_email_batch(
    df: pd.DataFrame,
    option: fmpgc_classes.Option,
    subject: str,
    template_html: str,
    settings: config_utils.AppSettings,
    message_log: config_utils.SystemMonitor,
    attachment: str = "",
    email_bcc: bool = False,
    stop_event: threading.Event | None = None,
    on_log: Callable[[str, bool], Any] | None = None,
    on_progress: Callable[[int, int, str], Any] | None = None,
) -> int:
    """Send a batch of emails with rate-limiting, logging, and optional cancellation."""
    def _log(msg: str, is_error: bool = False) -> None:
        if on_log:
            on_log(msg, is_error)
        else:
            print(msg)

    credentials, token_file, from_email, cc = get_sender_details(option, settings)
    total = len(df)
    count = 0

    _log(f"Starting batch: {option.name} | From: {from_email} | Count: {total}")

    for _index, row in df.iterrows():
        if stop_event and stop_event.is_set():
            _log(f"Batch stopped by user after {count}/{total} emails.")
            break

        name = row["Name"]
        email_address = row["Email"]
        recipient_to, bcc = resolve_recipients(row, option, email_bcc, settings.bcc_emails)

        count += 1
        if count % 60 == 0:
            _log("Rate-limit pause: sleeping 60 seconds to avoid Gmail API limits...")
            for _ in range(60):
                if stop_event and stop_event.is_set():
                    break
                time.sleep(1)
            if stop_event and stop_event.is_set():
                count -= 1
                _log(f"Batch stopped by user during rate-limit pause ({count}/{total}).")
                break

        email_body = config_utils.template_edit_html(row, template_html)

        try:
            email_result = send_email(
                credentials,
                token_file,
                recipient_to,
                subject,
                email_body,
                cc,
                bcc,
                attachment,
            )
        except Exception as e:
            email_result = f"ERROR: {e}"
            _log(f"Failed sending to {name} ({email_address}): {e}", is_error=True)
        else:
            _log(f"[{count}/{total}] Sent to {name} ({email_address}) -> {email_result}")

        fromcc = f"from:{from_email}"
        if cc:
            fromcc += f" cc:{cc}"
        if bcc:
            fromcc += f" bcc:{bcc}"

        message_log.messagelog(
            str(recipient_to),
            fromcc,
            action=option.name,
            result=email_result,
        )

        if on_progress:
            on_progress(count, total, option.name)

    _log(f"Processed {count} emails for option: {option.name}\n")
    return count