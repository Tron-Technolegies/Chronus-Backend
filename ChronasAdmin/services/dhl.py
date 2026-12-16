
import json
import base64
import uuid
import logging
import requests

from decimal import Decimal
from django.conf import settings
from django.utils import timezone


logger = logging.getLogger(__name__)


class DHLService:

    EU_COUNTRY_CODES = {
        "AT", "BE", "BG", "HR", "CY", "CZ", "DK",
        "EE", "FI", "FR", "DE", "GR", "HU", "IE",
        "IT", "LV", "LT", "LU", "MT", "NL", "PL",
        "PT", "RO", "SK", "SI", "ES", "SE",
    }


    def __init__(self):
        self.base_url = settings.DHL_BASE_URL.rstrip("/")
        self.username = settings.DHL_API_KEY
        self.password = settings.DHL_API_SECRET
        self.account_number = settings.DHL_ACCOUNT_NUMBER

    # --------------------------------------------------
    # AUTHENTICATION HEADERS
    # --------------------------------------------------

    def get_headers(self):

        if not self.username or not self.password:
            raise ValueError("DHL API credentials are missing.")

        credentials = f"{self.username}:{self.password}"

        encoded = base64.b64encode(
            credentials.encode()
        ).decode()

        return {
            "Authorization": f"Basic {encoded}",
            "Content-Type": "application/json",
            "Message-Reference": str(uuid.uuid4()),
            "Message-Reference-Date": timezone.now().strftime(
                "%Y-%m-%dT%H:%M:%SGMT+00:00"
            )
        }

    # --------------------------------------------------
    # PRODUCT WEIGHT CALCULATION
    # --------------------------------------------------

    def calculate_weight(self, order):
        total_weight = Decimal("0.000")

        items = order.items.select_related("product").all()

        if not items.exists():
            raise ValueError("Order has no items.")

        for item in items:
            if not item.product:
                raise ValueError(
                    f"Product is missing for order item {item.id}."
                )

            product = item.product

            # Prefer gross weight; retain legacy weight as fallback.
            weight = (
                product.gross_weight
                if product.gross_weight is not None
                else product.weight
            )

            weight = Decimal(str(weight or 0))

            if not weight.is_finite() or weight <= 0:
                raise ValueError(
                    f"Invalid weight for product: {product.name}"
                )

            if item.quantity <= 0:
                raise ValueError(
                    f"Invalid quantity for product: {product.name}"
                )

            total_weight += weight * item.quantity

        return total_weight.quantize(Decimal("0.001"))


    # def calculate_weight(self, order):

    #     total_weight = Decimal("0.00")

    #     items = order.items.select_related("product").all()

    #     if not items.exists():
    #         raise ValueError("Order has no items.")

    #     for item in items:

    #         if not item.product:
    #             raise ValueError(
    #                 f"Product is missing for order item {item.id}."
    #             )

    #         product = item.product

    #         weight = product.weight or Decimal("0.00")

    #         if weight <= 0:
    #             raise ValueError(
    #                 f"Invalid weight for product: {product.name}"
    #             )

    #         if item.quantity <= 0:
    #             raise ValueError(
    #                 f"Invalid quantity for product: {product.name}"
    #             )

    #         total_weight += weight * item.quantity

    #     return total_weight.quantize(Decimal("0.01"))

    # --------------------------------------------------
    # PRODUCT DIMENSION CALCULATION
    # --------------------------------------------------

    def calculate_dimensions(self, order):

        length = Decimal("0.00")
        width = Decimal("0.00")
        height = Decimal("0.00")

        items = order.items.select_related("product").all()

        if not items.exists():
            raise ValueError("Order has no items.")

        for item in items:

            if not item.product:
                raise ValueError(
                    f"Product is missing for order item {item.id}."
                )

            product = item.product

            product_length = product.length
            product_width = product.width
            product_height = product.height

            if not all([
                product_length > 0,
                product_width > 0,
                product_height > 0
            ]):
                raise ValueError(
                    f"Invalid dimensions for product: {product.name}"
                )

            length = max(length, product_length)
            width = max(width, product_width)

            height += product_height * item.quantity

        return {
            "length": length.quantize(Decimal("0.01")),
            "width": width.quantize(Decimal("0.01")),
            "height": height.quantize(Decimal("0.01"))
        }

    # --------------------------------------------------
    # SHIPMENT DATA VALIDATION
    # --------------------------------------------------

    def validate_shipment_data(self, order):

        # Validate receiver details
        required_fields = {
            "receiver name": order.receiver_name,
            "address": order.address_line_1,
            "city": order.city,
            "postal code": order.postal_code,
            "country": order.country,
            "phone": order.phone,
            "email": order.email,
        }

        for field, value in required_fields.items():

            if not value or not str(value).strip():
                raise ValueError(
                    f"Missing required receiver {field}."
                )

        # Validate receiver country code
        country_code = order.country.strip()

        if (
            len(country_code) != 2
            or not country_code.isalpha()
        ):
            raise ValueError(
                "Receiver country must be a valid ISO 2-letter country code."
            )

        # Validate shipper configuration
        shipper_fields = {
            "DHL account number": self.account_number,
            "DHL API username": self.username,
            "DHL API password": self.password,
            "shipper address": settings.DHL_SHIPPER_ADDRESS,
            "shipper city": settings.DHL_SHIPPER_CITY,
            "shipper postal code": settings.DHL_SHIPPER_POSTAL_CODE,
            "shipper country": settings.DHL_SHIPPER_COUNTRY,
            "shipper name": settings.DHL_SHIPPER_NAME,
            "shipper phone": settings.DHL_SHIPPER_PHONE,
        }

        for field, value in shipper_fields.items():

            if not value or not str(value).strip():
                raise ValueError(
                    f"Missing DHL configuration: {field}."
                )

        shipper_country = settings.DHL_SHIPPER_COUNTRY.strip()

        if (
            len(shipper_country) != 2
            or not shipper_country.isalpha()
        ):
            raise ValueError(
                "DHL shipper country must be a valid ISO 2-letter code."
            )

        if not self.base_url:
            raise ValueError("DHL base URL is missing.")

        # Validate package weight and dimensions
        weight = self.calculate_weight(order)

        dimensions = self.calculate_dimensions(order)

        if weight <= 0:
            raise ValueError(
                "Shipment weight must be greater than zero."
            )

        for dimension, value in dimensions.items():

            if value <= 0:
                raise ValueError(
                    f"Shipment {dimension} must be greater than zero."
                )

        return weight, dimensions

    
    # --------------------------------------------------
    # BUILD SHIPMENT PAYLOAD
    # --------------------------------------------------

    def build_payload(self, order):

        weight, dimensions = self.validate_shipment_data(order)

        shipper_country = (
            settings.DHL_SHIPPER_COUNTRY.strip().upper()
        )

        receiver_country = order.country.strip().upper()

        # DHL certification requires WY plus the service matching
        # the shipment incoterm: DS for DAP or DD for DDP.
        incoterm = str(settings.DHL_INCOTERM).strip().upper()
        if incoterm not in ("DAP", "DDP"):
            raise ValueError(
                f"Unsupported DHL incoterm: {incoterm}. Use DAP or DDP."
            )

        is_customs_declarable = (
            shipper_country != receiver_country
        )

        content = {
            "packages": [
                {
                    "weight": float(weight),
                    "dimensions": {
                        "length": float(dimensions["length"]),
                        "width": float(dimensions["width"]),
                        "height": float(dimensions["height"])
                    }
                }
            ],
            "description": f"Order #{order.id}",
            "unitOfMeasurement": "metric",
            "isCustomsDeclarable": is_customs_declarable,
            "incoterm": incoterm,
        }

        # Add customs declaration for international shipments
        if is_customs_declarable:

            line_items, declared_value = (
                self.build_customs_line_items(order)
            )

            # CartItem prices are maintained in AED.
            customs_currency = "AED"

            content["declaredValue"] = float(declared_value)
            content["declaredValueCurrency"] = customs_currency

            content["exportDeclarations"] = [
                {
                    "lineItems": line_items,
                    "incoterm": incoterm,
                    "exportReasonType": "permanent",
                    "invoice": {
                        "number": f"INV-{order.id}",
                        "date": timezone.localdate().strftime("%Y-%m-%d"),
                    },
                }
            ]

            

        address_line_1 = (order.address_line_1 or "").strip()
        address_line_2 = (order.address_line_2 or "").strip()

        # This DHL account previously rejected an empty addressLine2.
        # Use the supplied second line when available; otherwise repeat
        # addressLine1 as a non-empty fallback.
        receiver_postal_address = {
            "addressLine1": address_line_1,
            "addressLine2": address_line_2 or address_line_1,
            "cityName": order.city,
            "postalCode": order.postal_code,
            "countryCode": receiver_country,
        }
        product_code = (order.dhl_service_code or "").strip()

        if not product_code:
            raise ValueError(
                f"DHL service code is missing for order #{order.id}"
            )

        value_added_services = [
            {"serviceCode": "WY"},
            {"serviceCode": "DS" if incoterm == "DAP" else "DD"},
        ]

        payload = {

            "plannedShippingDateAndTime":
                timezone.now().strftime(
                    "%Y-%m-%dT%H:%M:%SGMT+00:00"
                ),

            "pickup": {
                "isRequested": False
            },

            # Confirm this code is enabled for your DHL account and route.
            # It can be overridden in Django settings with DHL_PRODUCT_CODE.
            # "productCode": getattr(settings, "DHL_PRODUCT_CODE", "P"),
             "productCode": product_code,

            "accounts": [
                {
                    "typeCode": "shipper",
                    "number": self.account_number.strip()
                }
            ],

            "customerDetails": {

                "shipperDetails": {

                    "postalAddress": {

                        "addressLine1":
                            settings.DHL_SHIPPER_ADDRESS,

                        "cityName":
                            settings.DHL_SHIPPER_CITY,

                        "postalCode":
                            settings.DHL_SHIPPER_POSTAL_CODE,

                        "countryCode":
                            shipper_country

                    },

                    "contactInformation": {

                        "companyName":
                            settings.DHL_SHIPPER_NAME,

                        "fullName":
                            settings.DHL_SHIPPER_NAME,

                        "phone":
                            settings.DHL_SHIPPER_PHONE

                    }

                },

                "receiverDetails": {

                    "postalAddress": receiver_postal_address,

                    "contactInformation": {

                        "companyName":
                            order.receiver_name,

                        "fullName":
                            order.receiver_name,

                        "phone":
                            order.phone,

                        "email":
                            order.email

                    }

                }

            },
            "outputImageProperties": {
                "imageOptions": [
                    {
                        "typeCode": "invoice",
                        "isRequested": True
                    }
                ]
            },

            "valueAddedServices": value_added_services,

            "customerReferences": [
                {
                    "value": str(order.id),
                    "typeCode": "CU"
                }
            ],


            "content": content

        }

        return payload

    
    # --------------------------------------------------
    # BUILD CUSTOMS LINE ITEMS
    # --------------------------------------------------

    def build_customs_line_items(self, order):

        line_items = []
        declared_value = Decimal("0.00")

        receiver_country = (order.country or "").strip().upper()
        is_eu_destination = receiver_country in self.EU_COUNTRY_CODES

        items = order.items.select_related("product").all()

        if not items.exists():
            raise ValueError("Order has no items.")

        for index, item in enumerate(items, start=1):

            product = item.product

            if not product:
                raise ValueError(
                    f"Product is missing for order item {item.id}."
                )

            outbound_hs_code = (product.hs_code or "").strip()
            inbound_hs_code = (product.inbound_hs_code or "").strip()

            manufacturing_country = (
                product.country_of_manufacture or ""
            ).strip().upper()

            if not outbound_hs_code:
                raise ValueError(
                    f"Outbound HS code is missing for product: {product.name}"
                )

            if not inbound_hs_code:
                raise ValueError(
                    f"Inbound HS code is missing for product: {product.name}"
                )

            if (
                len(manufacturing_country) != 2
                or not manufacturing_country.isalpha()
            ):
                raise ValueError(
                    "A valid two-letter country of manufacture "
                    f"is required for product: {product.name}"
                )

            quantity = int(item.quantity)

            if quantity <= 0:
                raise ValueError(
                    f"Invalid quantity for product: {product.name}"
                )

            unit_price = Decimal(str(item.price))

            if not unit_price.is_finite() or unit_price <= 0:
                raise ValueError(
                    f"Invalid order-item price for product: {product.name}"
                )

            # Both weights are required for international customs shipments.
            if product.net_weight is None or product.gross_weight is None:
                raise ValueError(
                    f"Net weight and gross weight must be configured "
                    f"for product: {product.name}"
                )

            net_weight = Decimal(str(product.net_weight))
            gross_weight = Decimal(str(product.gross_weight))

            if (
                not net_weight.is_finite()
                or not gross_weight.is_finite()
                or net_weight < Decimal("0.001")
                or gross_weight < Decimal("0.001")
            ):
                raise ValueError(
                    f"Invalid net/gross weight for product: {product.name}"
                )

            if net_weight >= gross_weight:
                raise ValueError(
                    f"Gross weight must be greater than net weight "
                    f"for product: {product.name}"
                )

            total_net_weight = (
                net_weight * quantity
            ).quantize(Decimal("0.001"))

            total_gross_weight = (
                gross_weight * quantity
            ).quantize(Decimal("0.001"))

            line_total = unit_price * quantity
            declared_value += line_total

            line_item = {
                "number": index,
                "description": product.name[:512],
                "price": float(unit_price),
                "quantity": {
                    "value": quantity,
                    "unitOfMeasurement": "PCS"
                },
                "commodityCodes": [
                    {
                        "typeCode": "outbound",
                        "value": outbound_hs_code
                    },
                    {
                        "typeCode": "inbound",
                        "value": inbound_hs_code
                    }
                ],
                "exportReasonType": "permanent",
                "manufacturerCountry": manufacturing_country,
                "weight": {
                    "netValue": float(total_net_weight),
                    "grossValue": float(total_gross_weight)
                }
            }

            # EU B2C Product Identifiers
            if is_eu_destination:

                merchant_pid = (
                    product.merchant_product_id or ""
                ).strip()

                manufacturer_pid = (
                    product.manufacturer_product_id or ""
                ).strip()

                standard_pid = (
                    product.standard_manufacturer_product_id or ""
                ).strip()

                # DHL requires these identifiers on every EU-bound B2C
                # line item, regardless of shipment value.
                if not merchant_pid:
                    raise ValueError(
                        f"Merchant Product ID (ABW) is missing "
                        f"for EU-bound product: {product.name}"
                    )

                if not manufacturer_pid:
                    raise ValueError(
                        f"Non-standardised Manufacturer Product ID (MF) "
                        f"is missing for EU-bound product: {product.name}"
                    )

                product_identifiers = []

                if merchant_pid:
                    product_identifiers.append({
                        "typeCode": "ABW",
                        "value": merchant_pid
                    })

                if manufacturer_pid:
                    product_identifiers.append({
                        "typeCode": "MF",
                        "value": manufacturer_pid
                    })

                if standard_pid:
                    product_identifiers.append({
                        "typeCode": "SRV",
                        "value": standard_pid
                    })

                # DHL allows a maximum of 35 characters per identifier value.
                for identifier in product_identifiers:
                    if len(identifier["value"]) > 35:
                        raise ValueError(
                            f"{identifier['typeCode']} identifier exceeds "
                            f"35 characters for product: {product.name}"
                        )

                if product_identifiers:
                    line_item["customerReferences"] = product_identifiers

            line_items.append(line_item)

        # DHL certification requires the sum of line-item gross weights
        # to equal the total package weight sent in the shipment request.
        line_items_gross_weight = sum(
            (
                Decimal(str(line_item["weight"]["grossValue"]))
                for line_item in line_items
            ),
            Decimal("0.000")
        ).quantize(Decimal("0.001"))

        package_weight = self.calculate_weight(order)

        if line_items_gross_weight != package_weight:
            raise ValueError(
                f"Line-item gross weight ({line_items_gross_weight} kg) "
                f"does not match package weight ({package_weight} kg)."
            )

        return line_items, declared_value.quantize(
            Decimal("0.01")
        )
    # --------------------------------------------------
    # CREATE DHL SHIPMENT
    # --------------------------------------------------

    def create_shipment(self, order):

        url = f"{self.base_url}/shipments"

     

        payload = self.build_payload(order)

        logger.info(
                    "DHL shipment payload: %s",
                    json.dumps(payload, indent=2, default=str)
                )

        try:

            response = requests.post(
                url,
                json=payload,
                headers=self.get_headers(),
                timeout=60
            )

            response.raise_for_status()

            data = response.json()

            tracking_number = data.get("shipmentTrackingNumber")

            if not tracking_number:
                logger.error(
                    "DHL response did not contain shipmentTrackingNumber."
                )
                raise ValueError(
                    "DHL did not return a shipment tracking number."
                )

            return data

        except requests.exceptions.HTTPError as e:

            logger.error(
                "DHL shipment API returned HTTP %s.",
                response.status_code
            )

            # Keep the DHL validation details available to the caller.
            raise Exception(
                f"DHL shipment creation failed: {response.text}"
            ) from e

        except requests.exceptions.RequestException as e:

            logger.exception("DHL shipment API request failed.")

            raise Exception(
                f"DHL connection error: {str(e)}"
            ) from e



    def track_shipment(self, tracking_number):
        if not tracking_number or not str(tracking_number).strip():
            raise ValueError("DHL tracking number is required.")

        tracking_number = str(tracking_number).strip()

        url = (
            f"{self.base_url}/shipments/"
            f"{tracking_number}/tracking"
        )

        try:
            response = requests.get(
                url,
                headers=self.get_headers(),
                timeout=60
            )

            response.raise_for_status()

            return response.json()

        except requests.exceptions.HTTPError as e:
            logger.error(
                "DHL tracking API returned HTTP %s: %s",
                response.status_code,
                response.text
            )
            raise Exception(
                f"DHL tracking failed: {response.text}"
            ) from e

        except requests.exceptions.RequestException as e:
            logger.exception("DHL tracking API request failed.")
            raise Exception(
                f"DHL tracking connection error: {str(e)}"
            ) from e

    
    def create_pickup(self, order, planned_pickup_datetime, close_time="18:00"):
        """
        Create an on-demand DHL pickup for an existing DHL shipment.
        Pickup date/time must be timezone-aware.
        """

        from datetime import datetime
        from zoneinfo import ZoneInfo

        dubai_tz = ZoneInfo("Asia/Dubai")

        # Prevent duplicate pickup bookings.
        if order.dhl_pickup_confirmation_number:
            raise ValueError(
                f"Pickup already booked: "
                f"{order.dhl_pickup_confirmation_number}"
            )

        if not order.tracking_number:
            raise ValueError(
                "Create the DHL shipment before requesting its pickup."
            )

        if not isinstance(planned_pickup_datetime, datetime):
            raise ValueError("A valid pickup datetime is required.")

        if planned_pickup_datetime.tzinfo is None:
            raise ValueError("Pickup datetime must be timezone-aware.")

        pickup_datetime = planned_pickup_datetime.astimezone(dubai_tz)
        now_dubai = timezone.now().astimezone(dubai_tz)

        if pickup_datetime <= now_dubai:
            raise ValueError("Pickup datetime must be in the future.")

        if (pickup_datetime.date() - now_dubai.date()).days > 10:
            raise ValueError(
                "DHL pickup date cannot be more than 10 days ahead."
            )

        if close_time != "18:00":
            raise ValueError("Pickup closing time must be 18:00.")

        if pickup_datetime.strftime("%H:%M") != "10:00":
            raise ValueError("Pickup ready time must be 10:00 AM Dubai time.")

        # Validate existing shipment package details without invoking
        # customs line-item validation from the shipment builder.
        weight = self.calculate_weight(order)
        dimensions = self.calculate_dimensions(order)

        if not self.account_number:
            raise ValueError("DHL account number is missing.")

        shipper_country = (
            settings.DHL_SHIPPER_COUNTRY or ""
        ).strip().upper()

        receiver_country = (order.country or "").strip().upper()

        if len(shipper_country) != 2 or len(receiver_country) != 2:
            raise ValueError("Valid shipper and receiver country codes are required.")

        product_code = getattr(settings, "DHL_PRODUCT_CODE", "P")

        if not product_code:
            raise ValueError("DHL product code is missing.")

        shipper_address = {
            "addressLine1": settings.DHL_SHIPPER_ADDRESS,
            "cityName": settings.DHL_SHIPPER_CITY,
            "postalCode": settings.DHL_SHIPPER_POSTAL_CODE,
            "countryCode": shipper_country,
        }

        shipper_contact = {
            "companyName": settings.DHL_SHIPPER_NAME,
            "fullName": settings.DHL_SHIPPER_NAME,
            "phone": settings.DHL_SHIPPER_PHONE,
        }

        account = {
            "typeCode": "shipper",
            "number": self.account_number.strip(),
        }

        pickup_payload = {
            "plannedPickupDateAndTime": (
                pickup_datetime.strftime("%Y-%m-%dT%H:%M:%S GMT+04:00")
            ),
            "closeTime": close_time,
            "location": "VENICE VISION shop, Bur Dubai",
            "locationType": "business",
            "accounts": [account],
            "customerDetails": {
                "shipperDetails": {
                    "postalAddress": shipper_address,
                    "contactInformation": shipper_contact,
                }
            },
            "shipmentDetails": [
                {
                    "productCode": product_code,
                    "accounts": [account],
                    "shipmentTrackingNumber": str(order.tracking_number),
                    "isCustomsDeclarable": (
                        shipper_country != receiver_country
                    ),
                    "unitOfMeasurement": "metric",
                    "packages": [
                        {
                            "weight": float(weight),
                            "dimensions": {
                                "length": float(dimensions["length"]),
                                "width": float(dimensions["width"]),
                                "height": float(dimensions["height"]),
                            },
                        }
                    ],
                }
            ],
        }

        url = f"{self.base_url}/pickups"

        try:
            response = requests.post(
                url,
                json=pickup_payload,
                headers=self.get_headers(),
                timeout=60,
            )

            response.raise_for_status()
            data = response.json()

            confirmation_numbers = data.get(
                "dispatchConfirmationNumbers", []
            )

            if not confirmation_numbers:
                raise ValueError(
                    "DHL did not return a pickup confirmation number."
                )

            order.dhl_pickup_confirmation_number = str(
                confirmation_numbers[0]
            )
            order.dhl_pickup_status = "booked"
            order.dhl_pickup_scheduled_at = pickup_datetime
            order.dhl_pickup_response = data

            order.save(update_fields=[
                "dhl_pickup_confirmation_number",
                "dhl_pickup_status",
                "dhl_pickup_scheduled_at",
                "dhl_pickup_response",
            ])

            return data

        except requests.exceptions.HTTPError as e:
            logger.error(
                "DHL pickup API returned HTTP %s: %s",
                response.status_code,
                response.text,
            )
            raise Exception(
                f"DHL pickup booking failed: {response.text}"
            ) from e

        except requests.exceptions.RequestException as e:
            logger.exception("DHL pickup request failed.")
            raise Exception(
                f"DHL pickup connection error: {str(e)}"
            ) from e

    # --------------------------------------------------
    # GET AVAILABLE DHL PRODUCTS
    # --------------------------------------------------

    
    def get_available_products(
        self,
        order,
        package_override=None,
        planned_shipping_date=None,
    ):
        """
        Check DHL product availability.

        package_override is optional and can be used to test
        the exact packed dimensions entered in MyDHL+.

        Example:
        {
            "weight": 1.2,
            "length": 30,
            "width": 25,
            "height": 20,
        }
        """

        # --------------------------------------------------
        # 1. GET PACKAGE DETAILS
        # --------------------------------------------------

        if package_override:
            weight = Decimal(str(package_override["weight"]))

            dimensions = {
                "length": Decimal(str(package_override["length"])),
                "width": Decimal(str(package_override["width"])),
                "height": Decimal(str(package_override["height"])),
            }
        else:
            weight = self.calculate_weight(order)
            dimensions = self.calculate_dimensions(order)

        if not weight.is_finite() or weight <= 0:
            raise ValueError("Shipment weight must be greater than zero.")

        for dimension, value in dimensions.items():
            if not value.is_finite() or value <= 0:
                raise ValueError(
                    f"Shipment {dimension} must be greater than zero."
                )

        # --------------------------------------------------
        # 2. VALIDATE ADDRESSES
        # --------------------------------------------------

        origin_country = (
            settings.DHL_SHIPPER_COUNTRY or ""
        ).strip().upper()

        origin_city = (
            settings.DHL_SHIPPER_CITY or ""
        ).strip()

        destination_country = (
            order.country or ""
        ).strip().upper()

        destination_city = (
            order.city or ""
        ).strip()

        destination_postal_code = (
            order.postal_code or ""
        ).strip()

        if not origin_country or not origin_city:
            raise ValueError("DHL shipper country or city is missing.")

        if not destination_country or not destination_city:
            raise ValueError("Destination country or city is missing.")

        if len(origin_country) != 2 or not origin_country.isalpha():
            raise ValueError("Invalid DHL shipper country code.")

        if len(destination_country) != 2 or not destination_country.isalpha():
            raise ValueError("Invalid destination country code.")

        if not destination_postal_code:
            raise ValueError("Destination postal code is required.")

        if not self.account_number:
            raise ValueError("DHL account number is missing.")

        # --------------------------------------------------
        # 3. PLANNED SHIPPING DATE
        # --------------------------------------------------

        if planned_shipping_date:
            shipping_date = str(planned_shipping_date)
        else:
            shipping_date = timezone.localdate().strftime("%Y-%m-%d")

        # --------------------------------------------------
        # 4. CUSTOMS DECLARATION
        # --------------------------------------------------

        is_customs_declarable = (
            origin_country != destination_country
        )

        # --------------------------------------------------
        # 5. BUILD API PARAMETERS
        # --------------------------------------------------

        params = {
            "accountNumber": self.account_number.strip(),

            "originCountryCode": origin_country,
            "originCityName": origin_city,

            "destinationCountryCode": destination_country,
            "destinationCityName": destination_city,
            "destinationPostalCode": destination_postal_code,

            "weight": float(weight),

            "length": float(dimensions["length"]),
            "width": float(dimensions["width"]),
            "height": float(dimensions["height"]),

            "plannedShippingDate": shipping_date,

            "isCustomsDeclarable": str(
                is_customs_declarable
            ).lower(),

            "unitOfMeasurement": "metric",
        }

        # Only send origin postal code when DHL has confirmed
        # an actual valid postal code for the shipper address.
        origin_postal_code = str(
            getattr(settings, "DHL_SHIPPER_POSTAL_CODE", "") or ""
        ).strip()

        if origin_postal_code and origin_postal_code != "00000":
            params["originPostalCode"] = origin_postal_code

        url = f"{self.base_url}/products"

        # --------------------------------------------------
        # 6. LOG REQUEST DETAILS
        # --------------------------------------------------

        logger.info(
            "DHL product availability request: "
            "origin=%s, destination=%s, "
            "weight=%s, dimensions=%s, date=%s, customs=%s",
            f"{origin_city}, {origin_country}",
            f"{destination_city}, {destination_country}",
            weight,
            dimensions,
            shipping_date,
            is_customs_declarable,
        )

        # --------------------------------------------------
        # 7. CALL DHL API
        # --------------------------------------------------

        try:
            response = requests.get(
                url,
                headers=self.get_headers(),
                params=params,
                timeout=60,
            )

            response.raise_for_status()

            data = response.json()

            logger.info(
                "DHL product availability successful. HTTP %s",
                response.status_code,
            )

            return data

        except requests.exceptions.HTTPError as e:

            logger.error(
                "DHL products API returned HTTP %s: %s",
                response.status_code,
                response.text,
            )

            raise Exception(
                f"DHL product availability failed: {response.text}"
            ) from e

        except requests.exceptions.RequestException as e:

            logger.exception("DHL products API request failed.")

            raise Exception(
                f"DHL connection error: {str(e)}"
            ) from e
            
    
    # --------------------------------------------------
    # GET ACTUAL DHL SHIPPING RATES
    # --------------------------------------------------

    
    def get_shipping_rates(
        self,
        items,
        destination,
        planned_shipping_date=None,
    ):
        """
        Fetch account-specific DHL shipping rates.
        """

        weight = Decimal("0.00")
        length = Decimal("0.00")
        width = Decimal("0.00")
        height = Decimal("0.00")

        items = list(items)

        if not items:
            raise ValueError("Cart is empty.")

        # Calculate total package weight and dimensions
        for item in items:

            product = item.product

            if not product:
                raise ValueError(
                    f"Product missing for cart item {item.id}"
                )

            product_weight = Decimal(str(
                product.gross_weight
                if product.gross_weight is not None
                else product.weight or 0
            ))
            product_length = Decimal(str(product.length or 0))
            product_width = Decimal(str(product.width or 0))
            product_height = Decimal(str(product.height or 0))

            if product_weight <= 0:
                raise ValueError(
                    f"Invalid weight for {product.name}"
                )

            if not all([
                product_length > 0,
                product_width > 0,
                product_height > 0
            ]):
                raise ValueError(
                    f"Invalid dimensions for {product.name}"
                )

            weight += product_weight * item.quantity
            length = max(length, product_length)
            width = max(width, product_width)
            height += product_height * item.quantity

        origin_country = settings.DHL_SHIPPER_COUNTRY.strip().upper()
        destination_country = destination["country"].strip().upper()

        if not self.account_number:
            raise ValueError("DHL account number is missing.")

        if not settings.DHL_SHIPPER_CITY:
            raise ValueError("DHL shipper city is missing.")

        if not settings.DHL_SHIPPER_POSTAL_CODE:
            raise ValueError("DHL shipper postal code is missing.")

        shipping_date = (
            planned_shipping_date
            or timezone.localdate().strftime("%Y-%m-%d")
        )

        is_customs_declarable = (
            origin_country != destination_country
        )

        payload = {
            "customerDetails": {
                "shipperDetails": {
                    "cityName": settings.DHL_SHIPPER_CITY,
                    "postalCode": settings.DHL_SHIPPER_POSTAL_CODE,
                    "countryCode": origin_country,
                    "addressLine1": settings.DHL_SHIPPER_ADDRESS,
                },
                "receiverDetails": {
                    "cityName": destination["city"],
                    "postalCode": destination["postal_code"],
                    "countryCode": destination_country,
                    "addressLine1": destination["address_line_1"],
                    "addressLine2": (
                        destination.get("address_line_2")
                        or destination["address_line_1"]
                    ),
                }
            },

            "accounts": [
                {
                    "typeCode": "shipper",
                    "number": self.account_number.strip()
                }
            ],

            "plannedShippingDateAndTime": (
                f"{shipping_date}T12:00:00 GMT+04:00"
            ),

            "unitOfMeasurement": "metric",
            "isCustomsDeclarable": is_customs_declarable,

            "packages": [
                {
                    "weight": float(weight),
                    "dimensions": {
                        "length": float(length),
                        "width": float(width),
                        "height": float(height)
                    }
                }
            ]
        }

        url = f"{self.base_url}/rates"

        try:
            response = requests.post(
                url,
                json=payload,
                headers=self.get_headers(),
                timeout=60
            )

            response.raise_for_status()

            data = response.json()
            logger.info(
                "DHL RATES RESPONSE: %s",
                json.dumps(data, indent=2, default=str)
            )

            rates = []

            for product in data.get("products", []):

                prices = product.get("totalPrice", [])

                # Prefer DHL account billing price
                selected_price = next(
                    (
                        price for price in prices
                        if price.get("currencyType") == "BILLC"
                    ),
                    None
                )

                if not selected_price:
                    continue

                price_value = selected_price.get("price")

                if price_value is None:
                    raise ValueError(
                        "DHL billing rate is missing its price."
                    )

                configured_currency = (
                    settings.DHL_BILLING_CURRENCY.strip().upper()
                )

                currency = (
                    selected_price.get("priceCurrency")
                    or configured_currency
                ).strip().upper()

                if currency != configured_currency:
                    raise ValueError(
                        f"Unexpected DHL billing currency: {currency}"
                    )

                rates.append({
                    "service_code": product.get("productCode"),
                    "service_name": product.get("productName"),
                    "price": str(price_value),
                    "currency": currency,
                })

            # Validate after processing all DHL products
            if not rates:
                raise ValueError(
                    "DHL returned no account billing rates."
                )

            return rates

        except requests.exceptions.HTTPError as e:
            logger.error(
                "DHL rates API error %s: %s",
                response.status_code,
                response.text
            )
            raise ValueError(
                f"DHL rate request failed: {response.text}"
            ) from e

        except requests.exceptions.RequestException as e:
            logger.exception("DHL rates connection failed.")
            raise ValueError(
                "Unable to connect to DHL rates API."
            ) from e
