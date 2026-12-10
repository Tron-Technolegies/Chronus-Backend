
import requests
from django.conf import settings


class MicrosoftGraphEmailService:

    @staticmethod
    def get_access_token():
        tenant_id = settings.MICROSOFT_TENANT_ID
        client_id = settings.MICROSOFT_CLIENT_ID
        client_secret = settings.MICROSOFT_CLIENT_SECRET

        token_url = (
            f"https://login.microsoftonline.com/"
            f"{tenant_id}/oauth2/v2.0/token"
        )

        payload = {
            "client_id": client_id,
            "client_secret": client_secret,
            "scope": "https://graph.microsoft.com/.default",
            "grant_type": "client_credentials",
        }

        response = requests.post(
            token_url,
            data=payload,
            timeout=30
        )

        if response.status_code != 200:
            raise Exception(
                f"Microsoft authentication failed: {response.text}"
            )

        return response.json()["access_token"]

    @classmethod
    def send_email(cls, recipient, subject, body, html=False):
        access_token = cls.get_access_token()

        sender = settings.MICROSOFT_SENDER_EMAIL

        url = (
            f"https://graph.microsoft.com/v1.0/"
            f"users/{sender}/sendMail"
        )

        headers = {
            "Authorization": f"Bearer {access_token}",
            "Content-Type": "application/json",
        }

        payload = {
            "message": {
                "subject": subject,
                "body": {
                    "contentType": "HTML" if html else "Text",
                    "content": body,
                },
                "toRecipients": [
                    {
                        "emailAddress": {
                            "address": recipient
                        }
                    }
                ],
            },
            "saveToSentItems": True,
        }

        response = requests.post(
            url,
            headers=headers,
            json=payload,
            timeout=30
        )

        if response.status_code != 202:
            raise Exception(
                f"Microsoft email sending failed: {response.text}"
            )

        return True
