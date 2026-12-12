
import json
from django.http import JsonResponse
from django.shortcuts import get_object_or_404
from rest_framework.decorators import APIView, api_view, authentication_classes, permission_classes
from rest_framework.permissions import IsAdminUser, IsAuthenticated, AllowAny
from rest_framework.response import Response
from rest_framework import status
import stripe
from ChronasAdmin.models import Coupon, Notification, Product, Order, OrderItem, ProductVariant, ShippingPartner, SubCategory, LocalDeliveryRequest
from ChronusUser.utils import apply_coupon_to_order
from .models import GuestSession, Cart, CartItem, Wishlist, Review
from ChronasAdmin.models import Category, Brand, Product, Order, Coupon, SubCategory
from django.db.models import Q
from django.views.decorators.http import require_http_methods
from django.views.decorators.csrf import csrf_exempt
from django.db.models import Avg, Count
from ChronasAdmin.models import ProductColor
from ChronasAdmin.models import FineArtSize, Frame, Material, ProductSize
from .models import Address

# ===============================
# GUEST SESSION
# ===============================
@api_view(["POST"])
@permission_classes([AllowAny])
def create_guest(request):
    guest = GuestSession.objects.create()
    return Response({"guest_id": str(guest.guest_id)})


def get_cart(request):
    if request.user.is_authenticated:
        cart, _ = Cart.objects.get_or_create(user=request.user)

    else:
        guest_id = (
            request.headers.get("x-guest-id")
            or request.META.get("HTTP_X_GUEST_ID")
        )

        if not guest_id:
            raise Exception("guest_id header required for guest user")

        cart = Cart.objects.filter(guest_id=guest_id).order_by("-id").first()

        if not cart:
            cart = Cart.objects.create(guest_id=guest_id)

    return cart


@api_view(["POST"])
@permission_classes([AllowAny])
def create_local_delivery_request(request):
    from decimal import Decimal
    from django.db import transaction

    try:
        # 1. Get the customer's cart
        try:
            cart = get_cart(request)
        except Exception as e:
            return Response({"error": str(e)}, status=400)

        cart_items = CartItem.objects.select_related(
            "product",
            "variant",
            "size",
            "product_size",
            "product_size__color",
            "frame",
            "material"
        ).filter(cart=cart)

        if not cart_items.exists():
            return Response({"error": "Cart is empty"}, status=400)

        # 2. Get customer and delivery details
        if request.user.is_authenticated:
            user = request.user
            guest_id = None
        else:
            user = None
            guest_id = (
                request.headers.get("X-Guest-Id")
                or request.META.get("HTTP_X_GUEST_ID")
            )

        address_id = request.data.get("address_id")
        address = None

        if user and address_id:
            address = Address.objects.filter(
                id=address_id,
                user=user
            ).first()

            if not address:
                return Response(
                    {"error": "Saved address not found"},
                    status=404
                )

            customer_name = address.full_name
            phone = address.phone

            delivery_address = {
                "address_line_1": address.address_line_1,
                "address_line_2": address.address_line_2 or "",
                "city": address.city,
                "state": address.state,
                "country": address.country,
                "postal_code": address.postal_code,
            }

        else:
            customer_name = (
                request.data.get("name")
                or (
                    f"{request.data.get('first_name', '')} "
                    f"{request.data.get('last_name', '')}"
                ).strip()
            )

            phone = request.data.get("phone", "")

            delivery_address = {
                "address_line_1": request.data.get("address_line_1", ""),
                "address_line_2": request.data.get("address_line_2", ""),
                "city": request.data.get("city", ""),
                "state": request.data.get("state", ""),
                "country": request.data.get("country", ""),
                "postal_code": request.data.get("postal_code", ""),
            }

        email = (
            request.data.get("email")
            or (user.email if user else "")
        )

        required_fields = {
            "name": customer_name,
            "email": email,
            "phone": phone,
            "address_line_1": delivery_address["address_line_1"],
            "city": delivery_address["city"],
            "country": delivery_address["country"],
            "postal_code": delivery_address["postal_code"],
        }

        missing_fields = [
            field for field, value in required_fields.items()
            if not value or not str(value).strip()
        ]

        if missing_fields:
            return Response(
                {
                    "error": "Please provide all required details",
                    "missing_fields": missing_fields
                },
                status=400
            )

        # 3. Calculate subtotal and create product snapshots
        subtotal = Decimal("0.00")
        item_snapshots = []

        for item in cart_items:
            if item.quantity <= 0:
                return Response(
                    {"error": "Invalid cart item quantity"},
                    status=400
                )

            unit_price = Decimal(str(item.price))
            line_total = unit_price * item.quantity
            subtotal += line_total

            item_snapshots.append({
                "product_id": item.product_id,
                "product_name": item.product.name,
                "quantity": item.quantity,
                "unit_price": str(unit_price),
                "line_total": str(line_total),
                "variant_id": item.variant_id,
                "variant_sku": item.variant.sku if item.variant else None,
                "product_size_id": item.product_size_id,
                "selected_size": (
                    item.product_size.size if item.product_size
                    else item.size.size if item.size
                    else None
                ),
                "selected_color": (
                    item.product_size.color.color_name
                    if item.product_size and item.product_size.color
                    else None
                ),
                "frame": item.frame.name if item.frame else None,
                "material": item.material.name if item.material else None,
            })

        subtotal = subtotal.quantize(Decimal("0.01"))

        # 4. Save the local delivery request
        with transaction.atomic():
            delivery_request = LocalDeliveryRequest.objects.create(
                user=user,
                guest_id=guest_id,
                customer_name=customer_name,
                email=email,
                phone=phone,
                delivery_address=delivery_address,
                items=item_snapshots,
                subtotal=subtotal,
                currency="AED",
                status="pending_confirmation",
            )

        # 5. Prepare WhatsApp message
        address_text = ", ".join(
            str(value) for value in delivery_address.values() if value
        )

        message = (
            f"Hello, I would like to request Local Same-Day Delivery.\n\n"
            f"Request ID: {delivery_request.request_id}\n"
            f"Name: {customer_name}\n"
            f"Phone: {phone}\n"
            f"Email: {email}\n"
            f"Delivery Address: {address_text}\n"
            f"Subtotal: AED {subtotal}\n"
            f"Items: {len(item_snapshots)}"
        )

        return Response(
            {
                "message": "Local delivery request created successfully",
                "request_id": delivery_request.request_id,
                "status": delivery_request.status,
                "subtotal": str(subtotal),
                "currency": "AED",
                "whatsapp_message": message,
            },
            status=201
        )

    except Exception:
        import logging
        logging.getLogger(__name__).exception(
            "Local delivery request creation failed"
        )
        return Response(
            {"error": "Unable to create local delivery request"},
            status=500
        )

# ===============================
# CART
# ===============================
# @api_view(["POST"])
# @permission_classes([AllowAny])
# def add_to_cart(request):
#     product_id = request.data.get("product_id")
#     variant_id = request.data.get("variant_id")

#     size_id = request.data.get("size_id")
#     frame_id = request.data.get("frame_id")
#     material_id = request.data.get("material_id")

#     try:
#         qty = int(request.data.get("quantity", 1))
#     except (TypeError, ValueError):
#         return Response({"error": "Invalid quantity"}, status=400)

#     if not product_id:
#         return Response({"error": "product_id required"}, status=400)

#     if qty <= 0:
#         return Response({"error": "Invalid quantity"}, status=400)

#     cart = get_cart(request)
#     product = get_object_or_404(Product, id=product_id)

#     # =====================================================
#     # VARIANT PRODUCTS
#     # =====================================================
#     if product.product_type == "variant":

#         if not variant_id:
#             return Response(
#                 {"error": "variant_id is required"},
#                 status=400
#             )

#         variant = get_object_or_404(
#             ProductVariant,
#             id=variant_id,
#             product=product
#         )

#         if not variant.is_active:
#             return Response(
#                 {"error": "Variant is inactive"},
#                 status=400
#             )

#         if variant.stock < qty:
#             return Response(
#                 {"error": "Insufficient stock"},
#                 status=400
#             )

#         item, created = CartItem.objects.get_or_create(
#             cart=cart,
#             product=product,
#             variant=variant,
#             defaults={
#                 "quantity": qty,
#                 "price": product.price
#             }
#         )

#         if not created:

#             if item.quantity + qty > variant.stock:
#                 return Response(
#                     {"error": "Insufficient stock"},
#                     status=400
#                 )

#             item.quantity += qty
#             item.price = product.price
#             item.save()

#         return Response({"message": "Added to cart"})

#     # =====================================================
#     # FINE ART PRODUCTS (UNCHANGED)
#     # =====================================================

#     size = None
#     frame = None
#     material = None

#     price = product.price

#     if size_id:
#         size = get_object_or_404(
#             FineArtSize,
#             id=size_id,
#             product=product
#         )
#         price = size.price

#     if frame_id:
#         frame = get_object_or_404(
#             Frame,
#             id=frame_id,
#             products=product
#         )
#         price += frame.extra_price

#     if material_id:
#         material = get_object_or_404(
#             Material,
#             id=material_id,
#             products=product
#         )
#         price += material.extra_price

#     item, created = CartItem.objects.get_or_create(
#         cart=cart,
#         product=product,
#         size=size,
#         frame=frame,
#         material=material,
#         defaults={
#             "quantity": qty,
#             "price": price
#         }
#     )

#     if not created:
#         item.quantity += qty
#         item.price = price
#         item.save()

#     return Response({"message": "Added to cart"})


# from ChronusUser.currency import convert_price

# @api_view(["GET"])
# @permission_classes([AllowAny])
# def view_cart(request):
#     currency = request.GET.get(
#         "currency",
#         "AED"
#     ).upper()

#     cart = get_cart(request)

#     items = CartItem.objects.select_related(
#         "product",
#         "variant",
#         "size",
#         "frame",
#         "material"
#     ).prefetch_related(
#         "variant__options",
#         "variant__images"
#     ).filter(cart=cart)

#     subtotal = 0
#     data = []

#     for item in items:

#         converted_price = convert_price(
#             item.price,
#             currency
#         )

#         total = converted_price * item.quantity
#         subtotal += total

#         data.append({
#             "id": item.id,

#             "product_id": item.product.id,
#             "product": item.product.name,
#             "product_type": item.product.product_type,

#             "price": round(
#                 converted_price,
#                 2
#             ),

#             "currency": currency,

#             # ------------------------
#             # Fine Art
#             # ------------------------
#             "size": (
#                 item.size.size
#                 if item.size
#                 else None
#             ),

#             "frame": (
#                 item.frame.name
#                 if item.frame
#                 else None
#             ),

#             "material": (
#                 item.material.name
#                 if item.material
#                 else None
#             ),

#             # ------------------------
#             # Variant
#             # ------------------------
#             "variant": (
#                 {
#                     "id": item.variant.id,
#                     "sku": item.variant.sku,
#                     "stock": item.variant.stock,

#                     "options": [
#                         {
#                             "option_name": option.option_name,
#                             "option_value": option.option_value
#                         }
#                         for option in item.variant.options.all()
#                     ],

#                     "images": [
#                         image.image.url
#                         for image in item.variant.images.all()
#                         if image.image
#                     ]
#                 }
#                 if item.variant
#                 else None
#             ),

#             # ------------------------
#             # Image
#             # ------------------------
#             "image": (
#                 item.variant.images.first().image.url
#                 if (
#                     item.variant
#                     and item.variant.images.exists()
#                 )
#                 else (
#                     item.product.image.url
#                     if item.product.image
#                     else None
#                 )
#             ),

#             "quantity": item.quantity,

#             "total": round(
#                 total,
#                 2
#             )
#         })

#     return Response({
#         "currency": currency,
#         "items": data,
#         "subtotal": round(
#             subtotal,
#             2
#         )
#     })


# Add this import alongside your other ChronasAdmin model imports:
# from ChronasAdmin.models import ProductSize


@api_view(["POST"])
@permission_classes([AllowAny])
def add_to_cart(request):
    product_id = request.data.get("product_id")
    variant_id = request.data.get("variant_id")
    product_size_id = request.data.get("product_size_id")
    size_id = request.data.get("size_id")  # Existing Fine Art size ID
    frame_id = request.data.get("frame_id")
    material_id = request.data.get("material_id")

    try:
        qty = int(request.data.get("quantity", 1))
    except (TypeError, ValueError):
        return Response({"error": "Invalid quantity"}, status=400)

    if not product_id:
        return Response({"error": "product_id required"}, status=400)

    if qty <= 0:
        return Response({"error": "Invalid quantity"}, status=400)

    cart = get_cart(request)
    product = get_object_or_404(Product, id=product_id)

    # Size-pricing products use ProductSize, not generic ProductVariant.
    if product.product_type == "variant" and product.has_size_pricing:
        if not product_size_id:
            return Response(
                {"error": "product_size_id is required"},
                status=400
            )

        product_size = get_object_or_404(
            ProductSize,
            id=product_size_id,
            product=product
        )

        if product_size.stock < qty:
            return Response({"error": "Insufficient stock"}, status=400)

        item, created = CartItem.objects.get_or_create(
            cart=cart,
            product=product,
            product_size=product_size,
            defaults={
                "quantity": qty,
                "price": product_size.price
            }
        )

        if not created:
            if item.quantity + qty > product_size.stock:
                return Response({"error": "Insufficient stock"}, status=400)

            item.quantity += qty
            item.price = product_size.price
            item.save(update_fields=["quantity", "price"])

        return Response({"message": "Added to cart"})

    # Generic SKU variants: existing behaviour retained.
    if product.product_type == "variant":
        if not variant_id:
            return Response(
                {"error": "variant_id is required"},
                status=400
            )

        variant = get_object_or_404(
            ProductVariant,
            id=variant_id,
            product=product
        )

        if not variant.is_active:
            return Response({"error": "Variant is inactive"}, status=400)

        if variant.stock < qty:
            return Response({"error": "Insufficient stock"}, status=400)

        item, created = CartItem.objects.get_or_create(
            cart=cart,
            product=product,
            variant=variant,
            defaults={
                "quantity": qty,
                "price": product.price
            }
        )

        if not created:
            if item.quantity + qty > variant.stock:
                return Response({"error": "Insufficient stock"}, status=400)

            item.quantity += qty
            item.price = product.price
            item.save(update_fields=["quantity", "price"])

        return Response({"message": "Added to cart"})

    # Fine Art products: existing size/frame/material behaviour retained.
    size = None
    frame = None
    material = None
    price = product.price

    if size_id:
        size = get_object_or_404(
            FineArtSize,
            id=size_id,
            product=product
        )
        # price = size.price
        price += size.price

    if frame_id:
        frame = get_object_or_404(
            Frame,
            id=frame_id,
            products=product
        )
        price += frame.extra_price

    if material_id:
        material = get_object_or_404(
            Material,
            id=material_id,
            products=product
        )
        price += material.extra_price

    item, created = CartItem.objects.get_or_create(
        cart=cart,
        product=product,
        size=size,
        frame=frame,
        material=material,
        defaults={
            "quantity": qty,
            "price": price
        }
    )

    if not created:
        item.quantity += qty
        item.price = price
        item.save(update_fields=["quantity", "price"])

    return Response({"message": "Added to cart"})


@api_view(["GET"])
@permission_classes([AllowAny])
def view_cart(request):
    currency = request.GET.get("currency", "AED").upper()
    cart = get_cart(request)

    items = CartItem.objects.select_related(
        "product",
        "variant",
        "size",
        "product_size",
        "product_size__color",
        "frame",
        "material"
    ).prefetch_related(
        "variant__options",
        "variant__images",
        "product_size__color__gallery"
    ).filter(cart=cart)

    subtotal = 0
    data = []

    for item in items:
        converted_price = convert_price(item.price, currency)
        total = converted_price * item.quantity
        subtotal += total

        selected_color = (
            item.product_size.color
            if item.product_size and item.product_size.color
            else None
        )

        color_image = None
        if selected_color:
            if selected_color.image:
                color_image = selected_color.image.url
            else:
                first_color_image = selected_color.gallery.first()
                if first_color_image and first_color_image.image:
                    color_image = first_color_image.image.url

        variant_image = None
        if item.variant:
            first_variant_image = item.variant.images.first()
            if first_variant_image and first_variant_image.image:
                variant_image = first_variant_image.image.url

        product_image = (
            item.product.image.url
            if item.product.image
            else None
        )

        data.append({
            "id": item.id,
            "product_id": item.product.id,
            "product": item.product.name,
            "product_type": item.product.product_type,
            "price": round(converted_price, 2),
            "currency": currency,

            # Existing Fine Art selection
            "size": item.size.size if item.size else None,
            "frame": item.frame.name if item.frame else None,
            "material": item.material.name if item.material else None,

            # New size-pricing selection
            "product_size": (
                {
                    "id": item.product_size.id,
                    "size": item.product_size.size,
                    "color_id": selected_color.id if selected_color else None,
                    "color_name": (
                        selected_color.color_name if selected_color else None
                    ),
                    "stock": item.product_size.stock
                }
                if item.product_size
                else None
            ),

            # Existing generic SKU variant selection
            "variant": (
                {
                    "id": item.variant.id,
                    "sku": item.variant.sku,
                    "stock": item.variant.stock,
                    "options": [
                        {
                            "option_name": option.option_name,
                            "option_value": option.option_value
                        }
                        for option in item.variant.options.all()
                    ],
                    "images": [
                        image.image.url
                        for image in item.variant.images.all()
                        if image.image
                    ]
                }
                if item.variant
                else None
            ),

            "image": color_image or variant_image or product_image,
            "quantity": item.quantity,
            "total": round(total, 2)
        })

    return Response({
        "currency": currency,
        "items": data,
        "subtotal": round(subtotal, 2)
    })


