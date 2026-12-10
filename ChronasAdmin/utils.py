
from ChronasAdmin.services.microsoft_graph import MicrosoftGraphEmailService


def send_shipment_email(order):

    subject = f"Your Order #{order.id} Has Been Shipped"

    body = f"""
Hello,

Good news! Your order has been shipped.

Order ID: {order.id}

Carrier: {order.carrier}

Tracking Number:
{order.tracking_number}

Track Shipment:
{order.tracking_link}

Thank you for shopping with Chronos Gallery.
    """

    return MicrosoftGraphEmailService.send_email(
        recipient=order.email,
        subject=subject,
        body=body,
        html=False,
    )
