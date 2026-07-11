"""Celery tasks for authentication (OTP SMS dispatch)."""
import logging
from config.celery import app as celery_app
logger = logging.getLogger("samvad.auth.tasks")

@celery_app.task(bind=True, max_retries=3, default_retry_delay=10)
def send_otp_sms(self, phone: str, otp: str, request_id: str) -> None:
    """Send OTP via SMS gateway. Replace stub with real Twilio/Vonage call."""
    try:
        logger.info("Sending OTP %s to phone (request %s)", request_id, request_id)
        # TODO: Integrate SMS gateway (Twilio / Vonage / AWS SNS)
        # client.messages.create(to=phone, from_=SENDER, body=f"Your Samvad code: {otp}")
    except Exception as exc:
        logger.error("SMS send failed for request %s: %s", request_id, exc)
        raise self.retry(exc=exc)