from django.db import transaction
from decimal import Decimal


@api_view(["POST"])
@permission_classes([AllowAny])
@transaction.atomic
def checkout(request):
    currency = request.data.get("currency", "AED").upper()

    # 1. Select shipping partner
    shipping_partner_id = request.data.get("shipping_partner_id")
    if not shipping_partner_id:
        return Response(
            {"error": "Please select a shipping partner"},
            status=400
        )

    shipping_partner = ShippingPartner.objects.filter(
        id=shipping_partner_id,
        availability="available"
    ).first()

    if not shipping_partner:
        return Response(
            {"error": "Selected shipping partner is unavailable"},
            status=400
        )

    # 2. Get cart
    cart = get_cart(request)
    items = CartItem.objects.select_related(
        "product",
        "variant",
        "size",
        "product_size",
        "product_size__color",
        "frame",
        "material"
    ).filter(cart=cart)

    if not items.exists():
        return Response({"error": "Cart is empty"}, status=400)

    # 3. Calculate subtotal
    subtotal = Decimal("0.00")
    for item in items:
        subtotal += item.quantity * item.price

    # 4. Calculate shipping and total
    # shipping_charge = shipping_partner.shipping_charge
    # total = subtotal + shipping_charge



    # 5. Validate stock and lock the relevant stock rows.
    stock_updates = []

    for item in items:
        product = item.product

        # Size-pricing products: stock belongs to ProductSize.
        if product.product_type == "variant" and product.has_size_pricing:
            if not item.product_size_id:
                return Response(
                    {"error": f"Size selection missing for {product.name}"},
                    status=400
                )

            product_size = ProductSize.objects.select_for_update().filter(
                id=item.product_size_id,
                product=product
            ).first()

            if not product_size:
                return Response(
                    {"error": f"Selected size no longer exists for {product.name}"},
                    status=400
                )

            if product_size.stock < item.quantity:
                return Response(
                    {
                        "error": (
                            f"Only {product_size.stock} item(s) available "
                            f"for {product.name}"
                        )
                    },
                    status=400
                )

            stock_updates.append((product_size, item.quantity))

        # Generic SKU variants: existing behaviour retained.
        elif product.product_type == "variant":
            if not item.variant_id:
                return Response(
                    {"error": f"Variant missing for {product.name}"},
                    status=400
                )

            variant = ProductVariant.objects.select_for_update().filter(
                id=item.variant_id,
                product=product
            ).first()

            if not variant:
                return Response(
                    {"error": f"Selected variant no longer exists for {product.name}"},
                    status=400
                )

            if variant.stock < item.quantity:
                return Response(
                    {
                        "error": (
                            f"Only {variant.stock} item(s) available "
                            f"for {product.name}"
                        )
                    },
                    status=400
                )

            stock_updates.append((variant, item.quantity))

        # Fine Art / ordinary products: existing behaviour retained.
        # Fine Art: stock belongs to the selected FineArtSize.
        elif product.product_type == "fine_art":
            if not item.size_id:
                return Response(
                    {"error": f"Size selection missing for {product.name}"},
                    status=400
                )

            fine_art_size = FineArtSize.objects.select_for_update().filter(
                id=item.size_id,
                product=product
            ).first()

            if not fine_art_size:
                return Response(
                    {"error": f"Selected size no longer exists for {product.name}"},
                    status=400
                )

            if fine_art_size.stock < item.quantity:
                return Response(
                    {
                        "error": (
                            f"Only {fine_art_size.stock} item(s) available "
                            f"for {product.name} ({fine_art_size.size})"
                        )
                    },
                    status=400
                )

            stock_updates.append((fine_art_size, item.quantity))

        # Other non-variant products: preserve existing behaviour.
        else:
            locked_product = Product.objects.select_for_update().get(
                id=item.product_id
            )

            if locked_product.stock < item.quantity:
                return Response(
                    {
                        "error": (
                            f"Only {locked_product.stock} item(s) available "
                            f"for {product.name}"
                        )
                    },
                    status=400
                )

            stock_updates.append((locked_product, item.quantity))
    

    # 6. Guest checkout
    guest_id = None
    if not request.user.is_authenticated:
        guest_id = (
            request.headers.get("X-Guest-Id")
            or request.META.get("HTTP_X_GUEST_ID")
        )
        if not guest_id:
            return Response({"error": "guest_id required"}, status=400)

    # 7. Shipping address
    address_id = request.data.get("address_id")

    if request.user.is_authenticated and address_id:
        address = Address.objects.filter(
            id=address_id,
            user=request.user
        ).first()

        if not address:
            return Response({"error": "Address not found"}, status=404)

        receiver_name = address.full_name
        address_line_1 = address.address_line_1
        address_line_2 = address.address_line_2
        city = address.city
        state = address.state
        country = address.country
        postal_code = address.postal_code
        phone = address.phone

    else:
        receiver_name = (
            f"{request.data.get('first_name', '')} "
            f"{request.data.get('last_name', '')}"
        ).strip()
        phone = request.data.get("phone", "")
        address_line_1 = request.data.get("address_line_1", "")
        address_line_2 = request.data.get("address_line_2", "")
        city = request.data.get("city", "")
        state = request.data.get("state", "")
        country = request.data.get("country", "")
        postal_code = request.data.get("postal_code", "")

    # 8. Validate address
    # if not address_line_1 or not city or not country:
    #     return Response({"error": "Shipping address required"}, status=400)
    required_fields = {
    "receiver_name": receiver_name,
    "address_line_1": address_line_1,
    "city": city,
    "postal_code": postal_code,
    "country": country,
    }

    missing_fields = [
        field for field, value in required_fields.items()
        if not value or not str(value).strip()
    ]

    if missing_fields:
        return Response(
            {
                "error": "Complete shipping address is required",
                "missing_fields": missing_fields
            },
            status=400
        )
    # 9. Validate selected DHL service and recalculate its price

    if shipping_partner.name.strip().lower() != "dhl":
        return Response(
            {"error": "Only DHL shipping is currently supported"},
            status=400
        )

    dhl_service_code = request.data.get("dhl_service_code")

    if not dhl_service_code:
        return Response(
            {"error": "Please select a DHL shipping service"},
            status=400
        )

    destination = {
        "name": receiver_name,
        "address_line_1": address_line_1,
        "address_line_2": address_line_2 or "",
        "city": city,
        "state": state or "",
        "postal_code": postal_code,
        "country": country,
    }

    # Fetch fresh DHL rates from DHL
    dhl_service = DHLService()

    dhl_rates = dhl_service.get_shipping_rates(
        items=items,
        destination=destination
    )

    # Find the selected service in the fresh DHL response
    selected_rate = next(
        (
            rate for rate in dhl_rates
            if str(rate["service_code"]) == str(dhl_service_code)
            and Decimal(str(rate["price"])) > Decimal("0.00")
            and rate["currency"] == "AED"
        ),
        None
    )

    if not selected_rate:
        return Response(
            {
                "error": (
                    "The selected DHL service is unavailable. "
                    "Please refresh the shipping rates and select another service."
                )
            },
            status=400
        )

    # Apply the admin-configured markup
    config = DHLShippingRateConfig.get_config()

    dhl_price = Decimal(str(selected_rate["price"]))

    markup_percentage = Decimal(str(config.markup_percentage))

    markup_amount = (
        dhl_price * markup_percentage / Decimal("100")
    )

    shipping_charge = (
        dhl_price + markup_amount
    ).quantize(
        Decimal("0.01"),
        rounding=ROUND_HALF_UP
    )

    total = subtotal + shipping_charge

    dhl_service_name = selected_rate["service_name"]


    # 9. Create shipping address string
    shipping_address = (
        f"{receiver_name}, {address_line_1}, {address_line_2}, "
        f"{city}, {state}, {country}, {postal_code}"
    )

    # 10. Create order
    order = Order.objects.create(
        user=request.user if request.user.is_authenticated else None,
        guest_id=guest_id,
        email=request.data.get("email"),
        phone=phone,
        receiver_name=receiver_name,
        address_line_1=address_line_1,
        address_line_2=address_line_2,
        city=city,
        state=state,
        country=country,
        postal_code=postal_code,
        shipping_address=shipping_address,
        shipping_partner=shipping_partner,
        shipping_charge=shipping_charge,
        dhl_service_code=dhl_service_code,
        dhl_service_name=dhl_service_name,
        total_amount=total,
        currency=currency
    )

    # 11. Create notification
    Notification.objects.create(
        title="New Order Received",
        message=(
            f"Order #{order.id} has been placed for "
            f"{order.total_amount}"
        )
    )

    # 12. Create order items, preserving selected ProductSize.
    order_items = []
    for item in items:
        order_items.append(
            OrderItem(
                order=order,
                product=item.product,
                variant=item.variant,
                size=item.size,
                product_size=item.product_size,
                frame=item.frame,
                material=item.material,
                quantity=item.quantity,
                price=item.price
            )
        )

    OrderItem.objects.bulk_create(order_items)

    # 13. Deduct stock from the exact selected stock record.
    for stock_object, quantity in stock_updates:
        stock_object.stock -= quantity
        stock_object.save(update_fields=["stock"])

    # 14. Currency conversion
    converted_subtotal = convert_price(subtotal, currency)
    converted_shipping = convert_price(shipping_charge, currency)
    converted_total = convert_price(total, currency)

    # 15. Response
    return Response(
        {
            "order_id": order.id,
            "subtotal": converted_subtotal,
            "shipping_partner": {
                "id": shipping_partner.id,
                "name": shipping_partner.name,
                "service_code": dhl_service_code,
                "service_name": dhl_service_name
            },
            "shipping_charge": converted_shipping,
            "amount": converted_total,
            "currency": currency,
            "display_amount": converted_total
        },
        status=201
    )



@api_view(["DELETE"])
@permission_classes([AllowAny])
def remove_from_cart(request, product_id):
    cart = get_cart(request)

    try:
        item = CartItem.objects.get(id=product_id, cart=cart)
        item.delete()
        return Response({"message": "Item removed"})
    except CartItem.DoesNotExist:
        return Response({"error": "Item not found"}, status=404)

# ===============================
# WISHLIST
# ===============================
import uuid

@api_view(["POST"])
@permission_classes([AllowAny])
def add_to_wishlist(request):
    product_id = request.data.get("product_id")
    if not product_id:
        return Response({"error": "product_id required"}, status=400)

    product = get_object_or_404(Product, id=product_id)

    if request.user.is_authenticated:
        Wishlist.objects.get_or_create(user=request.user, product=product)
    else:
        guest_id = request.headers.get("guest_id")

        # auto create guest id if missing
        if not guest_id:
            guest_id = str(uuid.uuid4())

        Wishlist.objects.get_or_create(guest_id=guest_id, product=product)

        return Response({
            "message": "Added to wishlist",
            "guest_id": guest_id   # send back so frontend stores it
        })

    return Response({"message": "Added to wishlist"})

# ===============================
# REVIEW
# ===============================
@api_view(["POST"])
@permission_classes([AllowAny])
def add_review(request):
    product_id = request.data.get("product_id")
    rating = request.data.get("rating")
    comment = request.data.get("comment")

    if not product_id or not rating or not comment:
        return Response({"error": "product_id, rating, comment required"}, status=400)

    rating = int(rating)
    if rating < 1 or rating > 5:
        return Response({"error": "Rating must be between 1 and 5"}, status=400)

    if request.user.is_authenticated:
        review_name = (
            request.user.get_full_name()
            or request.user.username
        )
    else:
        review_name = request.data.get("name", "Guest")
    Review.objects.create(
        product_id=product_id,
        user=request.user if request.user.is_authenticated else None,
        name=review_name,
        rating=rating,
        comment=comment
    )

    return Response({"message": "Review added"})

@api_view(["PUT"])
@permission_classes([IsAuthenticated])
def edit_review(request, review_id):
    try:
        review = Review.objects.get(id=review_id)

        if review.user != request.user:
            return Response(
                {"error": "You can only edit your own review."},
                status=403
            )

        rating = request.data.get("rating")
        comment = request.data.get("comment")

        if rating is not None:
            rating = int(rating)

            if rating < 1 or rating > 5:
                return Response(
                    {"error": "Rating must be between 1 and 5"},
                    status=400
                )

            review.rating = rating

        if comment is not None:
            review.comment = comment

        review.save()

        return Response({
            "message": "Review updated successfully."
        })

    except Review.DoesNotExist:
        return Response(
            {"error": "Review not found"},
            status=404
        )

@api_view(["DELETE"])
@permission_classes([IsAuthenticated])
def delete_review(request, review_id):
    try:
        review = Review.objects.get(id=review_id)

        if review.user != request.user:
            return Response(
                {"error": "You can only delete your own review."},
                status=403
            )

        review.delete()

        return Response({
            "message": "Review deleted successfully."
        })

    except Review.DoesNotExist:
        return Response(
            {"error": "Review not found"},
            status=404
        )
from decimal import Decimal
 

# from django.db import transaction

# @api_view(["POST"])
# @permission_classes([AllowAny])
# @transaction.atomic
# def checkout(request):

#     currency = request.data.get(
#         "currency",
#         "AED"
#     ).upper()

#     # ----------------------------------
#     # 1. SELECT SHIPPING PARTNER
#     # ----------------------------------

#     shipping_partner_id = request.data.get(
#         "shipping_partner_id"
#     )

#     if not shipping_partner_id:
#         return Response(
#             {"error": "Please select a shipping partner"},
#             status=400
#         )

#     shipping_partner = ShippingPartner.objects.filter(
#         id=shipping_partner_id,
#         availability="available"
#     ).first()

#     if not shipping_partner:
#         return Response(
#             {"error": "Selected shipping partner is unavailable"},
#             status=400
#         )

#     # ----------------------------------
#     # 2. GET CART
#     # ----------------------------------

#     cart = get_cart(request)

#     items = CartItem.objects.select_related(
#         "product",
#         "variant",
#         "size",
#         "frame",
#         "material"
#     ).filter(
#         cart=cart
#     )

#     if not items.exists():
#         return Response(
#             {"error": "Cart is empty"},
#             status=400
#         )

#     # ----------------------------------
#     # 3. CALCULATE SUBTOTAL
#     # ----------------------------------

#     subtotal = Decimal("0.00")

#     for item in items:

#         subtotal += (
#             item.quantity * item.price
#         )

#     # ----------------------------------
#     # 4. CALCULATE SHIPPING AND TOTAL
#     # ----------------------------------

#     shipping_charge = (
#         shipping_partner.shipping_charge
#     )

#     total = subtotal + shipping_charge

#     # # ----------------------------------
#     # # 5. VALIDATE STOCK
#     # # ----------------------------------

#     # for item in items:

#     #     # VARIANT PRODUCTS

#     #     if item.product.product_type == "variant":

#     #         if not item.variant:

#     #             return Response(
#     #                 {
#     #                     "error": (
#     #                         f"Variant missing for "
#     #                         f"{item.product.name}"
#     #                     )
#     #                 },
#     #                 status=400
#     #             )

#     #         if item.variant.stock < item.quantity:

#     #             return Response(
#     #                 {
#     #                     "error": (
#     #                         f"Only {item.variant.stock} "
#     #                         f"item(s) available for "
#     #                         f"{item.product.name}"
#     #                     )
#     #                 },
#     #                 status=400
#     #             )

#     #     # FINE ART PRODUCTS

#     #     else:

#     #         if item.product.stock < item.quantity:

#     #             return Response(
#     #                 {
#     #                     "error": (
#     #                         f"Only {item.product.stock} "
#     #                         f"item(s) available for "
#     #                         f"{item.product.name}"
#     #                     )
#     #                 },
#     #                 status=400
#     #             )
#     # ----------------------------------
#     # 5. VALIDATE STOCK WITH ROW LOCKS
#     # ----------------------------------

#     stock_updates = []

#     for item in items:

#         if item.product.product_type == "variant":

#             if not item.variant:
#                 return Response(
#                     {
#                         "error": f"Variant missing for {item.product.name}"
#                     },
#                     status=400
#                 )

#             variant = ProductVariant.objects.select_for_update().get(
#                 id=item.variant_id
#             )

#             if variant.stock < item.quantity:
#                 return Response(
#                     {
#                         "error": (
#                             f"Only {variant.stock} item(s) available "
#                             f"for {item.product.name}"
#                         )
#                     },
#                     status=400
#                 )

