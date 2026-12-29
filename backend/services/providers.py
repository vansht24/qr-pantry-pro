import os
import smtplib
import ssl
from email.message import EmailMessage
from typing import Any

import httpx
from fastapi import HTTPException


def mock_payments() -> bool:
    return (
        os.environ["APP_ENV"] in {"development", "test"} and os.getenv("PAYMENT_MODE") == "mock"
    )


def required(key: str) -> str:
    value = os.getenv(key)
    if not value:
        raise HTTPException(503, "Provider not configured")
    return value


def razorpay(path: str, body: dict | None = None) -> dict[str, Any]:
    try:
        response = httpx.request(
            "POST" if body else "GET",
            "https://api.razorpay.com/v1/" + path,
            auth=(required("RAZORPAY_KEY_ID"), required("RAZORPAY_KEY_SECRET")),
            json=body,
            timeout=8,
        )
        response.raise_for_status()
        result = response.json()
    except (httpx.HTTPError, ValueError):
        raise HTTPException(502, "Payment provider unavailable") from None
    if not isinstance(result, dict) or not (
        result.get("id") or isinstance(result.get("items"), list)
    ):
        raise HTTPException(502, "Unexpected provider response")
    return result


def send_mail(address: str, subject: str, message: str) -> None:
    email = EmailMessage()
    email["From"] = os.getenv("EMAIL_FROM") or required("SMTP_USER")
    email["To"] = address
    email["Subject"] = subject
    email.set_content(message)
    secure = os.getenv("SMTP_SECURE") == "true"
    try:
        host = required("SMTP_HOST")
        port = int(os.getenv("SMTP_PORT", "465" if secure else "587"))
        context = ssl.create_default_context()
        with (
            smtplib.SMTP_SSL(host, port, timeout=8, context=context)
            if secure
            else smtplib.SMTP(host, port, timeout=8)
        ) as server:
            if not secure:
                server.starttls(context=context)
            server.login(required("SMTP_USER"), required("SMTP_PASS"))
            server.send_message(email)
    except (OSError, smtplib.SMTPException):
        raise HTTPException(502, "Email delivery failed") from None


def send_sms(phone: str, message: str) -> None:
    account = required("TWILIO_ACCOUNT_SID")
    try:
        response = httpx.post(
            f"https://api.twilio.com/2010-04-01/Accounts/{account}/Messages.json",
            auth=(account, required("TWILIO_AUTH_TOKEN")),
            data={"From": required("TWILIO_PHONE_NUMBER"), "To": phone, "Body": message},
            timeout=8,
        )
        response.raise_for_status()
    except httpx.HTTPError:
        raise HTTPException(502, "SMS delivery failed") from None