#             stock_updates.append((variant, item.quantity))

#         else:

#             product = Product.objects.select_for_update().get(
#                 id=item.product_id
#             )

#             if product.stock < item.quantity:
#                 return Response(
#                     {
#                         "error": (
#                             f"Only {product.stock} item(s) available "
#                             f"for {item.product.name}"
#                         )
#                     },
#                     status=400
#                 )

#             stock_updates.append((product, item.quantity))
#     # ----------------------------------
#     # 6. GUEST CHECKOUT
#     # ----------------------------------

#     guest_id = None

#     if not request.user.is_authenticated:

#         guest_id = request.headers.get(
#             "X-Guest-Id"
#         )

#         if not guest_id:

#             return Response(
#                 {"error": "guest_id required"},
#                 status=400
#             )

#     # ----------------------------------
#     # 7. SHIPPING ADDRESS
#     # ----------------------------------

#     address_id = request.data.get(
#         "address_id"
#     )

#     # Logged-in user using saved address

#     if request.user.is_authenticated and address_id:

#         address = Address.objects.filter(
#             id=address_id,
#             user=request.user
#         ).first()

#         if not address:

#             return Response(
#                 {"error": "Address not found"},
#                 status=404
#             )

#         receiver_name = address.full_name

#         address_line_1 = address.address_line_1
#         address_line_2 = address.address_line_2

#         city = address.city
#         state = address.state
#         country = address.country
#         postal_code = address.postal_code

#         phone = address.phone

#     # Guest checkout OR manual address

#     else:

#         receiver_name = (
#             f"{request.data.get('first_name', '')} "
#             f"{request.data.get('last_name', '')}"
#         ).strip()

#         phone = request.data.get(
#             "phone",
#             ""
#         )

#         address_line_1 = request.data.get(
#             "address_line_1",
#             ""
#         )

#         address_line_2 = request.data.get(
#             "address_line_2",
#             ""
#         )

#         city = request.data.get(
#             "city",
#             ""
#         )

#         state = request.data.get(
#             "state",
#             ""
#         )

#         country = request.data.get(
#             "country",
#             ""
#         )

#         postal_code = request.data.get(
#             "postal_code",
#             ""
#         )

#     # ----------------------------------
#     # 8. VALIDATE ADDRESS
#     # ----------------------------------

#     if not address_line_1 or not city or not country:

#         return Response(
#             {
#                 "error": "Shipping address required"
#             },
#             status=400
#         )

#     # ----------------------------------
#     # 9. CREATE SHIPPING ADDRESS STRING
#     # ----------------------------------

#     shipping_address = (
#         f"{receiver_name}, "
#         f"{address_line_1}, "
#         f"{address_line_2}, "
#         f"{city}, "
#         f"{state}, "
#         f"{country}, "
#         f"{postal_code}"
#     )

#     # ----------------------------------
#     # 10. CREATE ORDER
#     # ----------------------------------

#     order = Order.objects.create(

#         user=(
#             request.user
#             if request.user.is_authenticated
#             else None
#         ),

#         guest_id=guest_id,

#         email=request.data.get(
#             "email"
#         ),

#         phone=phone,

#         receiver_name=receiver_name,

#         address_line_1=address_line_1,
#         address_line_2=address_line_2,

#         city=city,
#         state=state,
#         country=country,
#         postal_code=postal_code,

#         shipping_address=shipping_address,

#         shipping_partner=shipping_partner,

#         shipping_charge=shipping_charge,

#         total_amount=total,

#         currency=currency

#     )

#     # ----------------------------------
#     # 11. CREATE NOTIFICATION
#     # ----------------------------------

#     Notification.objects.create(

#         title="New Order Received",

#         message=(
#             f"Order #{order.id} "
#             f"has been placed for "
#             f"{order.total_amount}"
#         )

#     )

#     # ----------------------------------
#     # 12. CREATE ORDER ITEMS
#     # ----------------------------------

#     order_items = []

#     for item in items:

#         order_items.append(

#             OrderItem(

#                 order=order,

#                 product=item.product,

#                 variant=item.variant,

#                 size=item.size,

#                 frame=item.frame,

#                 material=item.material,

#                 quantity=item.quantity,

#                 price=item.price

#             )

#         )

#     OrderItem.objects.bulk_create(
#         order_items
#     )

#     # # ----------------------------------
#     # # 13. DEDUCT STOCK
#     # # ----------------------------------

#     # for item in items:

#     #     # VARIANT PRODUCTS

#     #     if item.product.product_type == "variant":

#     #         item.variant.stock -= item.quantity

#     #         item.variant.save(
#     #             update_fields=["stock"]
#     #         )

#     #     # FINE ART PRODUCTS

#     #     else:

#     #         item.product.stock -= item.quantity

#     #         item.product.save(
#     #             update_fields=["stock"]
#     #         )


#     # ----------------------------------
#     # 13. DEDUCT STOCK
#     # ----------------------------------

#     for stock_object, quantity in stock_updates:

#         stock_object.stock -= quantity

#         stock_object.save(
#             update_fields=["stock"]
#         )
#     # ----------------------------------
#     # 14. CURRENCY CONVERSION
#     # ----------------------------------

#     converted_subtotal = convert_price(
#         subtotal,
#         currency
#     )

#     converted_shipping = convert_price(
#         shipping_charge,
#         currency
#     )

#     converted_total = convert_price(
#         total,
#         currency
#     )

#     # ----------------------------------
#     # 15. RESPONSE
#     # ----------------------------------

#     return Response(

#         {

#             "order_id": order.id,

#             "subtotal": converted_subtotal,

#             "shipping_partner": {

#                 "id": shipping_partner.id,

#                 "name": shipping_partner.name

#             },

#             "shipping_charge": converted_shipping,

#             "amount": converted_total,

#             "currency": currency,

#             "display_amount": converted_total

#         },

#         status=201

#     )


# ===============================
# USER ORDERS (AUTH)
# ===============================

@api_view(["GET"])
@permission_classes([IsAuthenticated])
def my_orders(request):

    orders = (
        Order.objects
        .prefetch_related(
            "items__product",
            "items__product_size",
            "items__product_size__color",
        )
        .filter(user=request.user)
    )

    data = []

    for order in orders:

        items = []

        for item in order.items.all():

            product_size = getattr(item, "product_size", None)

            color = (
                product_size.color
                if product_size and product_size.color_id
                else None
            )

            # Prefer the selected colour's image.
            product_image = None

            if color and color.image:
                product_image = color.image.url

            elif item.product.image:
                product_image = item.product.image.url

            item_data = {
                "product_name": item.product.name,
                "quantity": item.quantity,
                "product_image": product_image,

                "price": convert_price(
                    item.price,
                    order.currency
                ),

                "currency": order.currency,

                # New size-pricing details
                "product_size": None,
                "size": None,
                "color_id": None,
                "color_name": None,
            }

            if product_size:
                item_data.update({
                    "product_size": product_size.id,
                    "size": product_size.size,
                    "color_id": color.id if color else None,
                    "color_name": color.color_name if color else None,
                })

            items.append(item_data)

        data.append({
            "id": order.id,
            "status": order.status,

            "total_amount": convert_price(
                order.total_amount,
                order.currency
            ),

            "currency": order.currency,
            "created_at": order.created_at,

            "tracking_link": order.tracking_link,
            "tracking_number": order.tracking_number,
            "carrier": order.carrier,
            "shipment_id": order.shipment_id,
            "shipped_at": order.shipped_at,

            "items": items,

            # Shipping Details
            "receiver_name": order.receiver_name,
            "phone": order.phone,
            "address_line_1": order.address_line_1,
            "address_line_2": order.address_line_2,
            "city": order.city,
            "state": order.state,
            "country": order.country,
            "postal_code": order.postal_code,
            "shipping_address": order.shipping_address
        })

    return Response({"orders": data})


# @api_view(["GET"])
# @permission_classes([IsAuthenticated])
# def my_orders(request):

#     orders = Order.objects.prefetch_related("items__product").filter(user=request.user)

#     data = []

#     for order in orders:

#         items = []
#         for item in order.items.all():
#             items.append({
#                 "product_name": item.product.name,
#                 "quantity": item.quantity,
#                 "product_image": (
#                     item.product.image.url
#                     if item.product.image else None
#                 ),
#                 "price": convert_price(
#                     item.price,
#                     order.currency
#                 ),
#                 "currency": order.currency
#             })

#         data.append({
#             "id": order.id,
#             "status": order.status,
           
#             "total_amount": convert_price(
#                 order.total_amount,
#                 order.currency
#                 ),
#             "currency": order.currency,
#             "created_at": order.created_at,

#             "tracking_link": order.tracking_link,
#             "tracking_number": order.tracking_number,
#             "carrier": order.carrier,
#             "shipment_id": order.shipment_id,
#             "shipped_at": order.shipped_at,

#             "items": items,

#             # Shipping Details
#             "receiver_name": order.receiver_name,
#             "phone": order.phone,
#             "address_line_1": order.address_line_1,
#             "address_line_2": order.address_line_2,
#             "city": order.city,
#             "state": order.state,
#             "country": order.country,
#             "postal_code": order.postal_code,
#             "shipping_address": order.shipping_address
#         })

#     return Response({"orders": data})




from .currency import convert_amount, convert_to_aed
class CreatePaymentIntentView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        try:
            # order_id = request.data.get(id=order_id)
            order_id = request.data.get("order_id")
            if not order_id:
                return Response(
                    {"error":"order_id required"},
                    status=400
                )
            order = Order.objects.get(id=order_id)
        
            
            # currency = request.data.get("currency", "usd").lower()
            currency = order.currency.lower()
        

            # ✅ SECURITY CHECK

            if request.user.is_authenticated:
                if order.user != request.user:
                    return Response({"error": "Unauthorized order access"}, status=403)

            else:
                guest_id = request.headers.get("X-Guest-Id")

                if not guest_id or order.guest_id != guest_id:
                    return Response({"error": "Unauthorized guest order"}, status=403)

            # Convert order amount based on selected currency
            amount_in_cents = convert_amount(order.total_amount, currency)

            intent = stripe.PaymentIntent.create(
                amount=amount_in_cents,
                currency=currency,
                automatic_payment_methods={"enabled": True},
                
                metadata={
                    # "order_id": order.id,
                    "order_id": str(order.id),
                    "currency": currency,
                    "user_id": request.user.id if request.user.is_authenticated else "",
                    "guest_id": order.guest_id or "",
                }
            )

            # return Response({
            #     "client_secret": intent.client_secret,
            #     "payment_intent_id": intent.id,
            #     "currency": currency
            # })
            return Response({
                "client_secret": intent.client_secret,
                "payment_intent_id": intent.id,

                "order_id": order.id,

                "subtotal": convert_amount(
                    order.subtotal,
                    currency
                ),

                "shipping_charge": convert_amount(
                    order.shipping_charge,
                    currency
                ),

                "amount": amount_in_cents,

                "currency": currency
            })
        except Order.DoesNotExist:
            return Response({"error": "Invalid order"}, status=404)
        except Exception as e:
            return Response({"error": str(e)}, status=500)
# ===============================
# AUTH (JWT)
# ===============================
from django.contrib.auth.models import User
from django.contrib.auth import authenticate
from rest_framework_simplejwt.tokens import RefreshToken


def get_tokens_for_user(user):
    refresh = RefreshToken.for_user(user)
    return {
        "refresh": str(refresh),
        "access": str(refresh.access_token),
    }


@api_view(["POST"])
@permission_classes([AllowAny])
def signup(request):
    full_name = request.data.get("full_name")
    email = request.data.get("email")
    password = request.data.get("password")

    if not full_name or not email or not password:
        return Response({"error": "full_name, email, password required"}, status=400)

    if User.objects.filter(username=email).exists():
        return Response({"error": "Email already registered"}, status=400)

    parts = full_name.strip().split(" ")
    first_name = parts[0]
    last_name = " ".join(parts[1:]) if len(parts) > 1 else ""

    user = User.objects.create_user(
        username=email,
        email=email,
        password=password,
        first_name=first_name,
        last_name=last_name
    )

    tokens = get_tokens_for_user(user)

    return Response({
        "message": "User created",
        "user_id": user.id,
        "email": user.email,
        "full_name": full_name,
        "tokens": tokens
    }, status=201)


@api_view(["POST"])
@permission_classes([AllowAny])
def login(request):
    email = request.data.get("email")
    password = request.data.get("password")

    user = authenticate(username=email, password=password)

    if user is None:
        return Response({"error": "Invalid credentials"}, status=401)

    tokens = get_tokens_for_user(user)
    full_name = f"{user.first_name} {user.last_name}".strip()

    return Response({
        "message": "Login successful",
        "user_id": user.id,
        "email": user.email,
        "full_name": full_name,
        "tokens": tokens
    })



@csrf_exempt
@require_http_methods(["GET"])
def view_products(request):
    category = request.GET.get("category")
    subcategory = request.GET.get("subcategory")
    search = request.GET.get("search")
    min_price = request.GET.get("min_price")
    max_price = request.GET.get("max_price")
    currency = request.GET.get("currency", "AED").upper()

    try:
        page = int(request.GET.get("page", 1))
        limit = int(request.GET.get("limit", 12))
    except ValueError:
        return JsonResponse({"error": "Invalid pagination values"}, status=400)

    if page < 1 or limit < 1:
        return JsonResponse(
            {"error": "Page and limit must be greater than 0"},
            status=400
        )

    offset = (page - 1) * limit

    products = Product.objects.filter(is_published=True).select_related(
        "category", "subcategory", "brand"
    ).prefetch_related(
        "sizes",                 # FineArtSize; preserve existing Fine Art data
        "colors__gallery",       # ProductColorImage gallery
        "colors__sizes",         # ProductSize rows linked to each colour
        "product_sizes__color",  # All ProductSize rows for size-pricing products
        "gallery",
        "frames",
        "materials",
        "variants__options",
        "variants__images"
    )

    if category:
        if category.isdigit():
            products = products.filter(category__id=category)
        else:
            products = products.filter(category__name__icontains=category)

    if subcategory:
        if subcategory.isdigit():
            products = products.filter(subcategory__id=subcategory)
        else:
            products = products.filter(subcategory__name__icontains=subcategory)

    if search:
        products = products.filter(
            Q(name__icontains=search) |
            Q(brand__name__icontains=search) |
            Q(category__name__icontains=search) |
            Q(subcategory__name__icontains=search)
        )

    try:
        if min_price:
            min_price_aed = convert_to_aed(float(min_price), currency)
            products = products.filter(price__gte=min_price_aed)
        if max_price:
            max_price_aed = convert_to_aed(float(max_price), currency)
            products = products.filter(price__lte=max_price_aed)
    except (ValueError, TypeError):
        return JsonResponse(
            {"error": "Invalid price or currency"},
            status=400
        )

    total_products = products.count()
    total_pages = (total_products + limit - 1) // limit
    products = products[offset:offset + limit]

    data = []

    for product in products:
        is_size_pricing = bool(product.has_size_pricing)
        is_generic_variant = (
            product.product_type == "variant" and not is_size_pricing
        )

        # Existing Fine Art sizes. Do not mix these with ProductSize rows.
        fine_art_sizes = [
            {
                "size": s.size,
                "price": convert_price(s.price, currency)
            }
            for s in product.sizes.all()
        ]

        # New size-pricing rows (size-only or colour + size).
        product_sizes = []
        if is_size_pricing:
            product_sizes = [
                {
                    "id": size.id,
                    "color_id": size.color_id,
                    "color_name": (
                        size.color.color_name
                        if size.color else None
                    ),
                    "size": size.size,
                    "price": convert_price(size.price, currency),
                    "stock": size.stock,
                }
                for size in product.product_sizes.all()
            ]

        colors = []
        for color in product.colors.all():
            color_sizes = []
            if is_size_pricing:
                color_sizes = [
                    {
                        "id": size.id,
                        "size": size.size,
                        "price": convert_price(size.price, currency),
                        "stock": size.stock,
                    }
                    for size in color.sizes.all()
                ]

            colors.append({
                "id": color.id,
                "color_name": color.color_name,
                "image": color.image.url if color.image else None,
                "gallery": [
                    {
                        "id": image.id,
                        "image": image.image.url if image.image else None,
                        "order": image.order,
                    }
                    for image in color.gallery.all()
                    if image.image
                ],
                "sizes": color_sizes,
            })

        variants = []
        if is_generic_variant:
            variants = [
                {
                    "id": variant.id,
                    "sku": variant.sku,
                    "stock": variant.stock,
                    "is_active": variant.is_active,
                    "options": [
                        {
                            "option_name": option.option_name,
                            "option_value": option.option_value,
                        }
                        for option in variant.options.all()
                    ],
                    "images": [
                        image.image.url
                        for image in variant.images.all()
                        if image.image
                    ],
                }
                for variant in product.variants.filter(is_active=True)
            ]

        data.append({
            "id": product.id,
            "name": product.name,
            "product_type": product.product_type,
            "has_size_pricing": is_size_pricing,

            "category": {
                "id": product.category.id,
                "name": product.category.name
            } if product.category else None,

            "subcategory": {
                "id": product.subcategory.id,
                "name": product.subcategory.name
            } if product.subcategory else None,

            "brand": {
                "id": product.brand.id,
                "name": product.brand.name
            } if product.brand else None,

            "price": convert_price(product.price, currency),
            "currency": currency,
            "description": product.description,
            "stock": product.stock,
            "image": product.image.url if product.image else None,
            "created_at": product.created_at,
            "is_featured": product.is_featured,
            "is_best_seller": product.is_best_seller,
            "specification": product.specification,

            "sizes": fine_art_sizes,
            "product_sizes": product_sizes,
            "colors": colors,

            "gallery": [
                img.image.url
                for img in product.gallery.all()
                if img.image
            ],

            "frames": [
                {
                    "id": frame.id,
                    "name": frame.name,
                    "extra_price": (
                        convert_price(frame.extra_price, currency)
                        if frame.extra_price is not None else None
                    ),
                    "image": (
                        frame.image.url
                        if getattr(frame, "image", None) else None
                    ),
                }
                for frame in product.frames.all()
            ],

            "materials": [
                {
                    "id": material.id,
                    "name": material.name,
                    "description": material.description,
                    "extra_price": (
                        convert_price(material.extra_price, currency)
                        if material.extra_price is not None else None
                    ),
                }
                for material in product.materials.all()
            ],

            "variants": variants,
        })

    return JsonResponse({
        "page": page,
        "limit": limit,
        "total_products": total_products,
        "total_pages": total_pages,
        "products": data
    }, status=200)


@csrf_exempt
@require_http_methods(["GET"])
def view_single_product(request, product_id):
    try:
        currency = request.GET.get("currency", "AED").upper()

        product = Product.objects.select_related(
            "category", "subcategory", "brand"
        ).prefetch_related(
            "gallery",
            "sizes",
            "colors__gallery",
            "colors__sizes",
            "product_sizes__color",
            "frames",
            "materials",
            "variants__options",
            "variants__images"
        ).get(
            id=product_id,
            is_published=True
        )

        reviews_qs = Review.objects.filter(
            product=product
        ).order_by("-created_at")

        rating_summary = reviews_qs.aggregate(
            avg_rating=Avg("rating"),
            total_reviews=Count("id")
        )

        is_size_pricing = bool(product.has_size_pricing)
        is_generic_variant = (
            product.product_type == "variant" and not is_size_pricing
        )

        fine_art_sizes = [
            {
                "id": size.id,
                "size": size.size,
                "price": convert_price(size.price, currency),
            }
            for size in product.sizes.all()
        ]

        product_sizes = []
        if is_size_pricing:
            product_sizes = [
                {
                    "id": size.id,
                    "color_id": size.color_id,
                    "color_name": (
                        size.color.color_name
                        if size.color else None
                    ),
                    "size": size.size,
                    "price": convert_price(size.price, currency),
                    "stock": size.stock,
                }
                for size in product.product_sizes.all()
            ]

        colors = []
        for color in product.colors.all():
            color_sizes = []
            if is_size_pricing:
                color_sizes = [
                    {
                        "id": size.id,
                        "size": size.size,
                        "price": convert_price(size.price, currency),
                        "stock": size.stock,
                    }
                    for size in color.sizes.all()
                ]

            colors.append({
                "id": color.id,
                "color_name": color.color_name,
                "image": color.image.url if color.image else None,
                "gallery": [
                    {
                        "id": image.id,
                        "image": image.image.url if image.image else None,
                        "order": image.order,
                    }
                    for image in color.gallery.all()
                    if image.image
                ],
                "sizes": color_sizes,
            })

        variants = []
        if is_generic_variant:
            variants = [
                {
                    "id": variant.id,
                    "sku": variant.sku,
                    "stock": variant.stock,
                    "is_active": variant.is_active,
                    "options": [
                        {
                            "option_name": option.option_name,
                            "option_value": option.option_value,
                        }
                        for option in variant.options.all()
                    ],
                    "images": [
                        image.image.url
                        for image in variant.images.all()
                        if image.image
                    ],
                }
                for variant in product.variants.filter(is_active=True)
            ]

        data = {
            "id": product.id,
            "name": product.name,
            "product_type": product.product_type,
            "has_size_pricing": is_size_pricing,

            "category": {
                "id": product.category.id,
                "name": product.category.name
            } if product.category else None,

            "subcategory": {
                "id": product.subcategory.id,
                "name": product.subcategory.name
            } if product.subcategory else None,

            "brand": {
                "id": product.brand.id,
                "name": product.brand.name
            } if product.brand else None,

            "price": convert_price(product.price, currency),
            "currency": currency,
            "description": product.description,
            "stock": product.stock,
            "image": product.image.url if product.image else None,

            "gallery": [
                image.image.url
                for image in product.gallery.all()
                if image.image
            ],

            "is_featured": product.is_featured,
            "is_best_seller": product.is_best_seller,
            "created_at": product.created_at,
            "specification": product.specification,

            "sizes": fine_art_sizes,
            "product_sizes": product_sizes,
            "colors": colors,

            "frames": [
                {
                    "id": frame.id,
                    "name": frame.name,
                    "extra_price": (
                        convert_price(frame.extra_price, currency)
                        if frame.extra_price is not None else None
                    ),
                    "image": (
                        frame.image.url
                        if getattr(frame, "image", None) else None
                    ),
                }
                for frame in product.frames.all()
            ],

            "materials": [
                {
                    "id": material.id,
                    "name": material.name,
                    "description": material.description,
                    "extra_price": (
                        convert_price(material.extra_price, currency)
                        if material.extra_price is not None else None
                    ),
                }
                for material in product.materials.all()
            ],

            "variants": variants,

            "average_rating": round(rating_summary["avg_rating"] or 0, 1),
            "review_count": rating_summary["total_reviews"],
            "reviews": [
                {
                    "id": review.id,
                    "name": review.name,
                    "rating": review.rating,
                    "comment": review.comment,
                    "created_at": review.created_at,
                }
                for review in reviews_qs
            ],
        }

        return JsonResponse(data, status=200)

    except Product.DoesNotExist:
        return JsonResponse({"error": "Product not found"}, status=404)



# from django.db.models import Q, Avg, Count
# from django.http import JsonResponse
# from django.views.decorators.csrf import csrf_exempt
# from django.views.decorators.http import require_http_methods
# from ChronusUser.currency import convert_price, convert_to_aed
# @csrf_exempt
# @require_http_methods(["GET"])
# def view_products(request):
#     category = request.GET.get("category")
#     subcategory = request.GET.get("subcategory")
#     search = request.GET.get("search")
#     min_price = request.GET.get("min_price")
#     max_price = request.GET.get("max_price")

#     currency = request.GET.get("currency", "AED").upper()   #newwww

#     try:
#         page = int(request.GET.get("page", 1))
#         limit = int(request.GET.get("limit", 12))
#     except ValueError:
#         return JsonResponse({"error": "Invalid pagination values"}, status=400)

#     if page < 1 or limit < 1:
#         return JsonResponse({"error": "Page and limit must be greater than 0"}, status=400)

#     offset = (page - 1) * limit

#     products = Product.objects.filter(is_published=True).select_related(
#         "category", "subcategory", "brand"
#     ).prefetch_related(
#         "sizes",
#         "colors",
#         "gallery",
#         "frames",
#         "materials"
#     )

#     # CATEGORY FILTER
#     if category:
#         if category.isdigit():
#             products = products.filter(category__id=category)
#         else:
#             products = products.filter(category__name__icontains=category)

#     # SUBCATEGORY FILTER
#     if subcategory:
#         if subcategory.isdigit():
#             products = products.filter(subcategory__id=subcategory)
#         else:
#             products = products.filter(subcategory__name__icontains=subcategory)

#     # SEARCH
#     if search:
#         products = products.filter(
#             Q(name__icontains=search) |
#             Q(brand__name__icontains=search) |
#             Q(category__name__icontains=search) |
#             Q(subcategory__name__icontains=search)
#         )

#     # PRICE FILTER
#     # if min_price:
#     #     products = products.filter(price__gte=min_price)

#     # if max_price:
#     #     products = products.filter(price__lte=max_price)


#     # UPDATED PRICE FILTER BASED ON CURRENCY
#     try:
#         if min_price:
#             min_price_aed =convert_to_aed(float(min_price),currency)
#             products = products.filter(price__gte=min_price_aed)
#         if max_price:
#             max_price_aed = convert_to_aed(float(max_price),currency)
#             products = products.filter(price__lte=max_price_aed)
#     except ValueError:
#         return JsonResponse(
#             {"error": "Invalid price or currency"},
#             status=400
#         )



#     total_products = products.count()
#     total_pages = (total_products + limit - 1) // limit

#     products = products[offset:offset + limit]

#     data = []

#     for product in products:
#         data.append({
#             "id": product.id,
#             "name": product.name,

#             "category": {
#                 "id": product.category.id,
#                 "name": product.category.name
#             } if product.category else None,

#             "subcategory": {
#                 "id": product.subcategory.id,
#                 "name": product.subcategory.name
#             } if product.subcategory else None,

#             "brand": {
#                 "id": product.brand.id,
#                 "name": product.brand.name
#             } if product.brand else None,

#             # "price": str(product.price),
#             "price": convert_price(
#                 product.price,
#                 currency
#             ),
#             "currency": currency,
#             "description": product.description,
#             "stock": product.stock,
#             "image": product.image.url if product.image else None,
#             "created_at": product.created_at,
#             "is_featured": product.is_featured,
#             "is_best_seller": product.is_best_seller,
#             "specification": product.specification,

#             "sizes": [
#                 {
#                     "size": s.size,
#                     # "price": str(s.price)
#                     "price": convert_price(
#                         s.price,
#                         currency
#                     )
#                 }
#                 for s in product.sizes.all()
#             ],

#             "colors": [
#                 {
#                     "id": c.id,
#                     "color_name": c.color_name,
#                     "image": c.image.url if c.image else None
#                 }
#                 for c in product.colors.all()
#             ],

#             "gallery": [
#                 img.image.url
#                 for img in product.gallery.all()
#                 if img.image
#             ],

#             "frames": [
#                 {
#                     "id": f.id,
#                     "name": f.name,
#                     "extra_price": convert_price(
#                     f.extra_price,
#                     currency
#                 ) if f.extra_price is not None else None,
#                     "image": f.image.url if getattr(f, "image", None) else None
#                 }
#                 for f in product.frames.all()
#             ],

#             "materials": [
#                 {
#                     "id": m.id,
#                     "name": m.name,
#                     "description": m.description,
#                     "extra_price": convert_price(
#                         m.extra_price,
#                         currency
#                     ) if m.extra_price is not None else None
#                 }
#                 for m in product.materials.all()
#             ]
#         })

#     return JsonResponse({
#         "page": page,
#         "limit": limit,
#         "total_products": total_products,
#         "total_pages": total_pages,
#         "products": data
#     }, status=200)

# from django.db.models import Q, Avg, Count
# from django.http import JsonResponse
# from django.views.decorators.csrf import csrf_exempt
# from django.views.decorators.http import require_http_methods

# from ChronusUser.currency import convert_price
# @csrf_exempt
# @require_http_methods(["GET"])
# def view_single_product(request, product_id):
#     try:
#         currency = request.GET.get(
#             "currency",
#             "AED"
#         ).upper()
#         product = Product.objects.select_related(
#             "category", "subcategory", "brand"
#         ).prefetch_related(
#             "gallery",
#             "sizes",
#             "colors",
#             "frames",
#             "materials",
#             "variants__options",
#             "variants__images"
#         ).get(id=product_id,
#               is_published=True)

#         reviews_qs = Review.objects.filter(product=product).order_by("-created_at")

#         rating_summary = reviews_qs.aggregate(
#             avg_rating=Avg("rating"),
#             total_reviews=Count("id")
#         )

#         data = {
#             "id": product.id,
#             "name": product.name,
#             "product_type": product.product_type,

#             "category": {
#                 "id": product.category.id,
#                 "name": product.category.name
#             } if product.category else None,

#             "subcategory": {
#                 "id": product.subcategory.id,
#                 "name": product.subcategory.name
#             } if product.subcategory else None,

#             "brand": {
#                 "id": product.brand.id,
#                 "name": product.brand.name
#             } if product.brand else None,

#             # "price": str(product.price),
#             "price": convert_price(
#                 product.price,
#                 currency
#             ),
#             "currency": currency,
#             "description": product.description,
#             "stock": product.stock,
#             "image": product.image.url if product.image else None,

#             "gallery": [
#                 img.image.url
#                 for img in product.gallery.all()
#                 if img.image
#             ],

#             "is_featured": product.is_featured,
#             "is_best_seller": product.is_best_seller,
#             "created_at": product.created_at,
#             "specification": product.specification,

#             "sizes": [
#                 {
#                     "id": s.id,
#                     "size": s.size,
#                     "price": convert_price(
#                     s.price,
#                     currency
#                 )
#                 }
#                 for s in product.sizes.all()
#             ],

#             "colors": [
#                 {
#                     "id": c.id,
#                     "color_name": c.color_name,
#                     "image": c.image.url if c.image else None
#                 }
#                 for c in product.colors.all()
#             ],

#             "frames": [
#                 {
#                     "id": f.id,
#                     "name": f.name,
#                     # "extra_price": str(f.extra_price) if f.extra_price is not None else None,
#                     "extra_price": (
#                     convert_price(
#                         f.extra_price,
#                         currency
#                     )
#                     if f.extra_price is not None
#                     else None
#                 ),
#                     "image": f.image.url if getattr(f, "image", None) else None
#                 }
#                 for f in product.frames.all()
#             ],

#             "materials": [
#                 {
#                     "id": m.id,
#                     "name": m.name,
#                     "description": m.description,
#                     # "extra_price": str(m.extra_price) if m.extra_price is not None else None
#                     "extra_price": (
#                         convert_price(
#                             m.extra_price,
#                             currency
#                         )
#                         if m.extra_price is not None
#                         else None
#                     )
                    
#                 }
#                 for m in product.materials.all()
#             ],

#             "variants": [
#                 {
#                     "id": variant.id,
#                     "sku": variant.sku,
#                     "stock": variant.stock,
#                     "is_active": variant.is_active,

#                     "options": [
#                         {
#                             "option_name": option.option_name,
#                             "option_value": option.option_value,
#                         }
#                         for option in variant.options.all()
#                     ],

#                     "images": [
#                         image.image.url
#                         for image in variant.images.all()
#                         if image.image
#                     ]
#                 }
#                 for variant in product.variants.filter(is_active=True)
#             ],

#             "average_rating": round(rating_summary["avg_rating"] or 0, 1),
#             "review_count": rating_summary["total_reviews"],

#             "reviews": [
#                 {
#                     "id": r.id,
#                     "name": r.name,
#                     "rating": r.rating,
#                     "comment": r.comment,
#                     "created_at": r.created_at,
#                 }
#                 for r in reviews_qs
#             ]
#         }

#         return JsonResponse(data, status=200)

#     except Product.DoesNotExist:
#         return JsonResponse({"error": "Product not found"}, status=404)


from django.views.decorators.http import require_http_methods

@csrf_exempt
@require_http_methods(["GET"])
def view_coupons(request):
    coupons = Coupon.objects.all()

    data = [
        {
            "id": coupon.id,
            "code": coupon.code,
            "discount": coupon.discount,
            "expiration_date": coupon.expiration_date,
            "created_at": coupon.created_at,
        }
        for coupon in coupons
    ]

    return JsonResponse({"coupons": data}, status=200)


def list_subcategories(request):
    if request.method != "GET":
        return JsonResponse({"error": "GET required"}, status=405)

    subs = SubCategory.objects.all().order_by("name")

    data = [
        {"id": s.id, "name": s.name}
        for s in subs
    ]

    return JsonResponse(data, safe=False)


@require_http_methods(["GET"])
def view_brands(request):
    search = request.GET.get("search", "")

    brands = Brand.objects.filter(
        Q(name__icontains=search)
    ).order_by("-id")

    data = [
        {
            "id": brand.id,
            "name": brand.name,
            "created_at": brand.created_at
        }
        for brand in brands
    ]

    return JsonResponse({"brands": data}, status=200)


@require_http_methods(["GET"])
def view_categories(request):
    search = request.GET.get("search", "")

    categories = Category.objects.filter(
        Q(name__icontains=search)
    ).order_by("priority")

    data = [
        {
            "id": category.id,
            "name": category.name,
            "description":category.description,
            "image": category.image.url if category.image else None,
            "created_at": category.created_at,
            "priority":category.priority,
            "subdescription": category.subdescription
        }
        for category in categories
    ]

    return JsonResponse({"categories": data}, status=200)

@api_view(["POST"])
@permission_classes([AllowAny])
def apply_coupon(request):
    order_id = request.data.get("order_id")
    code = request.data.get("coupon_code")

    if not order_id or not code:
        return Response({"error": "order_id and coupon_code required"}, status=400)

    try:
        order = Order.objects.get(id=order_id)
    except Order.DoesNotExist:
        return Response({"error": "Order not found"}, status=404)

    ok, msg = apply_coupon_to_order(order, code)

    if not ok:
        return Response({"error": msg}, status=400)

    return Response({
        "message": msg,
        "new_total": order.total_amount,
        "discount": order.discount_amount
    })


import requests
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import AllowAny
from django.conf import settings
from ChronasAdmin.models import Order
from .currency import convert_amount
import requests

from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import AllowAny

from django.conf import settings

from ChronasAdmin.models import Order
from .currency import convert_amount


import requests
import traceback

from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import AllowAny

from django.conf import settings

from ChronasAdmin.models import Order
from .currency import convert_amount
import requests
import traceback

from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import AllowAny

from django.conf import settings

from ChronasAdmin.models import Order
from .currency import convert_amount


class CreateZiinaPayment(APIView):

    permission_classes = [AllowAny]


    def post(self, request):

        try:

            print(
                "========== ZIINA START ==========",
                flush=True
            )


            print(
                "REQUEST DATA:",
                request.data,
                flush=True
            )


            order_id = request.data.get(
                "order_id"
            )


            if not order_id:

                return Response(
                    {
                        "error": "order_id required"
                    },
                    status=400
                )


            # GET ORDER

            order = Order.objects.get(
                id=order_id
            )


            print(
                "ORDER FOUND:",
                order.id,
                flush=True
            )


            print(
                "ORDER CURRENCY:",
                order.currency,
                flush=True
            )


            print(
                "ORDER TOTAL:",
                order.total_amount,
                flush=True
            )


            # SECURITY CHECK

            if request.user.is_authenticated:


                if order.user != request.user:

                    return Response(
                        {
                            "error": "Unauthorized order access"
                        },
                        status=403
                    )


            else:


                guest_id = request.headers.get(
                    "X-Guest-Id"
                )


                print(
                    "HEADER GUEST:",
                    guest_id,
                    flush=True
                )


                print(
                    "ORDER GUEST:",
                    order.guest_id,
                    flush=True
                )


                if not guest_id or order.guest_id != guest_id:

                    return Response(
                        {
                            "error": "Unauthorized guest order"
                        },
                        status=403
                    )
                
                # CHECK ORDER PAYMENT STATUS

            if order.payment_status != "pending" or order.stock_restored:
                return Response(
                    {
                        "error": "This order is no longer available for payment. Please create a new order."
                    },
                    status=400
                    )


            currency = order.currency.upper()


            # ZIINA SUPPORTED CURRENCIES

            supported_currencies = [
                "AED",
                "BHD",
                "EUR",
                "GBP",
                "INR",
                "KWD",
                "OMR",
                "QAR",
                "SAR",
                "USD"
            ]


            if currency not in supported_currencies:


                return Response(
                    {
                        "error": "Currency not supported by Ziina",
                        "currency": currency
                    },
                    status=400
                )


            url = "https://api-v2.ziina.com/api/payment_intent"


            headers = {

                "Authorization": f"Bearer {settings.ZIINA_API_KEY}",

                "Content-Type": "application/json"

            }


            payload = {


                "amount": convert_amount(
                    order.total_amount,
                    currency
                ),


                "currency_code": currency,


                "message": f"Order {order.id}",
                "test": True,
                # CHANGED: where Ziina sends the customer after the payment
                # "success_url": (
                #     f"https://chronosgallery.com/payment-success"
                #     f"?gateway=ziina&order_id={order.id}"
                # ),

                # "cancel_url": (
                #     f"https://chronosgallery.com/payment-cancel"
                #     f"?gateway=ziina&order_id={order.id}"
                # ),

                # "failure_url": (
                #     f"https://chronosgallery.com/payment-failure"
                #     f"?gateway=ziina&order_id={order.id}"
                # ),

                "metadata": {

                    "order_id": str(order.id)

                }

            }


            print(
                "ZIINA PAYLOAD:",
                payload,
                flush=True
            )


            response = requests.post(
                url,
                json=payload,
                headers=headers,
                timeout=30
            )


            print(
                "ZIINA STATUS:",
                response.status_code,
                flush=True
            )


            print(
                "ZIINA RESPONSE:",
                response.text,
                flush=True
            )


            # data = response.json()
            try:
                data = response.json()
            except ValueError:
                return Response(
                    {"error": "Invalid response received from Ziina"},
                    status=502
                )

            if response.status_code not in [200, 201]:

                return Response(
                    {
                        "error": data
                    },
                    status=response.status_code
                )

            payment_id = data.get("id")
            if not payment_id:

                return Response(
                    {
                        "error": "Ziina did not return a payment ID."
                    },
                    status=500
                )
                
            print("ZIINA PAYMENT ID:", payment_id, flush=True)
            
            
            # order.payment_id = payment_id
            # order.save(update_fields=["payment_id"])

            PaymentAttempt.objects.create(
                order=order,
                gateway="ziina",
                payment_id=payment_id,
                status="pending"
            )


            return Response(
                {
                    "payment_url": data.get(
                        "redirect_url"
                    ),
                    "payment_id": payment_id
                }
            )


        except Order.DoesNotExist:


            return Response(
                {
                    "error": "Invalid order"
                },
                status=404
            )


        except Exception as e:


            print(
                "=========== ZIINA ERROR ===========",
                flush=True
            )


            print(
                str(e),
                flush=True
            )


            traceback.print_exc()


            print(
                "===================================",
                flush=True
            )


            return Response(
                {
                    "error": str(e)
                },
                status=500
            )


import hashlib


import hmac
import logging

from django.conf import settings
from rest_framework.views import APIView
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from ChronasAdmin.models import Notification
from .models import Order
import hashlib
import hmac
from django.db import transaction
from django.conf import settings
from rest_framework.views import APIView
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from ChronusUser.models import Order
from ChronasAdmin.models import Notification, PaymentAttempt
import json
import hashlib
import hmac



from ChronasAdmin.models import Notification

class ZiinaWebhook(APIView):

    permission_classes = [AllowAny]
    authentication_classes = []

    def verify_signature(self, raw_body, signature):

        if not signature:
            print("Ziina signature missing", flush=True)
            return False

        if not settings.ZIINA_WEBHOOK_SECRET:
            print("Ziina webhook secret is not configured", flush=True)
            return False

        expected_signature = hmac.new(
            settings.ZIINA_WEBHOOK_SECRET.encode(),
            raw_body,
            hashlib.sha256
        ).hexdigest()

        return hmac.compare_digest(
            signature,
            expected_signature
        )

    def post(self, request):

        print(
            "========== ZIINA WEBHOOK ==========",
            flush=True
        )

        # ---------------------------------
        # 1. Read raw request body FIRST
        # ---------------------------------

        raw_body = request.body

        # ---------------------------------
        # 2. Verify signature
        # ---------------------------------

        signature = request.headers.get(
            "X-Hmac-Signature"
        )

        if not self.verify_signature(
            raw_body,
            signature
        ):
            print(
                "ZIINA WEBHOOK SIGNATURE INVALID",
                flush=True
            )

            return Response(
                {"error": "Invalid signature"},
                status=401
            )

        print(
            "ZIINA SIGNATURE VERIFIED",
            flush=True
        )

        # ---------------------------------
        # 3. Parse JSON after verification
        # ---------------------------------

        try:
            data = json.loads(
                raw_body.decode("utf-8")
            )

        except (json.JSONDecodeError, UnicodeDecodeError):

            return Response(
                {"error": "Invalid JSON"},
                status=400
            )

        # Avoid logging complete customer/payment data
        event = data.get("event")

        print(
            "ZIINA WEBHOOK EVENT:",
            event,
            flush=True
        )

        # ---------------------------------
        # 4. Check event type
        # ---------------------------------

        if event != "payment_intent.status.updated":

            return Response(
                {
                    "success": True,
                    "message": "Ignored event"
                },
                status=200
            )

        # ---------------------------------
        # 5. Extract payment information
        # ---------------------------------

        payment = data.get("data", {})

        payment_id = payment.get("id")
        payment_status = payment.get("status")

        print(
            "ZIINA PAYMENT ID:",
            payment_id,
            flush=True
        )

        print(
            "ZIINA PAYMENT STATUS:",
            payment_status,
            flush=True
        )

        if not payment_id:
            return Response(
                {"error": "Payment ID missing"},
                status=400
            )

        # ---------------------------------
        # 6. Find corresponding order
        # ---------------------------------

        # order = Order.objects.filter(
        #     payment_id=payment_id
        # ).first()
        payment_attempt = PaymentAttempt.objects.select_related(
            "order"
        ).filter(
            payment_id=payment_id,
            gateway="ziina"
        ).first()

        if not payment_attempt:
            print(
                "PAYMENT ATTEMPT NOT FOUND:",
                payment_id,
                flush=True
            )
            return Response(
                {"error": "Payment attempt not found"},
                status=404
            )

        order = payment_attempt.order

        if not order:

            print(
                "ORDER NOT FOUND FOR ZIINA PAYMENT:",
                payment_id,
                flush=True
            )

            return Response(
                {"error": "Order not found"},
                status=404
            )

        # ---------------------------------
        # 7. Process payment status
        # ---------------------------------
        # if payment_status == "completed":

        #     payment_attempt.status = "completed"
        #     payment_attempt.save(update_fields=["status"])

        #     if order.payment_status != "paid":
        #         order.payment_status = "paid"
        #         order.save(update_fields=["payment_status"])

        #         Notification.objects.create(
        #             title="Payment Received",
        #             message=f"Ziina payment received for Order #{order.id}"
        #         )

        #         print(
        #             f"ORDER {order.id} MARKED AS PAID",
        #             flush=True
        #         )

        # elif payment_status == "failed":

        #     payment_attempt.status = "failed"
        #     payment_attempt.save(update_fields=["status"])

        #     print(
        #         f"ZIINA PAYMENT ATTEMPT FAILED FOR ORDER {order.id}",
        #         flush=True
        #     )

        # elif payment_status == "pending":

        #     payment_attempt.status = "pending"
        #     payment_attempt.save(update_fields=["status"])

        # elif payment_status == "requires_user_action":

        #     print("CUSTOMER ACTION REQUIRED", flush=True)

        # elif payment_status == "requires_payment_instrument":

        #     print("WAITING FOR PAYMENT INSTRUMENT", flush=True)

        # else:

        #     print(
        #         "UNHANDLED ZIINA PAYMENT STATUS:",
        #         payment_status,
        #         flush=True
        #     )

                # ---------------------------------
        # 7. Process payment status
        # ---------------------------------

        if payment_status == "completed":

            with transaction.atomic():

                locked_order = Order.objects.select_for_update().get(
                    pk=order.pk
                )

                locked_attempt = PaymentAttempt.objects.select_for_update().get(
                    pk=payment_attempt.pk
                )

                # Gateway confirms this payment really completed
                locked_attempt.status = "completed"
                locked_attempt.save(update_fields=["status"])

                # Order stock was already restored or order expired/failed
                if (
                    locked_order.stock_restored
                    or locked_order.payment_status == "failed"
                ):
                    print(
                        f"WARNING: Ziina payment completed after order failure/stock restoration. "
                        f"Order: {locked_order.id}, Payment: {payment_id}",
                        flush=True
                    )

                # Another payment gateway already paid this order
                elif locked_order.payment_status == "paid":

                    if locked_order.payment_id != payment_id:
                        print(
                            f"WARNING: MULTIPLE SUCCESSFUL PAYMENTS FOR ORDER "
                            f"{locked_order.id}. Existing payment: "
                            f"{locked_order.payment_id}, Ziina payment: {payment_id}",
                            flush=True
                        )

                    else:
                        print(
                            f"ZIINA PAYMENT ALREADY PROCESSED FOR ORDER {locked_order.id}",
                            flush=True
                        )

                else:
                    # This is the first successful payment for this order
                    locked_order.payment_status = "paid"
                    locked_order.status = "processing"
                    locked_order.payment_id = payment_id

                    locked_order.save(
                        update_fields=[
                            "payment_status",
                            "status",
                            "payment_id"
                        ]
                    )

                    Notification.objects.create(
                        title="Payment Received",
                        message=f"Ziina payment received for Order #{locked_order.id}"
                    )

                    print(
                        f"ORDER {locked_order.id} MARKED AS PAID BY ZIINA",
                        flush=True
                    )

        # elif payment_status == "failed":

        #     if payment_attempt.status != "completed":
        #         payment_attempt.status = "failed"
        #         payment_attempt.save(update_fields=["status"])

        #     print(
        #         f"ZIINA PAYMENT ATTEMPT FAILED FOR ORDER {order.id}",
        #         flush=True
        #     )

        # elif payment_status == "pending":

        #     if payment_attempt.status not in ["completed", "failed"]:
        #         payment_attempt.status = "pending"
        #         payment_attempt.save(update_fields=["status"])

        elif payment_status == "failed":

            with transaction.atomic():

                locked_order = Order.objects.select_for_update().get(
                    pk=order.pk
                )

                locked_attempt = PaymentAttempt.objects.select_for_update().get(
                    pk=payment_attempt.pk
                )

                if locked_attempt.status not in ["completed", "authorized"]:
                    locked_attempt.status = "failed"
                    locked_attempt.save(update_fields=["status"])

            print(
                f"ZIINA PAYMENT ATTEMPT FAILED FOR ORDER {order.id}",
                flush=True
            )

        elif payment_status == "pending":

            with transaction.atomic():

                locked_order = Order.objects.select_for_update().get(
                    pk=order.pk
                )

                locked_attempt = PaymentAttempt.objects.select_for_update().get(
                    pk=payment_attempt.pk
                )

                if locked_attempt.status not in [
                    "completed",
                    "failed",
                    "authorized"
                ]:
                    locked_attempt.status = "pending"
                    locked_attempt.save(update_fields=["status"])


        elif payment_status == "requires_user_action":

            print("CUSTOMER ACTION REQUIRED", flush=True)

        elif payment_status == "requires_payment_instrument":

            print("WAITING FOR PAYMENT INSTRUMENT", flush=True)

        else:

            print(
                "UNHANDLED ZIINA PAYMENT STATUS:",
                payment_status,
                flush=True
            )

        return Response(
            {"success": True},
            status=200
        )


from django.http import JsonResponse
from ChronasAdmin.models import FineArtSize, Frame, Material
from ChronusUser.currency import convert_price

def calculate_price(request):

    size_id = request.GET.get("size")
    frame_id = request.GET.get("frame")
    material_id = request.GET.get("material")

    currency = request.GET.get(
        "currency",
        "AED"
    ).upper()

    size = FineArtSize.objects.get(id=size_id)
    frame = Frame.objects.get(id=frame_id)
    material = Material.objects.get(id=material_id)

    price = size.price + frame.extra_price + material.extra_price

    return JsonResponse({
        "price": convert_price(
            price,
            currency
        ),
        "currency": currency
    })


@api_view(["GET"])
@permission_classes([AllowAny])
def track_order(request, order_id):

    order = get_object_or_404(Order, id=order_id)

    return Response({

        "order_id": order.id,

        "status": order.status,

        "currency": order.currency,

        "total_amount": convert_price(
            order.total_amount,
            order.currency
        ),

        "tracking_link": order.tracking_link,

        "tracking_number": order.tracking_number,

        "carrier": order.carrier,

        "shipped_at": order.shipped_at
    })




# class CreateTabbyPayment(APIView):
#     permission_classes = [AllowAny]

#     def post(self, request):
#         try:
#             order_id = request.data.get("order_id")

#             if not order_id:
#                 return Response(
#                     {"error": "order_id required"},
#                     status=400
#                 )

#             order = Order.objects.get(id=order_id)

#             # SECURITY CHECK
#             if request.user.is_authenticated:

#                 if order.user != request.user:
#                     return Response(
#                         {"error": "Unauthorized order access"},
#                         status=403
#                     )

#             else:
#                 guest_id = request.headers.get("X-Guest-Id")

#                 print("Order Guest ID:", order.guest_id)
#                 print("Header Guest ID:", guest_id)

#                 if not guest_id or order.guest_id != guest_id:
#                     return Response(
#                         {"error": "Unauthorized guest order"},
#                         status=403
#                     )

#             url = "https://api.tabby.ai/api/v2/checkout"

#             headers = {
#                 "Authorization": f"Bearer {settings.TABBY_SECRET_KEY}",
#                 "Content-Type": "application/json"
#             }

#             payload = {
#                 "payment": {
#                     "amount": str(order.total_amount),
#                     "currency": "AED",
#                     "description": f"Order #{order.id}",
#                     "buyer": {
#                         "email": order.email,
#                         "phone": order.phone,
#                         "name": request.data.get("name", "Customer")
#                     },
#                     "order": {
#                         "reference_id": str(order.id),
#                         "items": [
#                             {
#                                 "title": item.product.name if item.product else "Product",
#                                 "quantity": item.quantity,
#                                 "unit_price": str(item.price),
#                                 "category": (
#                                     item.product.category.name
#                                     if item.product and item.product.category
#                                     else "General"
#                                 )
#                             }
#                             for item in order.items.all()
#                         ]
#                     },
#                     "shipping_address": {
#                         "address": order.shipping_address,
#                         "city": request.data.get("city", ""),
#                         "country": request.data.get("country", "AE")
#                     },
#                     "buyer_history": {
#                         "registered_since": "2024-01-01",
#                         "loyalty_level": 0
#                     }
#                 },
#                 "lang": "en",
#                 "merchant_code": "VVAE",
#                 "merchant_urls": {
#                     "success": "https://chronosgallery.com/payment-success",
#                     "cancel": "https://chronosgallery.com/payment-cancel",
#                     "failure": "https://chronosgallery.com/payment-failure"
#                 }
#             }

#             print("TABBY URL:", url)
#             print("TABBY PAYLOAD:", payload)

#             response = requests.post(
#                 url,
#                 json=payload,
#                 headers=headers,
#                 timeout=30
#             )

#             print("STATUS:", response.status_code)
#             print("RESPONSE TEXT:")
#             print(response.text)

#             try:
#                 data = response.json()
#             except Exception:
#                 return Response(
#                     {
#                         "error": "Tabby returned non-JSON response",
#                         "status_code": response.status_code,
#                         "response": response.text
#                     },
#                     status=500
#                 )

#             if response.status_code not in [200, 201]:
#                 return Response(
#                     {
#                         "error": data
#                     },
#                     status=400
#                 )

#             return Response({
#                 "payment_id": data.get("id"),
#                 "payment_url": data.get("configuration", {})
#                                   .get("available_products", {})
#                                   .get("installments", {})
#                                   .get("web_url"),
#                 "full_response": data
#             })

#         except Order.DoesNotExist:
#             return Response(
#                 {"error": "Invalid order"},
#                 status=404
#             )

#         except Exception as e:
#             import traceback
#             traceback.print_exc()

#             return Response(
#                 {"error": str(e)},
#                 status=500
#             )
        
# class CreateTabbyPayment(APIView):
#     permission_classes = [AllowAny]

#     def post(self, request):
#         try:
#             order_id = request.data.get("order_id")

#             if not order_id:
#                 return Response(
#                     {"error": "order_id required"},
#                     status=400
#                 )

#             order = Order.objects.get(id=order_id)

#             # SECURITY CHECK
#             if request.user.is_authenticated:

#                 if order.user != request.user:
#                     return Response(
#                         {"error": "Unauthorized order access"},
#                         status=403
#                     )

#             else:
#                 guest_id = request.headers.get("X-Guest-Id")

#                 print("Order Guest ID:", order.guest_id)
#                 print("Header Guest ID:", guest_id)

#                 if not guest_id or order.guest_id != guest_id:
#                     return Response(
#                         {"error": "Unauthorized guest order"},
#                         status=403
#                     )

#             url = "https://api.tabby.ai/api/v2/checkout"

#             headers = {
#                 "Authorization": f"Bearer {settings.TABBY_SECRET_KEY}",
#                 "Content-Type": "application/json"
#             }

#             payload = {
#                 "payment": {
#                     "amount": float(order.total_amount),
#                     "currency": "AED",
#                     "description": f"Order #{order.id}",
#                     "buyer": {
#                         "email": order.email,
#                         "phone": order.phone,
#                         "name": request.data.get("name", "Customer")
#                     },
#                     "order": {
#                         "reference_id": str(order.id),
#                         "items": [
#                             {
#                                 "title": item.product.name if item.product else "Product",
#                                 "quantity": item.quantity,
#                                 "unit_price": float(item.price),
#                                 "category": (
#                                     item.product.category.name
#                                     if item.product and item.product.category
#                                     else "General"
#                                 )
#                             }
#                             for item in order.items.all()
#                         ]
#                     },
#                     "shipping_address": {
#                         "address": order.shipping_address,
#                         "city": request.data.get("city", ""),
#                         "country": request.data.get("country", "AE")
#                     },
#                     "buyer_history": {
#                         "registered_since": "2024-01-01",
#                         "loyalty_level": 0
#                     }
#                 },
#                 "lang": "en",
#                 "merchant_code": "VVAE",
#                 "merchant_urls": {
#                     "success": "https://chronosgallery.com/payment-success",
#                     "cancel": "https://chronosgallery.com/payment-cancel",
#                     "failure": "https://chronosgallery.com/payment-failure"
#                 }
#             }

#             # DEBUGGING
#             if not settings.TABBY_SECRET_KEY:
#                 return Response(
#                     {"error": "TABBY_SECRET_KEY is empty"},
#                     status=500
#                 )

#             print("\n================ TABBY REQUEST ================")
#             print("URL:")
#             print(url)

#             print("\nSECRET KEY:")
#             print(repr(settings.TABBY_SECRET_KEY))

#             print("\nHEADERS:")
#             print(headers)

#             print("\nPAYLOAD:")
#             print(payload)

#             response = requests.post(
#                 url,
#                 json=payload,
#                 headers=headers,
#                 timeout=30
#             )

#             print("\n================ TABBY RESPONSE ================")

#             print("STATUS CODE:")
#             print(response.status_code)

#             print("\nRESPONSE HEADERS:")
#             print(dict(response.headers))

#             print("\nRESPONSE BODY:")
#             print(repr(response.text))

#             print("\n================================================")

#             try:
#                 data = response.json()
#             except Exception as json_error:
#                 print("JSON PARSE ERROR:", str(json_error))

#                 return Response(
#                     {
#                         "error": "Tabby returned non-JSON response",
#                         "status_code": response.status_code,
#                         "response": response.text,
#                         "headers": dict(response.headers)
#                     },
#                     status=500
#                 )

#             if response.status_code not in [200, 201]:
#                 return Response(
#                     {
#                         "error": data,
#                         "status_code": response.status_code
#                     },
#                     status=400
#                 )

#             return Response({
#                 "payment_id": data.get("id"),
#                 "payment_url": data.get("configuration", {})
#                                   .get("available_products", {})
#                                   .get("installments", {})
#                                   .get("web_url"),
#                 "full_response": data
#             })

#         except Order.DoesNotExist:
#             return Response(
#                 {"error": "Invalid order"},
#                 status=404
#             )

#         except Exception as e:
#             import traceback
#             traceback.print_exc()

#             return Response(
#                 {"error": str(e)},
#                 status=500
#             )
        
from .currency import convert_amount

import requests
import traceback

from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import AllowAny

from django.conf import settings

from ChronasAdmin.models import Order

import requests
import traceback

from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import AllowAny
from django.conf import settings
from decimal import Decimal
from ChronasAdmin.models import Order
from datetime import timezone as dt_timezone
from django.utils import timezone
from decimal import Decimal



class CreateTabbyPayment(APIView):

    permission_classes = [AllowAny]

    def post(self, request):

        try:

            print(
                "========== TABBY START ==========",
                flush=True
            )

            order_id = request.data.get("order_id")

            if not order_id:
                return Response(
                    {"error": "order_id required"},
                    status=400
                )

            order = Order.objects.get(id=order_id)

            print("ORDER:", order.id, flush=True)
            print("ORDER TOTAL:", order.total_amount, flush=True)

            # ----------------------------------
            # 1. SECURITY CHECK
            # ----------------------------------

            if request.user.is_authenticated:

                if order.user != request.user:
                    return Response(
                        {"error": "Unauthorized order access"},
                        status=403
                    )

            else:

                guest_id = request.headers.get("X-Guest-Id")

                if not guest_id or order.guest_id != guest_id:
                    return Response(
                        {"error": "Unauthorized guest order"},
                        status=403
                    )

            # ----------------------------------
            # 2. CHECK ORDER STATUS
            # ----------------------------------

            if order.payment_status != "pending" or order.stock_restored:

                return Response(
                    {
                        "error": "This order is no longer available for payment.",
                        "message": "Please create a new order and try again."
                    },
                    status=400
                )

            # ----------------------------------
            # 3. VALIDATE CURRENCY
            # ----------------------------------

            currency = order.currency.upper()

            supported_currencies = [
                "AED",
                "SAR",
                "KWD",
                "BHD",
                "QAR"
            ]

            if currency not in supported_currencies:

                return Response(
                    {
                        "error": "Currency not supported by Tabby",
                        "currency": currency
                    },
                    status=400
                )

            # ----------------------------------
            # 4. TABBY API CONFIGURATION
            # ----------------------------------

            url = "https://api.tabby.ai/api/v2/checkout"

            headers = {
                "Authorization": f"Bearer {settings.TABBY_SECRET_KEY}",
                "Content-Type": "application/json"
            }

            shipping_amount = (
                order.shipping_charge or Decimal("0.00")
            )

            # ----------------------------------
            # 5. BUYER REGISTRATION DATE
            # ----------------------------------

            if order.user:
                registered_since = order.user.date_joined
            else:
                registered_since = order.created_at

            if timezone.is_naive(registered_since):
                registered_since = timezone.make_aware(
                    registered_since
                )

            registered_since = (
                registered_since
                .astimezone(dt_timezone.utc)
                .isoformat()
                .replace("+00:00", "Z")
            )

            # ----------------------------------
            # 6. TABBY PAYLOAD
            # ----------------------------------

            payload = {

                "payment": {

                    "amount": str(order.total_amount),

                    "currency": currency,

                    "description": f"Order #{order.id}",

                    "buyer": {

                        "email": order.email,

                        "phone": order.phone,

                        "name": (
                            order.receiver_name or "Customer"
                        )
                    },

                    "order": {

                        "reference_id": str(order.id),

                        "shipping_amount": str(shipping_amount),

                        "tax_amount": "0.00",

                        "discount_amount": "0.00",

                        "items": [

                            {

                                "title": (
                                    item.product.name
                                    if item.product
                                    else "Product"
                                ),

                                "quantity": item.quantity,

                                "unit_price": str(item.price),

                                "category": (
                                    item.product.category.name
                                    if item.product
                                    and item.product.category
                                    else "General"
                                )

                            }

                            for item in order.items.all()

                        ]

                    },

                    "shipping_address": {

                        "address": order.shipping_address,

                        "city": order.city,

                        "country": order.country

                    },

                    "buyer_history": {

                        "registered_since": registered_since,

                        "loyalty_level": 0

                    }

                },

                "lang": "en",

                "merchant_code": "VVAE",

                "merchant_urls": {

                    "success": (
                        "https://chronosgallery.com/"
                        "payment-success?gateway=tabby"
                    ),

                    "cancel": (
                        "https://chronosgallery.com/"
                        "payment-cancel?gateway=tabby"
                    ),

                    "failure": (
                        "https://chronosgallery.com/"
                        "payment-failure?gateway=tabby"
                    )

                }

            }

            print(
                "TABBY PAYLOAD:",
                payload,
                flush=True
            )

            # ----------------------------------
            # 7. CREATE TABBY CHECKOUT SESSION
            # ----------------------------------

            response = requests.post(
                url,
                json=payload,
                headers=headers,
                timeout=30
            )

            print(
                "TABBY STATUS:",
                response.status_code,
                flush=True
            )

            print(
                "TABBY RAW RESPONSE:",
                response.text,
                flush=True
            )

            try:
                data = response.json()

            except Exception:

                return Response(
                    {
                        "error": "Invalid Tabby response",
                        "response": response.text
                    },
                    status=500
                )

            if response.status_code not in [200, 201]:

                return Response(
                    {"error": data},
                    status=response.status_code
                )

            # ----------------------------------
            # 8. HANDLE PRE-SCORING REJECTION
            # ----------------------------------

            session_status = str(
                data.get("status", "")
            ).lower()

            if session_status == "rejected":

                print(
                    f"TABBY PRE-SCORING REJECTED: Order {order.id}",
                    flush=True
                )

                tabby_payment_id = (
                    data.get("payment", {}).get("id")
                )

                # Record rejected attempt if an ID is supplied.
                if tabby_payment_id:

                    PaymentAttempt.objects.get_or_create(
                        payment_id=tabby_payment_id,
                        defaults={
                            "order": order,
                            "gateway": "tabby",
                            "status": "rejected"
                        }
                    )

                # ----------------------------------
                # CHECK OTHER ACTIVE PAYMENT ATTEMPTS
                # ----------------------------------

                stock_restored = False

                with transaction.atomic():

                    locked_order = Order.objects.select_for_update().get(
                        id=order.id
                    )

                    if (
                        locked_order.payment_status != "paid"
                        and not locked_order.stock_restored
                    ):

                        active_attempts = (
                            locked_order.payment_attempts.filter(
                                status__in=[
                                    "pending",
                                    "authorized",
                                    "completed"
                                ]
                            )
                        )

                        if tabby_payment_id:
                            active_attempts = active_attempts.exclude(
                                payment_id=tabby_payment_id
                            )

                        if active_attempts.exists():

                            print(
                                f"STOCK RETAINED: Another active payment "
                                f"exists for order {order.id}",
                                flush=True
                            )

                        else:

                            stock_restored = release_order_stock(
                                locked_order.id
                            )

                print(
                    f"TABBY REJECTION STOCK RESTORATION: "
                    f"Order {order.id}, Result: {stock_restored}",
                    flush=True
                )

                return Response(
                    {
                        "status": "rejected",
                        "code": "TABBY_PRE_SCORING_REJECTED",
                        "order_id": order.id,
                        "stock_restored": stock_restored,
                        "message": (
                            "Sorry, Tabby is unable to approve this purchase. "
                            "Please create a new order to try again."
                        )
                    },
                    status=200
                )

            # ----------------------------------
            # 9. VALIDATE TABBY SESSION STATUS
            # ----------------------------------

            if session_status not in ["created", "approved"]:

                return Response(
                    {
                        "status": "error",
                        "code": "TABBY_SESSION_NOT_READY",
                        "message": (
                            "Unable to initiate Tabby checkout."
                        )
                    },
                    status=502
                )

            # ----------------------------------
            # 10. GET TABBY PAYMENT ID
            # ----------------------------------

            tabby_payment_id = (
                data.get("payment", {}).get("id")
            )

            if not tabby_payment_id:

                print(
                    "TABBY PAYMENT ID NOT FOUND IN RESPONSE",
                    flush=True
                )

                return Response(
                    {
                        "error": "Tabby payment ID not found",
                        "response": data
                    },
                    status=500
                )

            # ----------------------------------
            # 11. EXTRACT CHECKOUT URL
            # ----------------------------------

            payment_url = None

            installments = (
                data.get("configuration", {})
                .get("available_products", {})
                .get("installments", [])
            )

            if installments and isinstance(installments, list):

                payment_url = installments[0].get("web_url")

            if not payment_url:

                payment_url = data.get("web_url")

            # ----------------------------------
            # 12. RECORD PAYMENT ATTEMPT
            # ----------------------------------

            PaymentAttempt.objects.get_or_create(
                payment_id=tabby_payment_id,
                defaults={
                    "order": order,
                    "gateway": "tabby",
                    "status": "pending"
                }
            )

            print(
                "TABBY PAYMENT ID:",
                tabby_payment_id,
                flush=True
            )

            # Do not restore stock here.
            # A Tabby payment session has already been created.

            if not payment_url:

                print(
                    "TABBY CHECKOUT URL MISSING",
                    flush=True
                )

                return Response(
                    {
                        "status": "error",
                        "code": "TABBY_CHECKOUT_URL_MISSING",
                        "payment_id": tabby_payment_id,
                        "message": (
                            "Tabby created a payment session, "
                            "but the checkout URL is unavailable. "
                            "Please contact support."
                        )
                    },
                    status=502
                )

            # ----------------------------------
            # 13. SUCCESS RESPONSE
            # ----------------------------------

            print(
                "TABBY PAYMENT URL:",
                payment_url,
                flush=True
            )

            return Response(
                {
                    "payment_id": tabby_payment_id,
                    "payment_url": payment_url,
                    "order_id": order.id
                },
                status=200
            )

        except Order.DoesNotExist:

            return Response(
                {"error": "Invalid order"},
                status=404
            )

        except Exception as e:

            print(
                "=========== TABBY ERROR ===========",
                flush=True
            )

            print(str(e), flush=True)

            traceback.print_exc()

            return Response(
                {"error": str(e)},
                status=500
            )



def capture_tabby_payment(order, payment_id):
    """
    Capture an authorized Tabby payment.
    Returns (success, response_data).
    """

    if not payment_id:
        return False, {
            "error": "Tabby payment ID is missing"
        }

    capture_url = (
        f"https://api.tabby.ai/api/v2/payments/"
        f"{payment_id}/captures"
    )

    headers = {
        "Authorization": f"Bearer {settings.TABBY_SECRET_KEY}",
        "Content-Type": "application/json",
    }

    shipping_amount = order.shipping_charge or Decimal("0.00")

    payload = {
        "amount": str(order.total_amount),
        "reference_id": f"order-{order.id}-capture",
        "shipping_amount": str(shipping_amount),
        "tax_amount": "0.00",
        "discount_amount": "0.00",
    }

    print("========== TABBY CAPTURE ==========", flush=True)
    print("CAPTURE URL:", capture_url, flush=True)
    print("CAPTURE PAYLOAD:", payload, flush=True)

    try:
        response = requests.post(
            capture_url,
            json=payload,
            headers=headers,
            timeout=30
        )

        print(
            "TABBY CAPTURE STATUS:",
            response.status_code,
            flush=True
        )

        print(
            "TABBY CAPTURE RESPONSE:",
            response.text,
            flush=True
        )

        try:
            data = response.json()
        except ValueError:
            data = {"raw_response": response.text}

        if response.status_code not in [200, 201]:
            return False, data

        return True, data

    except requests.RequestException as e:
        print(
            "TABBY CAPTURE REQUEST ERROR:",
            str(e),
            flush=True
        )

        return False, {
            "error": str(e),
            "capture_status": "unknown"
        }


# class CreateTabbyPayment(APIView):

#     permission_classes = [AllowAny]


#     def post(self, request):

#         try:

#             print(
#                 "========== TABBY START ==========",
#                 flush=True
#             )


#             order_id = request.data.get("order_id")


#             if not order_id:

#                 return Response(
#                     {
#                         "error": "order_id required"
#                     },
#                     status=400
#                 )


#             order = Order.objects.get(
#                 id=order_id
#             )


#             print(
#                 "ORDER:",
#                 order.id,
#                 flush=True
#             )


#             print(
#                 "ORDER TOTAL:",
#                 order.total_amount,
#                 flush=True
#             )


#             # SECURITY CHECK

#             if request.user.is_authenticated:

#                 if order.user != request.user:

#                     return Response(
#                         {
#                             "error": "Unauthorized order access"
#                         },
#                         status=403
#                     )


#             else:

#                 guest_id = request.headers.get(
#                     "X-Guest-Id"
#                 )


#                 if not guest_id or order.guest_id != guest_id:

#                     return Response(
#                         {
#                             "error": "Unauthorized guest order"
#                         },
#                         status=403
#                     )


#             currency = order.currency.upper()


#             supported_currencies = [
#                 "AED",
#                 "SAR",
#                 "KWD",
#                 "BHD",
#                 "QAR"
#             ]


#             if currency not in supported_currencies:

#                 return Response(
#                     {
#                         "error": "Currency not supported by Tabby",
#                         "currency": currency
#                     },
#                     status=400
#                 )


#             url = "https://api.tabby.ai/api/v2/checkout"


#             headers = {

#                 "Authorization": f"Bearer {settings.TABBY_SECRET_KEY}",

#                 "Content-Type": "application/json"

#             }
#             shipping_amount = order.shipping_charge or Decimal("0.00")
#             # Get actual customer registration date
#             if order.user:
#                 registered_since = order.user.date_joined
#             else:
#                 registered_since = order.created_at

#             # Convert to UTC ISO 8601 format
#             if timezone.is_naive(registered_since):
#                 registered_since = timezone.make_aware(registered_since)

#             registered_since = (
#                 registered_since
#                 .astimezone(dt_timezone.utc)
#                 .isoformat()
#                 .replace("+00:00", "Z")
# )

#             payload = {


#                 "payment": {


#                     "amount": str(
#                         order.total_amount
#                     ),


#                     "currency": currency,


#                     "description": f"Order #{order.id}",


#                     "buyer": {

#                         "email": order.email,

#                         "phone": order.phone,

#                         "name": (
#                             order.receiver_name
#                             or "Customer"
#                         )

#                     },


#                     "order": {


#                         "reference_id": str(
#                             order.id
#                         ),
#                         "shipping_amount": str(shipping_amount),
#                         "tax_amount": "0.00",
#                         "discount_amount": "0.00",


#                         "items": [

#                             {

#                                 "title": (
#                                     item.product.name
#                                     if item.product
#                                     else "Product"
#                                 ),


#                                 "quantity": item.quantity,


#                                 "unit_price": str(
#                                     item.price
#                                 ),


#                                 "category": (
#                                     item.product.category.name
#                                     if item.product
#                                     and item.product.category
#                                     else "General"
#                                 )

#                             }

#                             for item in order.items.all()

#                         ]

#                     },


#                     "shipping_address": {

#                         "address": order.shipping_address,

#                         "city": order.city,

#                         "country": order.country

#                     },


#                     "buyer_history": {

#                         "registered_since":  registered_since,

#                         "loyalty_level": 0

#                     }

#                 },


#                 "lang": "en",


#                 "merchant_code": "VVAE",


#                 "merchant_urls": {
#                         "success": "https://chronosgallery.com/payment-success?gateway=tabby",
#                         "cancel": "https://chronosgallery.com/payment-cancel?gateway=tabby",
#                         "failure": "https://chronosgallery.com/payment-failure?gateway=tabby"
#                     }


#             }


#             print(
#                 "TABBY PAYLOAD:",
#                 payload,
#                 flush=True
#             )


#             response = requests.post(
#                 url,
#                 json=payload,
#                 headers=headers,
#                 timeout=30
#             )


#             print(
#                 "TABBY STATUS:",
#                 response.status_code,
#                 flush=True
#             )


#             print(
#                 "TABBY RAW RESPONSE:",
#                 response.text,
#                 flush=True
#             )


#             try:

#                 data = response.json()


#             except Exception:


#                 return Response(
#                     {
#                         "error": "Invalid Tabby response",
#                         "response": response.text
#                     },
#                     status=500
#                 )


            

#             # FIXED CHECKOUT URL EXTRACTION

#             # payment_url = None
#             if response.status_code not in [200, 201]:

#                 return Response(
#                     {
#                         "error": data
#                     },
#                     status=response.status_code
#                 )

           
#             # Handle Tabby pre-scoring rejection
#             session_status = str(data.get("status", "")).lower()

#             if session_status == "rejected":
                
#                 return Response(
#                     {
#                         "status": "rejected",
#                         "code": "TABBY_PRE_SCORING_REJECTED",
#                         "message": (
#                             "Sorry, Tabby is unable to approve this purchase. "
#                             "Please use an alternative payment method for your order."
#                         )
#                     },
#                     status=200
#                 )

#             if session_status not in ["created", "approved"]:
#                 return Response(
#                     {
#                         "status": "error",
#                         "code": "TABBY_SESSION_NOT_READY",
#                         "message": "Unable to initiate Tabby checkout."
#                     },
#                     status=502
#                 )

#             tabby_payment_id = (data.get("payment", {}).get("id"))
#             if not tabby_payment_id:
#                 print(
#                     "TABBY PAYMENT ID NOT FOUND IN RESPONSE",
#                     flush=True
#                 )
#                 return Response(
#                     {
#                         "error": "Tabby payment ID not found",
#                         "response": data
#                     },
#                     status=500
#                 )
#             # order.payment_id = tabby_payment_id
#             # order.save(update_fields=["payment_id"])
#             PaymentAttempt.objects.create(
#                 order=order,
#                 gateway="tabby",
#                 payment_id=tabby_payment_id,
#                 status="pending"
# )
#             print(
#                     "TABBY PAYMENT ID:",
#                     tabby_payment_id,
#                     flush=True
#                 )
            



#             # FIXED CHECKOUT URL EXTRACTION

#             payment_url = None


#             installments = (
#                 data.get(
#                     "configuration",
#                     {}
#                 )
#                 .get(
#                     "available_products",
#                     {}
#                 )
#                 .get(
#                     "installments",
#                     []
#                 )
#             )


#             if (
#                 installments
#                 and isinstance(
#                     installments,
#                     list
#                 )
#             ):

#                 payment_url = installments[0].get(
#                     "web_url"
#                 )


#             if not payment_url:

#                 payment_url = data.get(
#                     "web_url"
#                 )
#             if not payment_url:
#                 return Response(
#                     {
#                         "status": "error",
#                         "code": "TABBY_CHECKOUT_URL_MISSING",
#                         "message": "Unable to retrieve Tabby checkout URL."
#                     },
#                     status=502
#                 )


#             print(
#                 "TABBY PAYMENT URL:",
#                 payment_url,
#                 flush=True
#             )


#             return Response(
#                 {
#                     "payment_id": tabby_payment_id,
#                     "payment_url": payment_url
#                 }
#             )


#         except Order.DoesNotExist:


#             return Response(
#                 {
#                     "error": "Invalid order"
#                 },
#                 status=404
#             )


#         except Exception as e:


#             print(
#                 "=========== TABBY ERROR ===========",
#                 flush=True
#             )


#             print(
#                 str(e),
#                 flush=True
#             )


#             traceback.print_exc()


#             return Response(
#                 {
#                     "error": str(e)
#                 },
#                 status=500
#             )


# def capture_tabby_payment(order, payment_id):
#     """
#     Capture an authorized Tabby payment.
#     Returns (success, response_data).
#     """

#     # if not order.payment_id:
#     #     return False, {
#     #         "error": "Order does not have a Tabby payment ID"
#     #     }
#     if not payment_id:
#         return False, {
#             "error": "Tabby payment ID is missing"
#         }

#     # capture_url = (
#     #     f"https://api.tabby.ai/api/v2/payments/"
#     #     f"{order.payment_id}/captures"
#     # )
#     capture_url = f"https://api.tabby.ai/api/v2/payments/{payment_id}/captures"
#     headers = {
#         "Authorization": f"Bearer {settings.TABBY_SECRET_KEY}",
#         "Content-Type": "application/json",
#     }

#     shipping_amount = order.shipping_charge or Decimal("0.00")

#     payload = {
#         "amount": str(order.total_amount),
#         "reference_id": f"order-{order.id}-capture",
#         "shipping_amount": str(shipping_amount),
#         "tax_amount": "0.00",
#         "discount_amount": "0.00",
#     }

#     print(
#         "========== TABBY CAPTURE ==========",
#         flush=True
#     )

#     print(
#         "CAPTURE URL:",
#         capture_url,
#         flush=True
#     )

#     print(
#         "CAPTURE PAYLOAD:",
#         payload,
#         flush=True
#     )

#     response = requests.post(
#         capture_url,
#         json=payload,
#         headers=headers,
#         timeout=30
#     )

#     print(
#         "TABBY CAPTURE STATUS:",
#         response.status_code,
#         flush=True
#     )

#     print(
#         "TABBY CAPTURE RESPONSE:",
#         response.text,
#         flush=True
#     )

#     try:
#         data = response.json()
#     except Exception:
#         data = {
#             "raw_response": response.text
#         }

#     if response.status_code not in [200, 201]:
#         return False, data

#     return True, data


from .models import Order
from django.conf import settings
from rest_framework.views import APIView
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
import requests
import traceback


from django.contrib.auth.tokens import default_token_generator
from django.utils.http import urlsafe_base64_encode, urlsafe_base64_decode
from django.utils.encoding import force_bytes
from django.core.mail import send_mail
from django.contrib.auth.models import User
from django.db import transaction

class TabbyWebhook(APIView):

    permission_classes = [AllowAny]

    def post(self, request):

        print(
            "========== TABBY WEBHOOK ==========",
            flush=True
        )

        try:

            # ==================================================
            # 1. Verify webhook secret
            # ==================================================

            received_secret = request.headers.get(
                "X-Tabby-Webhook-Secret"
            )

            if received_secret != settings.TABBY_WEBHOOK_SECRET:

                print(
                    "INVALID TABBY WEBHOOK SECRET",
                    flush=True
                )

                return Response(
                    {
                        "error": "Unauthorized"
                    },
                    status=401
                )

            print(
                "WEBHOOK SECRET VERIFIED",
                flush=True
            )


            # ==================================================
            # 2. Get webhook payload
            # ==================================================

            data = request.data

            print(
                "TABBY WEBHOOK DATA:",
                data,
                flush=True
            )

            payment_id = data.get("id")

            webhook_status = data.get("status")


            if not payment_id:

                print(
                    "TABBY PAYMENT ID MISSING",
                    flush=True
                )

                return Response(
                    {
                        "error": "payment id missing"
                    },
                    status=400
                )


            print(
                "TABBY PAYMENT ID:",
                payment_id,
                flush=True
            )

            print(
                "TABBY WEBHOOK STATUS:",
                webhook_status,
                flush=True
            )


            # ==================================================
            # 3. Find Order
            # ==================================================

            # order = Order.objects.filter(
            #     payment_id=payment_id
            # ).first()

            payment_attempt = PaymentAttempt.objects.select_related(
                "order"
            ).filter(
                payment_id=payment_id,
                gateway="tabby"
            ).first()

            if not payment_attempt:
                print(
                    "TABBY PAYMENT ATTEMPT NOT FOUND:",
                    payment_id,
                    flush=True
                )
                return Response(
                    {"message": "Payment attempt not found"},
                    status=200
                )

            order = payment_attempt.order


            if not order:

                print(
                    "ORDER NOT FOUND FOR PAYMENT:",
                    payment_id,
                    flush=True
                )

                # Return 200 so Tabby does not repeatedly
                # retry a payment that doesn't exist locally.

                return Response(
                    {
                        "status": "ignored"
                    },
                    status=200
                )


            print(
                "ORDER FOUND:",
                order.id,
                flush=True
            )

            print(
                "CURRENT PAYMENT STATUS:",
                order.payment_status,
                flush=True
            )

            print(
                "CURRENT ORDER STATUS:",
                order.status,
                flush=True
            )


            # ==================================================
            # 4. Retrieve payment directly from Tabby
            # ==================================================

            verify_url = (
                f"https://api.tabby.ai/api/v2/payments/"
                f"{payment_id}"
            )

            headers = {
                "Authorization":
                    f"Bearer {settings.TABBY_SECRET_KEY}",

                "Content-Type":
                    "application/json"
            }


            verify_response = requests.get(
                verify_url,
                headers=headers,
                timeout=20
            )


            print(
                "TABBY VERIFY STATUS:",
                verify_response.status_code,
                flush=True
            )

            print(
                "TABBY VERIFY RESPONSE:",
                verify_response.text,
                flush=True
            )


            if verify_response.status_code != 200:

                print(
                    "TABBY PAYMENT VERIFICATION FAILED",
                    flush=True
                )

                return Response(
                    {
                        "error":
                            "Unable to verify Tabby payment"
                    },
                    status=500
                )


            payment_data = verify_response.json()


            # ==================================================
            # 5. Get verified payment status
            # ==================================================

            payment_status = (
                payment_data
                .get("status", "")
                .upper()
            )


            print(
                "VERIFIED TABBY PAYMENT STATUS:",
                payment_status,
                flush=True
            )


            # ==================================================
            # 6. Payment already CLOSED
            # ==================================================

            if payment_status == "CLOSED":

                with transaction.atomic():

                    locked_order = Order.objects.select_for_update().get(
                        pk=order.pk
                    )

                    locked_attempt = PaymentAttempt.objects.select_for_update().get(
                        pk=payment_attempt.pk
                    )

                    if locked_order.stock_restored or locked_order.payment_status == "failed":

                        print(
                            f"WARNING: Tabby payment CLOSED after stock restoration. "
                            f"Order: {locked_order.id}, Payment: {payment_id}",
                            flush=True
                        )

                        return Response(
                            {
                                "status": "payment_reconciliation_required",
                                "order_id": locked_order.id
                            },
                            status=200
                        )

                    if locked_order.payment_status == "paid":

                        locked_attempt.status = "completed"
                        locked_attempt.save(update_fields=["status"])

                        if locked_order.payment_id != payment_id:
                            print(
                                f"WARNING: Another payment already paid Order "
                                f"{locked_order.id}. Tabby Payment: {payment_id}, "
                                f"Winning Payment: {locked_order.payment_id}",
                                flush=True
                            )

                        return Response(
                            {"status": "already_processed"},
                            status=200
                        )

                    locked_order.payment_status = "paid"
                    locked_order.status = "processing"
                    locked_order.payment_id = payment_id

                    locked_order.save(
                        update_fields=[
                            "payment_status",
                            "status",
                            "payment_id"
                        ]
                    )

                    locked_attempt.status = "completed"
                    locked_attempt.save(update_fields=["status"])

                    print(
                        "ORDER PAYMENT MARKED AS PAID:",
                        locked_order.id,
                        flush=True
                    )

            elif payment_status == "AUTHORIZED":

                # Lock order and payment attempt before authorizing.
                with transaction.atomic():

                    locked_order = Order.objects.select_for_update().get(
                        pk=order.pk
                    )

                    locked_attempt = PaymentAttempt.objects.select_for_update().get(
                        pk=payment_attempt.pk
                    )

                    if (
                        locked_order.stock_restored
                        or locked_order.payment_status == "failed"
                    ):
                        print(
                            f"Tabby authorization received after order expiry. "
                            f"Order: {locked_order.id}",
                            flush=True
                        )

                        return Response(
                            {
                                "status": "order_already_failed",
                                "order_id": locked_order.id
                            },
                            status=200
                        )

                    if locked_order.payment_status == "paid":
                        return Response(
                            {"status": "order_already_paid"},
                            status=200
                        )

                    locked_attempt.status = "authorized"
                    locked_attempt.save(update_fields=["status"])

                    print(
                        "TABBY PAYMENT AUTHORIZED:",
                        locked_order.id,
                        flush=True
                    )

                # Capture payment only after the transaction commits.
                capture_success, capture_data = capture_tabby_payment(
                    locked_order,
                    locked_attempt.payment_id
                )

                if not capture_success:

                    print(
                        "TABBY CAPTURE FAILED:",
                        capture_data,
                        flush=True
                    )

                    return Response(
                        {
                            "error": "Tabby capture failed",
                            "details": capture_data
                        },
                        status=500
                    )

                print(
                    "TABBY CAPTURE SUCCESSFUL:",
                    capture_data,
                    flush=True
                )

                # Verify payment again after capture.
                verify_url = (
                    f"https://api.tabby.ai/api/v2/payments/"
                    f"{locked_attempt.payment_id}"
                )

                verify_response = requests.get(
                    verify_url,
                    headers=headers,
                    timeout=20
                )

                print(
                    "TABBY POST-CAPTURE VERIFY:",
                    verify_response.status_code,
                    flush=True
                )

                print(
                    "TABBY POST-CAPTURE RESPONSE:",
                    verify_response.text,
                    flush=True
                )

                if verify_response.status_code != 200:
                    return Response(
                        {
                            "error": "Unable to verify payment after capture"
                        },
                        status=500
                    )

                updated_payment = verify_response.json()

                updated_status = (
                    updated_payment.get("status", "").upper()
                )

                print(
                    "TABBY STATUS AFTER CAPTURE:",
                    updated_status,
                    flush=True
                )

                if updated_status == "CLOSED":

                    with transaction.atomic():

                        locked_order = Order.objects.select_for_update().get(
                            pk=order.pk
                        )

                        locked_attempt = PaymentAttempt.objects.select_for_update().get(
                            pk=payment_attempt.pk
                        )

                        if (
                            locked_order.stock_restored
                            or locked_order.payment_status == "failed"
                        ):
                            print(
                                f"WARNING: Tabby captured after order failure. "
                                f"Order: {locked_order.id}, Payment: {payment_id}",
                                flush=True
                            )

                            return Response(
                                {
                                    "status": "payment_reconciliation_required",
                                    "order_id": locked_order.id
                                },
                                status=200
                            )

                        if locked_order.payment_status == "paid":

                            locked_attempt.status = "completed"
                            locked_attempt.save(update_fields=["status"])

                            if locked_order.payment_id != payment_id:
                                print(
                                    f"WARNING: Another payment already paid Order "
                                    f"{locked_order.id}. Tabby Payment: {payment_id}, "
                                    f"Winning Payment: {locked_order.payment_id}",
                                    flush=True
                                )

                        else:

                            locked_order.payment_status = "paid"
                            locked_order.status = "processing"
                            locked_order.payment_id = payment_id

                            locked_order.save(
                                update_fields=[
                                    "payment_status",
                                    "status",
                                    "payment_id"
                                ]
                            )

                            locked_attempt.status = "completed"
                            locked_attempt.save(update_fields=["status"])

                            print(
                                "ORDER MARKED AS PAID:",
                                locked_order.id,
                                flush=True
                            )

                else:

                    print(
                        "PAYMENT NOT CLOSED AFTER CAPTURE:",
                        updated_status,
                        flush=True
                    )

                    return Response(
                        {
                            "status": "capture_pending",
                            "payment_status": updated_status
                        },
                        status=200
                    )


            # ==================================================
            # 8. Payment rejected / expired
            # ==================================================

            elif payment_status in ["REJECTED", "EXPIRED"]:

                attempt_status = (
                    "rejected"
                    if payment_status == "REJECTED"
                    else "expired"
                )

                with transaction.atomic():

                    locked_order = Order.objects.select_for_update().get(
                        pk=order.pk
                    )

                    locked_attempt = PaymentAttempt.objects.select_for_update().get(
                        pk=payment_attempt.pk
                    )

                    if locked_order.payment_status == "paid":
                        print(
                            f"Ignoring Tabby rejection for already-paid order "
                            f"{locked_order.id}",
                            flush=True
                        )

                    # Never downgrade a successful or authorized attempt.
                    elif locked_attempt.status in ["completed", "authorized"]:

                        print(
                            f"Tabby terminal status ignored for "
                            f"{locked_attempt.status} attempt: {payment_id}",
                            flush=True
                        )

                    else:

                        locked_attempt.status = attempt_status
                        locked_attempt.save(update_fields=["status"])

                        print(
                            f"TABBY PAYMENT {attempt_status.upper()}: "
                            f"Order {locked_order.id}",
                            flush=True
                        )

                        # Check whether another gateway payment is active.
                        another_active_attempt = (
                            locked_order.payment_attempts
                            .exclude(pk=locked_attempt.pk)
                            .filter(
                                status__in=[
                                    "pending",
                                    "authorized",
                                    "completed"
                                ]
                            )
                            .exists()
                        )

                        if another_active_attempt:

                            print(
                                f"Stock retained for order {locked_order.id}: "
                                "another payment attempt is active.",
                                flush=True
                            )

                        elif (
                            locked_order.payment_status != "paid"
                            and not locked_order.stock_restored
                        ):

                            restored = release_order_stock(
                                locked_order.id
                            )

                            print(
                                f"TABBY TERMINAL PAYMENT: "
                                f"Stock restoration result for order "
                                f"{locked_order.id}: {restored}",
                                flush=True
                            )

            # ==================================================
            # 10. Other status
            # ==================================================

            else:

                print(
                    "TABBY PAYMENT STATUS NOT HANDLED:",
                    payment_status,
                    flush=True
                )


            # ==================================================
            # 11. Webhook received
            # ==================================================

            return Response(
                {
                    "status": "received"
                },
                status=200
            )


        except Exception as e:

            print(
                "========== TABBY WEBHOOK ERROR ==========",
                flush=True
            )

            print(
                str(e),
                flush=True
            )

            traceback.print_exc()


            return Response(
                {
                    "error": str(e)
                },
                status=500
            )



@api_view(["POST"])
@permission_classes([AllowAny])
def forgot_password(request):
    email = request.data.get("email")

    if not email:
        return Response(
            {"error": "Email is required"},
            status=400
        )

    user = User.objects.filter(email=email).first()

    if not user:
        return Response(
            {"message": "If the email exists, a reset link has been sent"}
        )

    uid = urlsafe_base64_encode(
        force_bytes(user.pk)
    )

    token = default_token_generator.make_token(
        user
    )

    reset_link = (
        f"https://chronosgallery.com/reset-password/"
        f"{uid}/{token}/"
    )

    send_mail(
        subject="Reset Your Password",
        message=f"""
Click the link below to reset your password:

{reset_link}

If you did not request this, ignore this email.
""",
        from_email=settings.DEFAULT_FROM_EMAIL,
        recipient_list=[user.email],
        fail_silently=False,
    )

    return Response({
        "message": "Password reset link sent"
    })


@api_view(["POST"])
@permission_classes([AllowAny])
def reset_password(request):
    uid = request.data.get("uid")
    token = request.data.get("token")
    password = request.data.get("password")

    if not uid or not token or not password:
        return Response(
            {"error": "uid, token and password required"},
            status=400
        )

    try:
        user_id = urlsafe_base64_decode(
            uid
        ).decode()

        user = User.objects.get(
            pk=user_id
        )

    except Exception:
        return Response(
            {"error": "Invalid reset link"},
            status=400
        )

    if not default_token_generator.check_token(
        user,
        token
    ):
        return Response(
            {"error": "Invalid or expired token"},
            status=400
        )

    user.set_password(password)
    user.save()

    return Response({
        "message": "Password updated successfully"
    })


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def add_address(request):

    if request.data.get("is_default"):

        Address.objects.filter(
            user=request.user
        ).update(
            is_default=False
        )

    address = Address.objects.create(
        user=request.user,
        full_name=request.data.get("full_name"),
        phone=request.data.get("phone"),
        address_line_1=request.data.get("address_line_1"),
        address_line_2=request.data.get("address_line_2"),
        city=request.data.get("city"),
        state=request.data.get("state"),
        country=request.data.get("country"),
        postal_code=request.data.get("postal_code"),
        is_default=request.data.get(
            "is_default",
            False
        )
    )

    return Response({
        "message": "Address added",
        "id": address.id
    })

@api_view(["GET"])
@permission_classes([IsAuthenticated])
def view_addresses(request):

    addresses = Address.objects.filter(
        user=request.user
    )

    data = []

    for address in addresses:
        data.append({
            "id": address.id,
            "full_name": address.full_name,
            "phone": address.phone,
            "address_line_1": address.address_line_1,
            "address_line_2": address.address_line_2,
            "city": address.city,
            "state": address.state,
            "country": address.country,
            "postal_code": address.postal_code,
            "is_default": address.is_default
        })

    return Response(data)

@api_view(["PUT"])
@permission_classes([IsAuthenticated])
def update_address(request, address_id):

    address = Address.objects.get(
        id=address_id,
        user=request.user
    )

    if request.data.get("is_default"):

        Address.objects.filter(
            user=request.user
        ).exclude(
            id=address.id
        ).update(
            is_default=False
        )

    for field in [
        "full_name",
        "phone",
        "address_line_1",
        "address_line_2",
        "city",
        "state",
        "country",
        "postal_code"
    ]:
        if field in request.data:
            setattr(
                address,
                field,
                request.data[field]
            )

    if "is_default" in request.data:
        address.is_default = request.data["is_default"]

    address.save()

    return Response({
        "message": "Address updated"
    })


@api_view(["DELETE"])
@permission_classes([IsAuthenticated])
def delete_address(request, address_id):

    address = Address.objects.get(
        id=address_id,
        user=request.user
    )

    address.delete()

    return Response({
        "message": "Address deleted"
    })


from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from django.contrib.auth import get_user_model

User = get_user_model()

@api_view(["PUT"])
@permission_classes([IsAuthenticated])
def update_profile(request):

    user = request.user

    user.first_name = request.data.get("first_name", user.first_name)
    user.last_name = request.data.get("last_name", user.last_name)
    user.email = request.data.get("email", user.email)

    user.save()

    return Response({
        "success": True,
        "message": "Profile updated successfully."
    })



from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def view_profile(request):
    user = request.user

    return Response({
        "id": user.id,
        "first_name": user.first_name,
        "last_name": user.last_name,
        "email": user.email,
        "phone_number": getattr(user, "phone_number", None),
        "full_name": f"{user.first_name} {user.last_name}".strip(),
    })




from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from ChronasAdmin.models import ShippingPartner


# @api_view(["GET"])
# @permission_classes([AllowAny])
# def user_shipping_partners(request):

#     currency = request.GET.get("currency", "AED").upper()
#     partners = ShippingPartner.objects.filter(
#         availability="available"
#     ).order_by("name")

#     data = []

#     for partner in partners:
#         data.append({
#             "id": partner.id,
#             "name": partner.name,
#             "shipping_charge":convert_price(partner.shipping_charge, currency),
#             "estimated_delivery": partner.estimated_delivery,
#             "availability": partner.availability,
#         })

#     return Response(data)

@api_view(["GET"])
@permission_classes([AllowAny])
def user_shipping_partners(request):

    partners = ShippingPartner.objects.filter(
        availability="available"
    ).order_by("name")

    data = []

    for partner in partners:
        partner_data = {
            "id": partner.id,
            "name": partner.name,
            "estimated_delivery": partner.estimated_delivery,
            "availability": partner.availability,
        }

        # Keep static pricing for other shipping partners.
        # DHL pricing comes from the live DHL rates endpoint.
        if partner.name.strip().lower() != "dhl":
            currency = request.GET.get("currency", "AED").upper()
            partner_data["shipping_charge"] = convert_price(
                partner.shipping_charge, currency
            )

        data.append(partner_data)

    return Response(data)


from django.db import transaction
from django.db.models import F
from django.core.exceptions import ValidationError


def release_order_stock(order_id):

    with transaction.atomic():

        order = Order.objects.select_for_update().get(id=order_id)

        # Do not restore stock for paid orders
        if order.payment_status == "paid":
            print(f"Order {order.id} is already paid", flush=True)
            return False

        # Prevent duplicate restoration
        if order.stock_restored:
            print(f"Stock already restored for order {order.id}", flush=True)
            return False

        order_items = order.items.select_related(
            "product",
            "variant",
            "product_size"
        ).all()

        for item in order_items:

            if item.product is None:
                raise ValidationError(
                    f"Product missing for order item {item.id}"
                )

            # SIZE-PRICING PRODUCTS
            if (
                item.product.product_type == "variant"
                and item.product.has_size_pricing
            ):

                if item.product_size is None:
                    raise ValidationError(
                        f"ProductSize missing for order item {item.id}"
                    )

                updated = ProductSize.objects.filter(
                    id=item.product_size_id,
                    product_id=item.product_id
                ).update(
                    stock=F("stock") + item.quantity
                )

                if not updated:
                    raise ValidationError(
                        f"ProductSize not found for order item {item.id}"
                    )

            # GENERIC SKU VARIANT PRODUCTS
            elif item.product.product_type == "variant":

                if item.variant is None:
                    raise ValidationError(
                        f"Variant missing for order item {item.id}"
                    )

                updated = ProductVariant.objects.filter(
                    id=item.variant_id
                ).update(
                    stock=F("stock") + item.quantity
                )

                if not updated:
                    raise ValidationError(
                        f"Variant not found for order item {item.id}"
                    )

            # FINE ART / REGULAR PRODUCTS
            else:

                updated = Product.objects.filter(
                    id=item.product_id
                ).update(
                    stock=F("stock") + item.quantity
                )

                if not updated:
                    raise ValidationError(
                        f"Product not found for order item {item.id}"
                    )

        order.payment_status = "failed"
        order.stock_restored = True

        order.save(
            update_fields=["payment_status", "stock_restored"]
        )

        print(f"Stock restored for order {order.id}", flush=True)

        return True



from decimal import Decimal, ROUND_HALF_UP

from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from ChronasAdmin.services.dhl import DHLService
from ChronasAdmin.models import DHLShippingRateConfig

import logging
logger = logging.getLogger(__name__)


@api_view(["POST"])
@permission_classes([AllowAny])
def get_dhl_rates(request):
    print("DHL REQUEST CURRENCY:", request.data.get("currency"))

    try:
        # 1. Get cart
        cart = get_cart(request)

        items = CartItem.objects.select_related(
            "product",
            "variant",
            "size",
            "product_size",
            "frame",
            "material"
        ).filter(cart=cart)

        if not items.exists():
            return Response(
                {"error": "Cart is empty"},
                status=400
            )

        # 2. Get destination details
        destination = {
            "name": request.data.get("name"),
            "address_line_1": request.data.get("address_line_1"),
            "address_line_2": request.data.get("address_line_2", ""),
            "city": request.data.get("city"),
            "state": request.data.get("state", ""),
            "postal_code": request.data.get("postal_code"),
            "country": request.data.get("country"),
        }

        required_fields = [
            "name",
            "address_line_1",
            "city",
            "postal_code",
            "country"
        ]

        missing_fields = [
            field for field in required_fields
            if not destination.get(field)
        ]

        if missing_fields:
            return Response(
                {
                    "error": "Missing destination details",
                    "missing_fields": missing_fields
                },
                status=400
            )

        # 3. Get DHL rates
        dhl_service = DHLService()

        dhl_rates = dhl_service.get_shipping_rates(
            items=items,
            destination=destination
        )

        # 4. Get admin-configured markup
        config = DHLShippingRateConfig.get_config()

        markup_percentage = Decimal(
            str(config.markup_percentage)
        )
        selected_currency = (request.data.get("currency") or "AED").strip().upper()

        # 5. Apply markup to each DHL service
        final_rates = []

        for rate in dhl_rates:

            dhl_price = Decimal(str(rate["price"]))
            if dhl_price <= Decimal("0.00"):
                continue

            markup_amount = (
                dhl_price * markup_percentage / Decimal("100")
            )

            final_price = (
                dhl_price + markup_amount
            ).quantize(
                Decimal("0.01"),
                rounding=ROUND_HALF_UP
            )

            # final_rates.append({
            #     "service_code": rate["service_code"],
            #     "service_name": rate["service_name"],
            #     "shipping_charge": str(final_price),
            #     "currency": rate["currency"],
            # })
            converted_price = Decimal(
                str(convert_price(final_price, selected_currency))
            ).quantize(
                Decimal("0.01"),
                rounding=ROUND_HALF_UP
            )

            final_rates.append({
                "service_code": rate["service_code"],
                "service_name": rate["service_name"],
                "shipping_charge": str(converted_price),
                "currency": selected_currency,
            })
        # 6. Return customer-facing rates
        return Response({
            "shipping_partner": "DHL",
            "rates": final_rates
        })

    except ValueError as e:
        return Response(
            {"error": str(e)},
            status=400
        )

    except Exception:
        logger.exception("DHL rate retrieval failed")

        return Response(
            {"error": "Unable to retrieve DHL shipping rates"},
            status=502
        )




