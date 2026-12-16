from django.shortcuts import render
from django.contrib.auth.models import User
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods
from django.db.models import Q
import json
from django.http import HttpResponse
from datetime import datetime
import cloudinary.uploader
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework.decorators import api_view, permission_classes
from ChronasAdmin.models import Category, Brand, FineArtSize, Product, Order, Coupon, ProductImage, SubCategory, LocalDeliveryRequest
from ChronasAdmin.shipping.unified import create_unified_shipment
from ChronusUser.models import Cart, CartItem
from .models import ProductSize
from .permissions import (
    StoreManagerPermission,
    StoreManagerOrSuperAdmin,
    SuperAdminPermission,
    admin_access,
)
from ChronasAdmin.models import (
    Category,
    Brand,
    FineArtSize,
    Product,
    Order,
    Coupon,
    ProductImage,
    ProductColor,
    ProductColorImage,
    SubCategory,
)


@require_http_methods(["GET"])
@admin_access(SuperAdminPermission)
def view_users(request):
    users = User.objects.all()

    #  SEARCH
    search_query = request.GET.get("search")
    if search_query:
        users = users.filter(
            username__icontains=search_query
        ) | users.filter(
            email__icontains=search_query
        )

    #  FILTER BY ACTIVE STATUS
    is_active = request.GET.get("is_active")
    if is_active is not None:
        if is_active.lower() == "true":
            users = users.filter(is_active=True)
        elif is_active.lower() == "false":
            users = users.filter(is_active=False)

    #  FILTER BY STAFF
    is_staff = request.GET.get("is_staff")
    if is_staff is not None:
        if is_staff.lower() == "true":
            users = users.filter(is_staff=True)
        elif is_staff.lower() == "false":
            users = users.filter(is_staff=False)

    data = [
        {
            "id": user.id,
            "username": user.username,
            "email": user.email,
            "is_active": user.is_active,
            "is_staff": user.is_staff,
            "date_joined": user.date_joined,
        }
        for user in users
    ]

    return JsonResponse({
        "count": users.count(),
        "users": data
    }, status=200)

@csrf_exempt
@require_http_methods(["POST"])
@admin_access(StoreManagerOrSuperAdmin)
def add_category(request):
    try:
        name = request.POST.get("name")
        description = request.POST.get("description", "")
        image = request.FILES.get("image")
        subdescription = request.POST.get("subdescription")
        # priority (default 0)
        try:
            priority = int(request.POST.get("priority", 0))
        except ValueError:
            return JsonResponse({"error": "Priority must be a number"}, status=400)


        if not name:
            return JsonResponse({"error": "Category name is required"}, status=400)

        category = Category.objects.create(
            name=name,
            description=description,
            image=image,
            subdescription=subdescription,
            priority=priority
        )

        return JsonResponse({
            "id": category.id,
            "name": category.name,
            "description": category.description,
            "image": category.image.url if category.image else None,
            "created_at": category.created_at,
            "subdescription": category.subdescription,
            "priority": category.priority
        }, status=201)

    except Exception as e:
        return JsonResponse({"error": str(e)}, status=500)



from django.db.models import Count

@require_http_methods(["GET"])
@admin_access(StoreManagerOrSuperAdmin)
def view_categories(request):
    search = request.GET.get("search", "")

    categories = Category.objects.filter(
        Q(name__icontains=search)
    ).annotate(product_count=Count("product")).order_by("priority")

    data = [
        {
            "id": category.id,
            "name": category.name,
            "description": category.description,
            "image": category.image.url if category.image else None,
            "created_at": category.created_at,
            "product_count": category.product_count,
            "subdescription": category.subdescription,
            "priority":category.priority
        }
        for category in categories
    ]

    return JsonResponse({"categories": data}, status=200)

@csrf_exempt
@require_http_methods(["POST"])
@admin_access(StoreManagerOrSuperAdmin)
def update_category(request, category_id):
    try:
        category = Category.objects.get(id=category_id)

        name = request.POST.get("name")
        description = request.POST.get("description")
        subdescription = request.POST.get("subdescription")
        image = request.FILES.get("image")
        priority = request.POST.get("priority")

        if not name:
            return JsonResponse({"error": "Category name is required"}, status=400)

        category.name = name

        if description is not None:
            category.description = description

        if subdescription is not None:
            category.subdescription = subdescription

        if image:
            category.image = image

        # Update priority
        if priority is not None:
            try:
                category.priority = int(priority)
            except ValueError:
                return JsonResponse({"error": "Priority must be a number"}, status=400)

        category.save()

        return JsonResponse({
            "id": category.id,
            "name": category.name,
            "description": category.description,
            "subdescription": category.subdescription,
            "priority": category.priority,
            "image": category.image.url if category.image else None,
            "created_at": category.created_at
        })

    except Category.DoesNotExist:
        return JsonResponse({"error": "Category not found"}, status=404)

    except Exception as e:
        return JsonResponse({"error": str(e)}, status=500)
@csrf_exempt
@require_http_methods(["DELETE"])
@admin_access(StoreManagerOrSuperAdmin)
def delete_category(request, category_id):
    try:
        category = Category.objects.get(id=category_id)
        category.delete()

        return JsonResponse({"message": "Category deleted successfully"}, status=200)

    except Category.DoesNotExist:
        return JsonResponse({"error": "Category not found"}, status=404)


@csrf_exempt
@require_http_methods(["POST"])
@admin_access(StoreManagerOrSuperAdmin)
def add_brand(request):
    try:
        data = json.loads(request.body)
        name = data.get("name")
        if not name:
            return JsonResponse({"error": "Brand name is required"}, status=400)

        brand = Brand.objects.create(name=name)

        return JsonResponse({
            "id": brand.id,
            "name": brand.name,
            "created_at": brand.created_at
        }, status=201)

    except json.JSONDecodeError:
        return JsonResponse({"error": "Invalid JSON format"}, status=400)

    except Exception as e:
        return JsonResponse({"error": str(e)}, status=500)
    

@require_http_methods(["GET"])
@admin_access(StoreManagerOrSuperAdmin)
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



@csrf_exempt
@require_http_methods(["PUT"])
@admin_access(StoreManagerOrSuperAdmin)
def update_brand(request, brand_id):
    try:
        brand = Brand.objects.get(id=brand_id)
        data = json.loads(request.body)

        name = data.get("name")
        if not name:
            return JsonResponse({"error": "Brand name is required"}, status=400)

        brand.name = name
        brand.save()

        return JsonResponse({
            "id": brand.id,
            "name": brand.name,
            "created_at": brand.created_at
        })

    except Brand.DoesNotExist:
        return JsonResponse({"error": "Brand not found"}, status=404)

    except json.JSONDecodeError:
        return JsonResponse({"error": "Invalid JSON format"}, status=400)
    

@csrf_exempt
@require_http_methods(["DELETE"])
@admin_access(StoreManagerOrSuperAdmin)
def delete_brand(request, brand_id):
    try:
        brand = Brand.objects.get(id=brand_id)
        brand.delete()

        return JsonResponse({"message": "Brand deleted successfully"}, status=200)

    except Brand.DoesNotExist:
        return JsonResponse({"error": "Brand not found"}, status=404)


import json
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods
from django.db import transaction
from rest_framework.decorators import (
    api_view,
    permission_classes,
)




@api_view(["POST"])
@permission_classes([StoreManagerOrSuperAdmin])
@transaction.atomic
def add_products(request):
    try:
        data = request.POST

        # --------------------------------------------------
        # BASIC PRODUCT FIELDS
        # --------------------------------------------------

        name = data.get("name", "").strip()
        product_type = data.get("product_type")

        hs_code = data.get("hs_code", "").strip() or None
        inbound_hs_code = data.get("inbound_hs_code", "").strip() or None
        # DHL customs weights
        try:
            net_weight_raw = data.get("net_weight")
            gross_weight_raw = data.get("gross_weight")

            net_weight = (
                Decimal(str(net_weight_raw))
                if net_weight_raw not in [None, ""]
                else None
            )

            gross_weight = (
                Decimal(str(gross_weight_raw))
                if gross_weight_raw not in [None, ""]
                else None
            )

            for field_name, value in [
                ("net_weight", net_weight),
                ("gross_weight", gross_weight),
            ]:
                if value is not None and (
                    not value.is_finite() or value <= 0
                ):
                    raise ValueError(f"{field_name} must be greater than zero.")

            if (
                net_weight is not None
                and gross_weight is not None
                and net_weight >= gross_weight
            ):
                raise ValueError("Gross weight must be greater than net weight.")

        except (InvalidOperation, TypeError, ValueError) as exc:
            return JsonResponse({"error": str(exc)}, status=400)

        # DHL product identifiers
        merchant_product_id = data.get("merchant_product_id", "").strip() or None
        manufacturer_product_id = data.get("manufacturer_product_id", "").strip() or None
        standard_manufacturer_product_id = (
            data.get("standard_manufacturer_product_id", "").strip() or None
        )

        country_of_manufacture = (
            data.get("country_of_manufacture", "").strip().upper() or None
        )

        if country_of_manufacture and (
            len(country_of_manufacture) != 2
            or not country_of_manufacture.isalpha()
        ):
            return JsonResponse(
                {"error": "Country of manufacture must be a valid two-letter ISO country code."},
                status=400
            )

        has_size_pricing = (
            data.get("has_size_pricing", "false").lower()
            in ["true", "1"]
        )

        if not name:
            return JsonResponse(
                {"error": "Product name is required"},
                status=400
            )

        if product_type not in ["fine_art", "variant"]:
            return JsonResponse(
                {"error": "Invalid product type"},
                status=400
            )

        if has_size_pricing and product_type != "variant":
            return JsonResponse(
                {"error": "Size pricing is only supported for variant products."},
                status=400
            )

        # --------------------------------------------------
        # VALIDATE PRODUCT PRICE AND SUPPLIER COST
        # --------------------------------------------------

        try:
            price = Decimal(str(data.get("price")))

            supplier_cost_value = data.get("supplier_cost")

            supplier_cost = (
                Decimal(str(supplier_cost_value))
                if supplier_cost_value not in [None, ""]
                else None
            )

            if not price.is_finite() or price <= 0:
                raise InvalidOperation

            if supplier_cost is not None:
                if not supplier_cost.is_finite() or supplier_cost < 0:
                    raise InvalidOperation

        except (InvalidOperation, TypeError, ValueError):
            return JsonResponse(
                {"error": "Invalid product price or supplier cost."},
                status=400
            )

        # --------------------------------------------------
        # RELATED OBJECTS
        # --------------------------------------------------

        supplier = None
        supplier_id = data.get("supplier")

        if supplier_id:
            supplier = Supplier.objects.filter(id=supplier_id).first()

            if not supplier:
                return JsonResponse(
                    {"error": "Invalid supplier"},
                    status=400
                )

        category = None
        category_id = data.get("category")

        if category_id:
            category = Category.objects.filter(id=category_id).first()

            if not category:
                return JsonResponse(
                    {"error": "Invalid category"},
                    status=400
                )

        subcategory = None
        subcategory_id = data.get("subcategory")

        if subcategory_id:
            subcategory = SubCategory.objects.filter(
                id=subcategory_id
            ).first()

            if not subcategory:
                return JsonResponse(
                    {"error": "Invalid subcategory"},
                    status=400
                )

        brand = None
        brand_id = data.get("brand")

        if brand_id:
            brand = Brand.objects.filter(id=brand_id).first()

            if not brand:
                return JsonResponse(
                    {"error": "Invalid brand"},
                    status=400
                )

        # --------------------------------------------------
        # PARSE JSON FIELDS
        # --------------------------------------------------

        def parse_json_field(field_name, default):
            raw_value = data.get(field_name)

            if not raw_value:
                return default

            try:
                return json.loads(raw_value)
            except (json.JSONDecodeError, TypeError):
                raise ValueError(
                    f"Invalid {field_name} format."
                )

        try:
            specification = parse_json_field("specification", {})
            frame_ids = parse_json_field("frame_ids", [])
            material_ids = parse_json_field("material_ids", [])
            sizes = parse_json_field("sizes", [])
            colors = parse_json_field("colors", [])
            variants = parse_json_field("variants", [])

        except ValueError as exc:
            return JsonResponse(
                {"error": str(exc)},
                status=400
            )

        if not isinstance(specification, dict):
            return JsonResponse(
                {"error": "Specification must be an object."},
                status=400
            )

        if (
            not isinstance(frame_ids, list)
            or not isinstance(material_ids, list)
            or not isinstance(sizes, list)
            or not isinstance(colors, list)
            or not isinstance(variants, list)
        ):
            return JsonResponse(
                {"error": "Invalid product data format."},
                status=400
            )

        # --------------------------------------------------
        # VALIDATE FRAME AND MATERIAL IDS
        # --------------------------------------------------

        try:
            frame_ids = [int(value) for value in frame_ids]
            material_ids = [int(value) for value in material_ids]

            if len(frame_ids) != len(set(frame_ids)):
                raise ValueError

            if len(material_ids) != len(set(material_ids)):
                raise ValueError

        except (TypeError, ValueError):
            return JsonResponse(
                {"error": "Invalid frame or material IDs."},
                status=400
            )

        if frame_ids:
            valid_frame_ids = set(
                Frame.objects.filter(
                    id__in=frame_ids
                ).values_list("id", flat=True)
            )

            if valid_frame_ids != set(frame_ids):
                return JsonResponse(
                    {"error": "One or more frame IDs are invalid."},
                    status=400
                )

        if material_ids:
            valid_material_ids = set(
                Material.objects.filter(
                    id__in=material_ids
                ).values_list("id", flat=True)
            )

            if valid_material_ids != set(material_ids):
                return JsonResponse(
                    {"error": "One or more material IDs are invalid."},
                    status=400
                )

        # --------------------------------------------------
        # HELPER: VALIDATE SIZE ENTRY
        # --------------------------------------------------

        def validate_size_entry(item, color_name=None):
            if not isinstance(item, dict):
                return "Invalid size entry."

            size_name = str(item.get("size", "")).strip()

            if not size_name:
                return "Size name is required."

            try:
                size_price = Decimal(str(item.get("price")))
                size_stock = int(item.get("stock", 0))

                cost_value = item.get("supplier_cost")

                size_supplier_cost = (
                    Decimal(str(cost_value))
                    if cost_value not in [None, ""]
                    else None
                )

                if not size_price.is_finite() or size_price < 0:
                    raise InvalidOperation

                if size_stock < 0:
                    raise ValueError

                if size_supplier_cost is not None:
                    if (
                        not size_supplier_cost.is_finite()
                        or size_supplier_cost < 0
                    ):
                        raise InvalidOperation

            except (InvalidOperation, TypeError, ValueError):
                return f"Invalid price, stock or supplier cost for size {size_name}."

            return None

        # --------------------------------------------------
        # VALIDATE FINE ART PRODUCTS
        # --------------------------------------------------

        if product_type == "fine_art":

            seen_sizes = set()

            for item in sizes:
                if not isinstance(item, dict):
                    return JsonResponse(
                        {"error": "Invalid Fine Art size entry."},
                        status=400
                    )

                size_name = str(item.get("size", "")).strip()

                if not size_name:
                    return JsonResponse(
                        {"error": "Each Fine Art size must have a size name."},
                        status=400
                    )

                if size_name.casefold() in seen_sizes:
                    return JsonResponse(
                        {"error": f"Duplicate Fine Art size: {size_name}"},
                        status=400
                    )

                seen_sizes.add(size_name.casefold())

                try:
                    size_price = Decimal(str(item.get("price")))
                    size_stock = int(item.get("stock", 0))

                    if not size_price.is_finite() or size_price < 0:
                        raise InvalidOperation
                    if size_stock < 0:
                        raise ValueError

                except (InvalidOperation, TypeError, ValueError):
                    return JsonResponse(
                        {"error": "Invalid Fine Art size price or stock."},
                        status=400
                    )

            seen_colors = set()

            for color in colors:
                if not isinstance(color, dict):
                    return JsonResponse(
                        {"error": "Invalid Fine Art color entry."},
                        status=400
                    )

                color_name = str(
                    color.get("color_name", "")
                ).strip()

                if not color_name:
                    return JsonResponse(
                        {"error": "Each color must have a color name."},
                        status=400
                    )

                if color_name.casefold() in seen_colors:
                    return JsonResponse(
                        {"error": f"Duplicate color: {color_name}"},
                        status=400
                    )

                seen_colors.add(color_name.casefold())

        # --------------------------------------------------
        # VALIDATE SIZE-PRICED PRODUCTS
        # Supports:
        # 1. Size only
        # 2. Colour -> sizes
        # --------------------------------------------------

        if has_size_pricing:

            if colors:

                seen_colors = set()

                for color in colors:

                    if not isinstance(color, dict):
                        return JsonResponse(
                            {"error": "Invalid color entry."},
                            status=400
                        )

                    color_name = str(
                        color.get("color_name", "")
                    ).strip()

                    if not color_name:
                        return JsonResponse(
                            {"error": "Each color must have a color name."},
                            status=400
                        )

                    if color_name.casefold() in seen_colors:
                        return JsonResponse(
                            {"error": f"Duplicate color: {color_name}"},
                            status=400
                        )

                    seen_colors.add(color_name.casefold())

                    color_sizes = color.get("sizes", [])

                    if not isinstance(color_sizes, list) or not color_sizes:
                        return JsonResponse(
                            {
                                "error": f"Sizes are required for color {color_name}."
                            },
                            status=400
                        )

                    seen_sizes = set()

                    for item in color_sizes:

                        error = validate_size_entry(
                            item,
                            color_name
                        )

                        if error:
                            return JsonResponse(
                                {"error": error},
                                status=400
                            )

                        size_name = str(item["size"]).strip()

                        if size_name.casefold() in seen_sizes:
                            return JsonResponse(
                                {
                                    "error": (
                                        f"Duplicate size {size_name} "
                                        f"for color {color_name}."
                                    )
                                },
                                status=400
                            )

                        seen_sizes.add(size_name.casefold())

            else:

                if not sizes:
                    return JsonResponse(
                        {"error": "Sizes are required for this product."},
                        status=400
                    )

                seen_sizes = set()

                for item in sizes:

                    error = validate_size_entry(item)

                    if error:
                        return JsonResponse(
                            {"error": error},
                            status=400
                        )

                    size_name = str(item["size"]).strip()

                    if size_name.casefold() in seen_sizes:
                        return JsonResponse(
                            {"error": f"Duplicate size: {size_name}"},
                            status=400
                        )

                    seen_sizes.add(size_name.casefold())

        # --------------------------------------------------
        # VALIDATE GENERIC VARIANTS
        # --------------------------------------------------

        if product_type == "variant" and not has_size_pricing:

            if not variants:
                return JsonResponse(
                    {"error": "Variants are required."},
                    status=400
                )

            seen_skus = set()

            for variant in variants:

                if not isinstance(variant, dict):
                    return JsonResponse(
                        {"error": "Invalid variant entry."},
                        status=400
                    )

                sku = str(variant.get("sku", "")).strip()

                if not sku:
                    return JsonResponse(
                        {"error": "Each variant must have a SKU."},
                        status=400
                    )

                if (
                    sku in seen_skus
                    or ProductVariant.objects.filter(sku=sku).exists()
                ):
                    return JsonResponse(
                        {"error": f"SKU '{sku}' already exists."},
                        status=400
                    )

                seen_skus.add(sku)

                try:
                    variant_stock = int(variant.get("stock", 0))

                    if variant_stock < 0:
                        raise ValueError

                except (TypeError, ValueError):
                    return JsonResponse(
                        {"error": f"Invalid stock for SKU {sku}."},
                        status=400
                    )

                options = variant.get("options", [])

                if not isinstance(options, list):
                    return JsonResponse(
                        {"error": f"Options for SKU {sku} must be a list."},
                        status=400
                    )

                for option in options:

                    if not isinstance(option, dict):
                        return JsonResponse(
                            {"error": f"Invalid option for SKU {sku}."},
                            status=400
                        )

                    option_name = str(
                        option.get("option_name", "")
                    ).strip()

                    option_value = str(
                        option.get("option_value", "")
                    ).strip()

                    if not option_name or not option_value:
                        return JsonResponse(
                            {
                                "error": (
                                    f"Each option for SKU {sku} "
                                    "must have option_name and option_value."
                                )
                            },
                            status=400
                        )

        # --------------------------------------------------
        # VALIDATE PRODUCT STOCK
        # --------------------------------------------------

        product_stock = 0

        if product_type == "fine_art":

            try:
                product_stock = int(data.get("stock", 0))

                if product_stock < 0:
                    raise ValueError

            except (TypeError, ValueError):
                return JsonResponse(
                    {"error": "Invalid product stock."},
                    status=400
                )

        # --------------------------------------------------
        # CREATE PRODUCT
        # --------------------------------------------------

        product = Product.objects.create(
            supplier=supplier,
            product_type=product_type,
            has_size_pricing=has_size_pricing,
            name=name,
            category=category,
            subcategory=subcategory,
            brand=brand,
            price=price,
            description=data.get("description", ""),
            stock=product_stock,
            image=request.FILES.get("image"),
            is_featured=data.get("is_featured") in ["true", "True", "1"],
            is_best_seller=data.get("is_best_seller") in ["true", "True", "1"],
            specification=specification,
            is_published=data.get(
                "is_published", "true"
            ).lower() in ["true", "1"],
            supplier_cost=supplier_cost,
            weight=data.get("weight", 0.50),
            length=data.get("length", 10.00),
            width=data.get("width", 10.00),
            height=data.get("height", 10.00),
            hs_code=hs_code,
            inbound_hs_code=inbound_hs_code,
            country_of_manufacture=country_of_manufacture,
            net_weight=net_weight,
            gross_weight=gross_weight,
            merchant_product_id=merchant_product_id,
            manufacturer_product_id=manufacturer_product_id,
            standard_manufacturer_product_id=standard_manufacturer_product_id,
        )

        # --------------------------------------------------
        # FINE ART PRODUCT
        # --------------------------------------------------

        if product_type == "fine_art":

            product.frames.set(frame_ids)
            product.materials.set(material_ids)

            for item in sizes:
                FineArtSize.objects.create(
                    product=product,
                    size=item["size"].strip(),
                    price=Decimal(str(item["price"])),
                    stock=int(item.get("stock", 0))
                )

            for index, color in enumerate(colors):

                ProductColor.objects.create(
                    product=product,
                    color_name=color["color_name"].strip(),
                    image=request.FILES.get(f"color_image_{index}")
                )

            for img in request.FILES.getlist("images"):
                ProductImage.objects.create(
                    product=product,
                    image=img
                )

            color_data = [
                {
                    "id": color.id,
                    "color_name": color.color_name,
                    "image": color.image.url if color.image else None
                }
                for color in product.colors.all()
            ]

            return JsonResponse({
                "id": product.id,
                "hs_code": product.hs_code,
                "inbound_hs_code": product.inbound_hs_code,
                "country_of_manufacture": product.country_of_manufacture,
                "net_weight": str(product.net_weight) if product.net_weight is not None else None,
                "gross_weight": str(product.gross_weight) if product.gross_weight is not None else None,
                "merchant_product_id": product.merchant_product_id,
                "manufacturer_product_id": product.manufacturer_product_id,
                "standard_manufacturer_product_id": product.standard_manufacturer_product_id,
                "name": product.name,
                "category": product.category_id,
                "brand": product.brand_id,
                "price": str(product.price),
                "supplier": {
                    "id": supplier.id,
                    "name": supplier.name
                } if supplier else None,
                "subcategory": {
                    "id": product.subcategory.id,
                    "name": product.subcategory.name
                } if product.subcategory else None,
                "description": product.description,
                "stock": product.stock,
                "image": product.image.url if product.image else None,
                "specification": product.specification,
                "colors": color_data,
                "sizes": [
                    {
                        "id": size.id,
                        "size": size.size,
                        "price": str(size.price),
                        "stock": size.stock
                    }
                    for size in product.sizes.all()
                ],
                "created_at": product.created_at,
                "weight": str(product.weight),
                "length": str(product.length),
                "width": str(product.width),
                "height": str(product.height),
            }, status=201)

        # --------------------------------------------------
        # SIZE-PRICED PRODUCT
        # --------------------------------------------------

        if has_size_pricing:

            # ----------------------------------------------
            # COLOUR + SIZE PRODUCT
            # ----------------------------------------------

            if colors:

                for color_index, color_data in enumerate(colors):

                    primary_image = request.FILES.get(
                        f"color_image_{color_index}"
                    )

                    color = ProductColor.objects.create(
                        product=product,
                        color_name=color_data["color_name"].strip(),
                        image=primary_image
                    )

                    # Separate gallery for each colour

                    gallery_images = request.FILES.getlist(
                        f"color_images_{color_index}"
                    )

                    for image_order, img in enumerate(gallery_images):

                        ProductColorImage.objects.create(
                            color=color,
                            image=img,
                            order=image_order
                        )

                    # Create sizes belonging to this colour

                    for item in color_data["sizes"]:

                        size_cost = item.get("supplier_cost")

                        ProductSize.objects.create(
                            product=product,
                            color=color,
                            size=item["size"].strip(),
                            price=Decimal(str(item["price"])),
                            stock=int(item.get("stock", 0)),
                            supplier_cost=(
                                Decimal(str(size_cost))
                                if size_cost not in [None, ""]
                                else None
                            )
                        )

                return JsonResponse({
                    "message": "Colour and size product created successfully.",
                    "product_id": product.id,
                    "hs_code": product.hs_code,
                    "inbound_hs_code": product.inbound_hs_code,
                    "country_of_manufacture": product.country_of_manufacture,
                    "net_weight": str(product.net_weight) if product.net_weight is not None else None,
                    "gross_weight": str(product.gross_weight) if product.gross_weight is not None else None,
                    "merchant_product_id": product.merchant_product_id,
                    "manufacturer_product_id": product.manufacturer_product_id,
                    "standard_manufacturer_product_id": product.standard_manufacturer_product_id,
                    "has_size_pricing": True,
                    "colors": [
                        {
                            "id": color.id,
                            "color_name": color.color_name,
                            "image": (
                                color.image.url if color.image else None
                            ),
                            "images": [
                                image.image.url
                                for image in color.gallery.all()
                                if image.image
                            ],
                            "sizes": [
                                {
                                    "id": size.id,
                                    "size": size.size,
                                    "price": str(size.price),
                                    "stock": size.stock,
                                    "supplier_cost": (
                                        str(size.supplier_cost)
                                        if size.supplier_cost is not None
                                        else None
                                    )
                                }
                                for size in color.sizes.all()
                            ]
                        }
                        for color in product.colors.prefetch_related(
                            "gallery", "sizes"
                        )
                    ]
                }, status=201)

            # ----------------------------------------------
            # SIZE-ONLY PRODUCT
            # ----------------------------------------------

            for item in sizes:

                size_cost = item.get("supplier_cost")

                ProductSize.objects.create(
                    product=product,
                    color=None,
                    size=item["size"].strip(),
                    price=Decimal(str(item["price"])),
                    stock=int(item.get("stock", 0)),
                    supplier_cost=(
                        Decimal(str(size_cost))
                        if size_cost not in [None, ""]
                        else None
                    )
                )
                # Save gallery images for size-only products
                for img in request.FILES.getlist("images"):
                    ProductImage.objects.create(
                        product=product,
                        image=img
                    )

            return JsonResponse({
                "message": "Size-priced product created successfully.",
                "product_id": product.id,
                "hs_code": product.hs_code,
                "inbound_hs_code": product.inbound_hs_code,
                "country_of_manufacture": product.country_of_manufacture,
                "net_weight": str(product.net_weight) if product.net_weight is not None else None,
                "gross_weight": str(product.gross_weight) if product.gross_weight is not None else None,
                "merchant_product_id": product.merchant_product_id,
                "manufacturer_product_id": product.manufacturer_product_id,
                "standard_manufacturer_product_id": product.standard_manufacturer_product_id,
                "has_size_pricing": True,
                "image": product.image.url if product.image else None,
                "images": [
                    img.image.url
                    for img in product.gallery.all()
                    if img.image
                ],
                "sizes": [
                    {
                        "id": size.id,
                        "size": size.size,
                        "price": str(size.price),
                        "stock": size.stock,
                        "supplier_cost": (
                            str(size.supplier_cost)
                            if size.supplier_cost is not None
                            else None
                        )
                    }
                    for size in product.product_sizes.all()
                ]
            }, status=201)

        # --------------------------------------------------
        # GENERIC PRODUCT VARIANTS
        # --------------------------------------------------

        for index, variant_data in enumerate(variants):

            created_variant = ProductVariant.objects.create(
                product=product,
                sku=variant_data["sku"].strip(),
                stock=int(variant_data.get("stock", 0))
            )

            for option in variant_data.get("options", []):

                ProductVariantOption.objects.create(
                    variant=created_variant,
                    option_name=option["option_name"].strip(),
                    option_value=option["option_value"].strip()
                )

            variant_images = request.FILES.getlist(
                f"variant_images_{index}"
            )

            for image_order, img in enumerate(variant_images):

                ProductVariantImage.objects.create(
                    variant=created_variant,
                    image=img,
                    order=image_order
                )

        # --------------------------------------------------
        # GENERIC VARIANT RESPONSE
        # --------------------------------------------------

        variant_response = []

        for variant in product.variants.prefetch_related(
            "options", "images"
        ):

            variant_response.append({
                "id": variant.id,
                "sku": variant.sku,
                "stock": variant.stock,
                "is_active": variant.is_active,
                "options": [
                    {
                        "option_name": option.option_name,
                        "option_value": option.option_value
                    }
                    for option in variant.options.all()
                ],
                "images": [
                    image.image.url
                    for image in variant.images.all()
                    if image.image
                ]
            })

        return JsonResponse({
            "message": "Variant product created successfully.",
            "product_id": product.id,
            "hs_code": product.hs_code,
            "inbound_hs_code": product.inbound_hs_code,
            "country_of_manufacture": product.country_of_manufacture,
            "net_weight": str(product.net_weight) if product.net_weight is not None else None,
            "gross_weight": str(product.gross_weight) if product.gross_weight is not None else None,
            "merchant_product_id": product.merchant_product_id,
            "manufacturer_product_id": product.manufacturer_product_id,
            "standard_manufacturer_product_id": product.standard_manufacturer_product_id,
            "total_variants": len(variant_response),
            "variants": variant_response
        }, status=201)

    except Exception as exc:

        # Important: roll back the entire transaction if any
        # database or file operation fails after product creation.

        transaction.set_rollback(True)

        return JsonResponse({
            "error": "Something went wrong",
            "details": str(exc)
        }, status=500)



# Replace the existing view_products() and view_single_product() functions
# with the complete functions below. Keep your existing imports/decorators.

from django.db.models import Q
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods


@csrf_exempt
@require_http_methods(["GET"])
@admin_access(StoreManagerOrSuperAdmin)
def view_products(request):
    category = request.GET.get("category")
    subcategory = request.GET.get("subcategory")
    search = request.GET.get("search")
    min_price = request.GET.get("min_price")
    max_price = request.GET.get("max_price")
    low_stock = request.GET.get("low_stock")

    try:
        stock_threshold = int(request.GET.get("stock_threshold", 10))
        if stock_threshold < 0:
            raise ValueError
    except (TypeError, ValueError):
        return JsonResponse({"error": "Invalid stock_threshold"}, status=400)

    try:
        page = int(request.GET.get("page", 1))
        limit = int(request.GET.get("limit", 12))
        if page < 1 or limit < 1:
            raise ValueError
    except (TypeError, ValueError):
        return JsonResponse({"error": "Invalid pagination values"}, status=400)

    offset = (page - 1) * limit

    products = Product.objects.select_related(
        "category", "subcategory", "brand", "supplier"
    ).prefetch_related(
        "sizes",                       # Existing FineArtSize relation
        "colors__gallery",             # ProductColor and its images
        "product_sizes__color",        # Size-pricing rows
        "gallery",
        "frames",
        "materials",
        "variants__options",
        "variants__images",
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
            Q(name__icontains=search)
            | Q(brand__name__icontains=search)
            | Q(category__name__icontains=search)
            | Q(subcategory__name__icontains=search)
        )

    if low_stock and low_stock.lower() == "true":
        products = products.filter(
                    Q(
            product_type="fine_art",
            sizes__stock__lte=stock_threshold
        )
            | Q(product_type="variant", has_size_pricing=True,
                product_sizes__stock__lte=stock_threshold)
            | Q(product_type="variant", has_size_pricing=False,
                variants__stock__lte=stock_threshold)
        ).distinct()

    is_featured = request.GET.get("is_featured")
    if is_featured:
        products = products.filter(is_featured=is_featured.lower() == "true")

    is_best_seller = request.GET.get("is_best_seller")
    if is_best_seller:
        products = products.filter(is_best_seller=is_best_seller.lower() == "true")

    is_published = request.GET.get("is_published")
    if is_published:
        products = products.filter(is_published=is_published.lower() == "true")

    if min_price:
        products = products.filter(price__gte=min_price)
    if max_price:
        products = products.filter(price__lte=max_price)

    total_products = products.count()
    products = products[offset:offset + limit]

    data = []
    for product in products:
        has_size_pricing = bool(getattr(product, "has_size_pricing", False))
        variants = []

        if product.product_type == "variant" and not has_size_pricing:
            variants = [
                {
                    "id": variant.id,
                    "sku": variant.sku,
                    "stock": variant.stock,
                    "is_active": variant.is_active,
                    "options": [
                        {"option_name": option.option_name,
                         "option_value": option.option_value}
                        for option in variant.options.all()
                    ],
                    "images": [image.image.url for image in variant.images.all()
                               if image.image],
                }
                for variant in product.variants.all()
                if not (low_stock and low_stock.lower() == "true")
                or variant.stock <= stock_threshold
            ]

        # Preserve the existing Fine Art size response. Size-pricing products
        # expose ProductSize records separately to avoid mixing model types.
        fine_art_sizes = [
            {"id": size.id,"stock": size.stock,"size": size.size, "price": str(size.price)}
            for size in product.sizes.all()
        ]

        product_sizes = [
            {
                "id": size.id,
                "color_id": size.color_id,
                "color_name": size.color.color_name if size.color else None,
                "size": size.size,
                "price": str(size.price),
                "stock": size.stock,
                "supplier_cost": str(size.supplier_cost) if size.supplier_cost is not None else None,
            }
            for size in product.product_sizes.all()
        ] if product.product_type == "variant" and has_size_pricing else []

        colors = [
            {
                "id": color.id,
                "color_name": color.color_name,
                "image": color.image.url if color.image else None,
                "gallery": [
                    {"id": image.id, "image": image.image.url, "order": image.order}
                    for image in color.gallery.all() if image.image
                ],
                "sizes": [
                    {
                        "id": size.id,
                        "size": size.size,
                        "price": str(size.price),
                        "stock": size.stock,
                        "supplier_cost": str(size.supplier_cost) if size.supplier_cost is not None else None,
                    }
                    for size in color.sizes.all()
                ] if has_size_pricing else [],
            }
            for color in product.colors.all()
        ]

        if product.product_type == "fine_art":
            is_low_stock = any(
                size.stock <= stock_threshold
                for size in product.sizes.all()
            )
        elif has_size_pricing:
            is_low_stock = any(
                size.stock <= stock_threshold
                for size in product.product_sizes.all()
            )
        else:
            is_low_stock = any(
                variant.stock <= stock_threshold
                for variant in product.variants.all()
            )
        data.append({
            "id": product.id,
            "name": product.name,
            "product_type": product.product_type,
            "has_size_pricing": has_size_pricing,
            "category": {"id": product.category.id, "name": product.category.name} if product.category else None,
            "subcategory": {"id": product.subcategory.id, "name": product.subcategory.name} if product.subcategory else None,
            "brand": {"id": product.brand.id, "name": product.brand.name} if product.brand else None,
            "supplier": {"id": product.supplier.id, "name": product.supplier.name} if product.supplier else None,
            "price": str(product.price),
            "description": product.description,
            "stock": product.stock if product.product_type == "fine_art" else None,
            "image": product.image.url if product.image else None,
            "created_at": product.created_at,
            "is_featured": product.is_featured,
            "is_best_seller": product.is_best_seller,
            "specification": product.specification,
            "weight": str(product.weight),
            "length": str(product.length),
            "width": str(product.width),
            "height": str(product.height),
            "hs_code": product.hs_code,
            "inbound_hs_code": product.inbound_hs_code,
            "country_of_manufacture": product.country_of_manufacture,
            "net_weight": str(product.net_weight) if product.net_weight is not None else None,
            "gross_weight": str(product.gross_weight) if product.gross_weight is not None else None,
            "merchant_product_id": product.merchant_product_id,
            "manufacturer_product_id": product.manufacturer_product_id,
            "standard_manufacturer_product_id": product.standard_manufacturer_product_id,
            "sizes": fine_art_sizes,
            "product_sizes": product_sizes,
            "colors": colors,
            "gallery": [img.image.url for img in product.gallery.all() if img.image],
            "frames": [
                {"id": frame.id, "name": frame.name,
                 "extra_price": str(frame.extra_price) if hasattr(frame, "extra_price") else None}
                for frame in product.frames.all()
            ],
            "materials": [
                {"id": material.id, "name": material.name,
                 "extra_price": str(material.extra_price) if hasattr(material, "extra_price") else None}
                for material in product.materials.all()
            ],
            "variants": variants,
            "is_low_stock": is_low_stock,
            "is_published": product.is_published,
        })

    return JsonResponse({
        "page": page,
        "limit": limit,
        "total_products": total_products,
        "total_pages": (total_products + limit - 1) // limit,
        "products": data,
    }, status=200)



@csrf_exempt
@require_http_methods(["GET"])
@admin_access(StoreManagerOrSuperAdmin)
def view_single_product(request, product_id):
    try:
        product = Product.objects.select_related(
            "category", "subcategory", "brand", "supplier"
        ).prefetch_related(
            "sizes",
            "colors__gallery",
            "product_sizes__color",
            "gallery",
            "frames",
            "materials",
            "variants__options",
            "variants__images",
        ).get(id=product_id)

        has_size_pricing = bool(getattr(product, "has_size_pricing", False))
        variants = []
        if product.product_type == "variant" and not has_size_pricing:
            variants = [
                {
                    "id": variant.id,
                    "sku": variant.sku,
                    "stock": variant.stock,
                    "is_active": variant.is_active,
                    "options": [
                        {"id": option.id, "option_name": option.option_name,
                         "option_value": option.option_value}
                        for option in variant.options.all()
                    ],
                    "images": [
                        {"id": image.id, "image": image.image.url, "order": image.order}
                        for image in variant.images.all() if image.image
                    ],
                }
                for variant in product.variants.all()
            ]

        data = {
            "id": product.id,
            "name": product.name,
            "product_type": product.product_type,
            "has_size_pricing": has_size_pricing,
            "category": {"id": product.category.id, "name": product.category.name} if product.category else None,
            "subcategory": {"id": product.subcategory.id, "name": product.subcategory.name} if product.subcategory else None,
            "brand": {"id": product.brand.id, "name": product.brand.name} if product.brand else None,
            "supplier": {
                "id": product.supplier.id,
                "name": product.supplier.name,
                "email": product.supplier.email,
                "phone": product.supplier.phone,
                "wechat_id": product.supplier.wechat_id,
                "country": product.supplier.country,
                "address": product.supplier.address,
                "notes": product.supplier.notes,
            } if product.supplier else None,
            "price": str(product.price),
            "supplier_cost": str(product.supplier_cost) if product.supplier_cost is not None else None,
            "description": product.description,
            "specification": product.specification,
            "stock": product.stock if product.product_type == "fine_art" else None,
            "image": product.image.url if product.image else None,
            "created_at": product.created_at,
            "is_featured": product.is_featured,
            "is_best_seller": product.is_best_seller,
            "is_published": product.is_published,
            "weight": str(product.weight),
            "net_weight": str(product.net_weight) if product.net_weight is not None else None,
            "gross_weight": str(product.gross_weight) if product.gross_weight is not None else None,
            "merchant_product_id": product.merchant_product_id,
            "manufacturer_product_id": product.manufacturer_product_id,
            "standard_manufacturer_product_id": product.standard_manufacturer_product_id,
            "length": str(product.length),
            "width": str(product.width),
            "height": str(product.height),
            "hs_code": product.hs_code,
            "inbound_hs_code": product.inbound_hs_code,
            "country_of_manufacture": product.country_of_manufacture,
            # Existing Fine Art size records; kept unchanged.
            "sizes": [
                {
                    "id": size.id,
                    "size": size.size,
                    "price": str(size.price),
                    "stock": size.stock,
                }
                for size in product.sizes.all()
            ],
            # New size-pricing records, including size-only products.
            "product_sizes": [
                {
                    "id": size.id,
                    "color_id": size.color_id,
                    "color_name": size.color.color_name if size.color else None,
                    "size": size.size,
                    "price": str(size.price),
                    "stock": size.stock,
                    "supplier_cost": str(size.supplier_cost) if size.supplier_cost is not None else None,
                }
                for size in product.product_sizes.all()
            ] if product.product_type == "variant" and has_size_pricing else [],
            "colors": [
                {
                    "id": color.id,
                    "color_name": color.color_name,
                    "image": color.image.url if color.image else None,
                    "gallery": [
                        {"id": image.id, "image": image.image.url, "order": image.order}
                        for image in color.gallery.all() if image.image
                    ],
                    "sizes": [
                        {
                            "id": size.id,
                            "size": size.size,
                            "price": str(size.price),
                            "stock": size.stock,
                            "supplier_cost": str(size.supplier_cost) if size.supplier_cost is not None else None,
                        }
                        for size in color.sizes.all()
                    ] if has_size_pricing else [],
                }
                for color in product.colors.all()
            ],
            "gallery": [
                {"id": image.id, "image": image.image.url, "order": image.order}
                for image in product.gallery.all() if image.image
            ],
            "frames": [
                {"id": frame.id, "name": frame.name,
                 "image": frame.image.url if frame.image else None,
                 "extra_price": str(frame.extra_price)}
                for frame in product.frames.all()
            ],
            "materials": [
                {"id": material.id, "name": material.name,
                 "description": material.description,
                 "extra_price": str(material.extra_price)}
                for material in product.materials.all()
            ],
            "variants": variants,
        }
        return JsonResponse(data, status=200)

    except Product.DoesNotExist:
        return JsonResponse({"error": "Product not found"}, status=404)
    except Exception as e:
        return JsonResponse({"error": "Something went wrong", "details": str(e)}, status=500)


from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods
from ChronasAdmin.models import ProductColor
from django.http import JsonResponse
from django.db.models import Q



import json
from decimal import Decimal, InvalidOperation

from django.db import transaction
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods
import cloudinary.uploader



@csrf_exempt
@require_http_methods(["POST"])
@admin_access(StoreManagerOrSuperAdmin)
def update_product(request, product_id):

    def parse_json_field(field_name, default=None):
        raw = request.POST.get(field_name)

        if raw is None:
            return default

        try:
            return json.loads(raw)
        except (json.JSONDecodeError, TypeError):
            raise ValueError(f"Invalid {field_name} format.")

    def parse_decimal(value, field_name):
        if value is None or value == "":
            return None

        try:
            result = Decimal(str(value))
        except (InvalidOperation, TypeError, ValueError):
            raise ValueError(f"Invalid {field_name}.")

        if not result.is_finite():
            raise ValueError(f"Invalid {field_name}.")

        return result

    def parse_integer(value, field_name):
        try:
            result = int(value)
        except (TypeError, ValueError):
            raise ValueError(f"Invalid {field_name}.")

        if result < 0:
            raise ValueError(f"{field_name} cannot be negative.")

        return result

    def parse_boolean(value, field_name):
        if isinstance(value, bool):
            return value

        value = str(value).lower()

        if value in ("true", "1", "yes"):
            return True

        if value in ("false", "0", "no"):
            return False

        raise ValueError(f"Invalid {field_name}.")

    def validate_list(data, field_name):
        if not isinstance(data, list):
            raise ValueError(f"{field_name} must be a list.")

        return data

    def validate_object(item, field_name):
        if not isinstance(item, dict):
            raise ValueError(f"Invalid item in {field_name}.")

        return item

    def normalize_ids(ids, field_name):
        validate_list(ids, field_name)

        result = set()

        for item in ids:
            if not str(item).isdigit():
                raise ValueError(f"Invalid ID in {field_name}.")

            item = int(item)

            if item in result:
                raise ValueError(f"Duplicate ID in {field_name}.")

            result.add(item)

        return result

    def schedule_cloudinary_delete(public_id):
        if public_id:
            transaction.on_commit(
                lambda pid=public_id: cloudinary.uploader.destroy(pid)
            )

    def delete_cloudinary_file(image_field):
        if image_field:
            schedule_cloudinary_delete(image_field.public_id)

    def sync_image_records(
        queryset,
        keep_ids,
        new_files,
        create_callback
    ):
        """
        Keep explicitly retained images.
        Delete only removed images.
        Add newly uploaded images.
        """

        existing_images = list(queryset)
        existing_ids = {item.id for item in existing_images}

        invalid_ids = keep_ids - existing_ids

        if invalid_ids:
            raise ValueError(
                f"One or more image IDs do not belong to this record: "
                f"{sorted(invalid_ids)}"
            )

        for old_image in existing_images:

            if old_image.id not in keep_ids:
                delete_cloudinary_file(old_image.image)
                old_image.delete()

        # Normalize order of retained images.
        retained = list(
            queryset.filter(id__in=keep_ids).order_by("order", "id")
        )

        for index, image_obj in enumerate(retained):
            if image_obj.order != index:
                image_obj.order = index
                image_obj.save(update_fields=["order"])

        # Append newly uploaded images.
        start_order = len(retained)

        for index, uploaded_file in enumerate(new_files):
            create_callback(
                uploaded_file,
                start_order + index
            )

    try:

        with transaction.atomic():

            # --------------------------------------------------
            # GET PRODUCT
            # --------------------------------------------------

            try:
                product = Product.objects.select_for_update().get(
                    id=product_id
                )
            except Product.DoesNotExist:
                return JsonResponse(
                    {"error": "Product not found."},
                    status=404
                )

            # --------------------------------------------------
            # BASIC FIELDS
            # --------------------------------------------------

            name = request.POST.get("name")
            category_id = request.POST.get("category")
            subcategory_id = request.POST.get("subcategory")
            brand_id = request.POST.get("brand")
            supplier_id = request.POST.get("supplier")

            price_raw = request.POST.get("price")
            supplier_cost_raw = request.POST.get("supplier_cost")
            description = request.POST.get("description")
            specification_raw = request.POST.get("specification")
            stock_raw = request.POST.get("stock")

            weight_raw = request.POST.get("weight")
            length_raw = request.POST.get("length")
            net_weight_raw = request.POST.get("net_weight")
            gross_weight_raw = request.POST.get("gross_weight")

            merchant_product_id_raw = request.POST.get("merchant_product_id")
            manufacturer_product_id_raw = request.POST.get("manufacturer_product_id")
            standard_manufacturer_product_id_raw = request.POST.get(
                "standard_manufacturer_product_id"
            )
            width_raw = request.POST.get("width")
            height_raw = request.POST.get("height")
            hs_code_raw = request.POST.get("hs_code")
            inbound_hs_code_raw = request.POST.get("inbound_hs_code")

            inbound_hs_code = (
                inbound_hs_code_raw.strip() or None
                if inbound_hs_code_raw is not None
                else None
            )
            country_of_manufacture_raw = request.POST.get(
                "country_of_manufacture"
            )

            hs_code = (
                hs_code_raw.strip() or None
                if hs_code_raw is not None
                else None
            )

            country_of_manufacture = (
                country_of_manufacture_raw.strip().upper() or None
                if country_of_manufacture_raw is not None
                else None
            )

            if country_of_manufacture and (
                len(country_of_manufacture) != 2
                or not country_of_manufacture.isalpha()
            ):
                raise ValueError(
                    "Country of manufacture must be a valid two-letter ISO country code."
                )

            if name is not None:
                name = name.strip()

                if not name:
                    raise ValueError("Product name cannot be empty.")

            price = parse_decimal(price_raw, "price")
            supplier_cost = parse_decimal(
                supplier_cost_raw,
                "supplier_cost"
            )

            if price is not None and price <= 0:
                raise ValueError("Price must be greater than zero.")

            if supplier_cost is not None and supplier_cost < 0:
                raise ValueError("Supplier cost cannot be negative.")

            stock = (
                parse_integer(stock_raw, "stock")
                if stock_raw is not None else None
            )

            weight = parse_decimal(weight_raw, "weight")
            length = parse_decimal(length_raw, "length")
            width = parse_decimal(width_raw, "width")
            height = parse_decimal(height_raw, "height")

            net_weight = parse_decimal(net_weight_raw, "net_weight")
            gross_weight = parse_decimal(gross_weight_raw, "gross_weight")

            for field_name, value in [
                ("net_weight", net_weight),
                ("gross_weight", gross_weight),
            ]:
                if value is not None and value <= 0:
                    raise ValueError(f"{field_name} must be greater than zero.")

            # Validate against existing values too, when only one weight is updated.
            effective_net_weight = (
                net_weight if net_weight_raw is not None else product.net_weight
            )
            effective_gross_weight = (
                gross_weight if gross_weight_raw is not None else product.gross_weight
            )

            if (
                effective_net_weight is not None
                and effective_gross_weight is not None
                and effective_net_weight >= effective_gross_weight
            ):
                raise ValueError("Gross weight must be greater than net weight.")

            for field_name, value in [
                ("weight", weight),
                ("length", length),
                ("width", width),
                ("height", height)
            ]:
                if value is not None and value < 0:
                    raise ValueError(
                        f"{field_name} cannot be negative."
                    )

            # --------------------------------------------------
            # CATEGORY
            # --------------------------------------------------

            category = product.category

            if category_id is not None:
                if category_id == "":
                    raise ValueError("Category is required.")

                category = Category.objects.filter(
                    id=category_id
                ).first()

                if not category:
                    raise ValueError("Invalid category.")

            # --------------------------------------------------
            # SUBCATEGORY
            # --------------------------------------------------

            subcategory = product.subcategory

            if subcategory_id is not None:

                if subcategory_id == "":
                    subcategory = None

                else:
                    subcategory = SubCategory.objects.filter(
                        id=subcategory_id
                    ).first()

                    if not subcategory:
                        raise ValueError("Invalid subcategory.")

            # --------------------------------------------------
            # BRAND
            # --------------------------------------------------

            brand = product.brand

            if brand_id is not None:

                if brand_id == "":
                    brand = None

                else:
                    brand = Brand.objects.filter(
                        id=brand_id
                    ).first()

                    if not brand:
                        raise ValueError("Invalid brand.")

            # --------------------------------------------------
            # SUPPLIER
            # --------------------------------------------------

            supplier = product.supplier

            if supplier_id is not None:

                if supplier_id == "":
                    supplier = None

                else:
                    supplier = Supplier.objects.filter(
                        id=supplier_id
                    ).first()

                    if not supplier:
                        raise ValueError("Invalid supplier.")

            # --------------------------------------------------
            # SPECIFICATION
            # --------------------------------------------------

            specification = product.specification

            if specification_raw is not None:

                try:
                    specification = json.loads(specification_raw)
                except (json.JSONDecodeError, TypeError):
                    raise ValueError(
                        "Invalid specification format."
                    )

                if not isinstance(specification, dict):
                    raise ValueError(
                        "Specification must be an object."
                    )

            # --------------------------------------------------
            # FLAGS
            # --------------------------------------------------

            flags = {}

            for field_name in [
                "is_featured",
                "is_best_seller",
                "is_published"
            ]:
                raw = request.POST.get(field_name)

                flags[field_name] = (
                    parse_boolean(raw, field_name)
                    if raw is not None
                    else getattr(product, field_name)
                )

            # --------------------------------------------------
            # PRODUCT TYPE
            # --------------------------------------------------

            product_type = product.product_type

            if product_type not in ("fine_art", "variant"):
                raise ValueError("Invalid existing product type.")

            # --------------------------------------------------
            # FINE ART DATA VALIDATION
            # --------------------------------------------------

            sizes = None
            colors = None
            frame_ids = None
            material_ids = None

            if product_type == "fine_art":

                sizes = parse_json_field("sizes")
                colors = parse_json_field("colors")
                frame_ids = parse_json_field("frame_ids")
                material_ids = parse_json_field("material_ids")

                if sizes is not None:

                    validate_list(sizes, "sizes")

                    seen_sizes = set()

                    for item in sizes:

                        validate_object(item, "sizes")

                        size_name = str(item.get("size", "")).strip()

                        if not size_name:
                            raise ValueError(
                                "Each Fine Art size must have a size name."
                            )

                        size_key = size_name.casefold()

                        if size_key in seen_sizes:
                            raise ValueError(
                                f"Duplicate Fine Art size: {size_name}"
                            )

                        seen_sizes.add(size_key)

                        size_price = parse_decimal(
                            item.get("price"),
                            "size price"
                        )

                        if size_price is None or size_price < 0:
                            raise ValueError(
                                "Invalid Fine Art size price."
                            )
                        size_stock = (
                            parse_integer(item.get("stock"), "size stock")
                            if "stock" in item
                            else None
                        )

                if colors is not None:

                    validate_list(colors, "colors")

                    seen_colors = set()

                    for item in colors:

                        validate_object(item, "colors")

                        color_name = str(
                            item.get("color_name", "")
                        ).strip()

                        if not color_name:
                            raise ValueError(
                                "Each color must have a color name."
                            )

                        color_key = color_name.casefold()

                        if color_key in seen_colors:
                            raise ValueError(
                                f"Duplicate color: {color_name}"
                            )

                        seen_colors.add(color_key)

                if frame_ids is not None:

                    frame_ids = normalize_ids(
                        frame_ids,
                        "frame_ids"
                    )

                    if Frame.objects.filter(
                        id__in=frame_ids
                    ).count() != len(frame_ids):
                        raise ValueError("One or more frames are invalid.")

                if material_ids is not None:

                    material_ids = normalize_ids(
                        material_ids,
                        "material_ids"
                    )

                    if Material.objects.filter(
                        id__in=material_ids
                    ).count() != len(material_ids):
                        raise ValueError(
                            "One or more materials are invalid."
                        )

            # --------------------------------------------------
            # SIZE-PRICING VALIDATION
            # --------------------------------------------------

            stored_has_size_pricing = bool(
                getattr(product, "has_size_pricing", False)
            )

            convert_to_variants = parse_boolean(
                request.POST.get("convert_to_variants", "false"),
                "convert_to_variants"
            )

            if convert_to_variants:
                if product_type != "variant":
                    raise ValueError(
                        "Only variant products can be converted."
                    )

                if not stored_has_size_pricing:
                    raise ValueError(
                        "This product is already using the new variant structure."
                    )

            # During an explicit conversion, validate and process the
            # submitted variants instead of the legacy ProductSize data.
            has_size_pricing = (
                stored_has_size_pricing and not convert_to_variants
            )

            size_pricing_sizes = None
            size_pricing_colors = None

            if product_type == "variant" and has_size_pricing:
                size_pricing_sizes = parse_json_field("sizes")
                size_pricing_colors = parse_json_field("colors")

                def validate_product_size_entry(item, label="sizes"):
                    validate_object(item, label)
                    size_name = str(item.get("size", "")).strip()
                    if not size_name:
                        raise ValueError("Each size must have a size name.")

                    size_price = parse_decimal(item.get("price"), "size price")
                    if size_price is None or size_price < 0:
                        raise ValueError("Each size must have a price greater than zero.")

                    size_stock = parse_integer(item.get("stock", 0), "size stock")
                    raw_cost = item.get("supplier_cost")
                    size_cost = parse_decimal(raw_cost, "size supplier cost")
                    if size_cost is not None and size_cost < 0:
                        raise ValueError("Size supplier cost cannot be negative.")
                    return size_name, size_price, size_stock, size_cost


            
            if size_pricing_colors:
                validate_list(size_pricing_colors, "colors")
                seen_colors = set()

                for color_item in size_pricing_colors:
                    validate_object(color_item, "colors")

                    color_name = str(
                        color_item.get("color_name", "")
                    ).strip()

                    if not color_name:
                        raise ValueError("Each color must have a name.")

                    color_key = color_name.casefold()

                    if color_key in seen_colors:
                        raise ValueError(
                            f"Duplicate color '{color_name}'."
                        )

                    seen_colors.add(color_key)

                    color_sizes = color_item.get("sizes")

                    if color_sizes is None:
                        raise ValueError(
                            f"Sizes are required for color '{color_name}'."
                        )

                    validate_list(
                        color_sizes,
                        f"sizes for {color_name}"
                    )

                    if not color_sizes:
                        raise ValueError(
                            f"At least one size is required for color '{color_name}'."
                        )

                    seen_sizes = set()

                    for size_item in color_sizes:
                        size_name, _, _, _ = validate_product_size_entry(
                            size_item
                        )

                        size_key = size_name.casefold()

                        if size_key in seen_sizes:
                            raise ValueError(
                                f"Duplicate size '{size_name}' for color '{color_name}'."
                            )

                        seen_sizes.add(size_key)

            elif size_pricing_sizes is not None:
                validate_list(size_pricing_sizes, "sizes")

                if not size_pricing_sizes:
                    raise ValueError("At least one size is required.")

                seen_sizes = set()

                for size_item in size_pricing_sizes:
                    size_name, _, _, _ = validate_product_size_entry(
                        size_item
                    )

                    size_key = size_name.casefold()

                    if size_key in seen_sizes:
                        raise ValueError(
                            f"Duplicate size '{size_name}'."
                        )

                    seen_sizes.add(size_key)

            # --------------------------------------------------
            # VARIANT VALIDATION
            # --------------------------------------------------

            variants = None

            if product_type == "variant" and not has_size_pricing:

                variants_raw = request.POST.get("variants")

                if variants_raw is None:
                    raise ValueError(
                        "Variants are required for variant products."
                    )

                variants = parse_json_field("variants")

                validate_list(variants, "variants")

                if not variants:
                    raise ValueError(
                        "At least one variant is required."
                    )

                received_ids = set()
                received_skus = set()

                for variant in variants:

                    validate_object(variant, "variants")

                    variant_id = variant.get("id")
                    sku = str(variant.get("sku", "")).strip()

                    if not sku:
                        raise ValueError(
                            "Each variant must have a SKU."
                        )

                    if sku in received_skus:
                        raise ValueError(
                            f"Duplicate SKU '{sku}' in request."
                        )

                    received_skus.add(sku)

                    parse_integer(
                        variant.get("stock", 0),
                        "variant stock"
                    )

                    options = variant.get("options", [])
                    validate_list(options, "variant options")

                    for option in options:

                        validate_object(option, "variant options")

                        if not option.get("option_name"):
                            raise ValueError(
                                "Variant option name is required."
                            )

                        if not option.get("option_value"):
                            raise ValueError(
                                "Variant option value is required."
                            )

                    if variant_id:

                        if not str(variant_id).isdigit():
                            raise ValueError("Invalid variant ID.")

                        variant_id = int(variant_id)

                        if variant_id in received_ids:
                            raise ValueError(
                                "Duplicate variant ID in request."
                            )

                        received_ids.add(variant_id)

                        if not ProductVariant.objects.filter(
                            id=variant_id,
                            product=product
                        ).exists():
                            raise ValueError(
                                f"Variant {variant_id} does not belong "
                                "to this product."
                            )

                    sku_query = ProductVariant.objects.filter(sku=sku)

                    if variant_id:
                        sku_query = sku_query.exclude(id=variant_id)

                    if sku_query.exists():
                        raise ValueError(
                            f"SKU '{sku}' already exists."
                        )

            # --------------------------------------------------
            # UPDATE PRODUCT FIELDS
            # --------------------------------------------------

            if name is not None:
                product.name = name

            product.category = category
            product.subcategory = subcategory
            product.brand = brand
            product.supplier = supplier
            if hs_code_raw is not None:
                product.hs_code = hs_code

            if inbound_hs_code_raw is not None:
                product.inbound_hs_code = inbound_hs_code

            if country_of_manufacture_raw is not None:
                product.country_of_manufacture = country_of_manufacture

            if price is not None:
                product.price = price

            if description is not None:
                product.description = description

            if specification_raw is not None:
                product.specification = specification

            if supplier_cost_raw is not None:
                product.supplier_cost = supplier_cost

            for field_name, value in flags.items():
                setattr(product, field_name, value)

            for field_name, value in [
                ("weight", weight),
                ("length", length),
                ("width", width),
                ("height", height)
            ]:
                if value is not None:
                    setattr(product, field_name, value)
            # DHL customs weights
            if net_weight_raw is not None:
                product.net_weight = net_weight

            if gross_weight_raw is not None:
                product.gross_weight = gross_weight

                # DHL product identifiers
            if merchant_product_id_raw is not None:
                product.merchant_product_id = merchant_product_id_raw.strip() or None

            if manufacturer_product_id_raw is not None:
                product.manufacturer_product_id = (
                    manufacturer_product_id_raw.strip() or None
                )

            if standard_manufacturer_product_id_raw is not None:
                product.standard_manufacturer_product_id = (
                    standard_manufacturer_product_id_raw.strip() or None
                )

            if stock is not None and product_type == "fine_art":
                product.stock = stock

            if convert_to_variants:
                product.has_size_pricing = False

            # --------------------------------------------------
            # MAIN IMAGE
            # --------------------------------------------------

            old_main_image_id = None

            main_image = request.FILES.get("image")

            if main_image:

                if product.image:
                    old_main_image_id = product.image.public_id

                product.image = main_image

            elif request.POST.get("remove_main_image") == "true":

                if product.image:
                    old_main_image_id = product.image.public_id

                product.image = None

            product.save()

            # --------------------------------------------------
            # FINE ART UPDATE
            # --------------------------------------------------

            if product_type == "fine_art":

                # FRAMES

                if frame_ids is not None:
                    product.frames.set(frame_ids)

                # MATERIALS

                if material_ids is not None:
                    product.materials.set(material_ids)

                # SIZES: ID-BASED SYNCHRONIZATION

                if sizes is not None:

                    existing_sizes = {
                        item.id: item
                        for item in product.sizes.all()
                    }

                    received_size_ids = set()

                    for item in sizes:

                        size_id = item.get("id")

                        if size_id:

                            if not str(size_id).isdigit():
                                raise ValueError("Invalid size ID.")

                            size_id = int(size_id)

                            if size_id not in existing_sizes:
                                raise ValueError(
                                    f"Size {size_id} does not belong "
                                    "to this product."
                                )

                            size_obj = existing_sizes[size_id]

                            size_obj.size = item["size"].strip()
                            size_obj.price = parse_decimal(
                                item["price"],
                                "size price"
                            )
                            if "stock" in item:
                                size_obj.stock = parse_integer(
                                    item.get("stock"),
                                    "size stock"
                                )

                            size_obj.save()

                            received_size_ids.add(size_id)

                        else:

                            new_size = FineArtSize.objects.create(
                                product=product,
                                size=item["size"].strip(),
                                price=parse_decimal(
                                    item["price"],
                                    "size price"
                                ),
                                stock=parse_integer(item.get("stock", 0), "size stock")
                            )

                            received_size_ids.add(new_size.id)

                    # Delete only sizes omitted from the submitted list.

                    for size_id, size_obj in existing_sizes.items():

                        if size_id not in received_size_ids:
                            size_obj.delete()

                # COLORS: ID-BASED SYNCHRONIZATION

                if colors is not None:

                    existing_colors = {
                        item.id: item
                        for item in product.colors.all()
                    }

                    received_color_ids = set()

                    for index, item in enumerate(colors):

                        color_id = item.get("id")

                        color_image = request.FILES.get(
                            f"color_image_{index}"
                        )

                        if color_id:

                            if not str(color_id).isdigit():
                                raise ValueError("Invalid color ID.")

                            color_id = int(color_id)

                            if color_id not in existing_colors:
                                raise ValueError(
                                    f"Color {color_id} does not belong "
                                    "to this product."
                                )

                            color_obj = existing_colors[color_id]

                            color_obj.color_name = item["color_name"].strip()

                            if color_image:

                                if color_obj.image:
                                    delete_cloudinary_file(
                                        color_obj.image
                                    )

                                color_obj.image = color_image

                            elif item.get("remove_image") is True:

                                if color_obj.image:
                                    delete_cloudinary_file(
                                        color_obj.image
                                    )

                                color_obj.image = None

                            color_obj.save()

                            received_color_ids.add(color_id)

                        else:

                            color_obj = ProductColor.objects.create(
                                product=product,
                                color_name=item["color_name"].strip(),
                                image=color_image
                            )

                            received_color_ids.add(color_obj.id)

                    # Delete removed colors and their images.

                    for color_id, color_obj in existing_colors.items():

                        if color_id not in received_color_ids:

                            delete_cloudinary_file(color_obj.image)
                            color_obj.delete()

                # GALLERY IMAGES

                gallery_ids_raw = request.POST.get(
                    "existing_gallery_image_ids"
                )

                new_gallery_images = request.FILES.getlist("images")

                if gallery_ids_raw is not None or new_gallery_images:

                    gallery_ids = (
                        parse_json_field(
                            "existing_gallery_image_ids",
                            []
                        )
                        if gallery_ids_raw is not None
                        else {
                            item.id
                            for item in product.gallery.all()
                        }
                    )

                    gallery_ids = normalize_ids(
                        gallery_ids,
                        "existing_gallery_image_ids"
                    )

                    sync_image_records(
                        product.gallery.all(),
                        gallery_ids,
                        new_gallery_images,
                        lambda img, order: ProductImage.objects.create(
                            product=product,
                            image=img,
                            order=order
                        )
                    )

            # --------------------------------------------------
            # SIZE-PRICING UPDATE
            # --------------------------------------------------

            elif product_type == "variant" and has_size_pricing:

                def ensure_size_not_in_cart(size_obj):
                    # Do not remove a size that is still referenced by an active cart.
                    if CartItem.objects.filter(product_size_id=size_obj.id).exists():
                        raise ValueError(
                            f"Cannot remove size '{size_obj.size}' because it is present in a customer cart."
                        )

                def sync_size_rows(size_list, color_obj=None):
                    if color_obj is not None:
                        queryset = ProductSize.objects.filter(
                            product=product, color=color_obj
                        )
                    else:
                        queryset = ProductSize.objects.filter(
                            product=product, color__isnull=True
                        )

                    existing = {obj.id: obj for obj in queryset}
                    received = set()
                    seen_names = set()

                    for size_item in size_list:
                        size_name, size_price, size_stock, size_cost = validate_product_size_entry(size_item)
                        name_key = size_name.casefold()
                        if name_key in seen_names:
                            raise ValueError(f"Duplicate size '{size_name}'.")
                        seen_names.add(name_key)

                        size_id = size_item.get("id")
                        if size_id not in (None, ""):
                            if not str(size_id).isdigit():
                                raise ValueError("Invalid product size ID.")
                            size_id = int(size_id)
                            if size_id not in existing:
                                raise ValueError(
                                    f"Size {size_id} does not belong to this product/color."
                                )
                            size_obj = existing[size_id]
                            size_obj.size = size_name
                            size_obj.price = size_price
                            size_obj.stock = size_stock
                            size_obj.supplier_cost = size_cost
                            size_obj.save()
                        else:
                            size_obj = ProductSize.objects.create(
                                product=product,
                                color=color_obj,
                                size=size_name,
                                price=size_price,
                                stock=size_stock,
                                supplier_cost=size_cost,
                            )
                        received.add(size_obj.id)

                    for old_id, old_obj in existing.items():
                        if old_id not in received:
                            ensure_size_not_in_cart(old_obj)
                            # OrderItem.product_size uses SET_NULL and snapshots retain history.
                            old_obj.delete()

                if size_pricing_colors:
                    # Color + size mode.
                    # Do not silently convert a size-only product to color mode.
                    if product.product_sizes.filter(color__isnull=True).exists():
                        raise ValueError(
                            "This product currently has size-only pricing. "
                            "Convert its pricing mode explicitly before editing colors."
                        )

                    existing_colors = {
                        obj.id: obj for obj in product.colors.all()
                    }
                    received_color_ids = set()

                    for index, color_item in enumerate(size_pricing_colors):
                        color_name = str(
                            color_item.get("color_name", "")
                        ).strip()

                        color_id = color_item.get("id")
                        color_image = request.FILES.get(
                            f"color_image_{index}"
                        )

                        if color_id not in (None, ""):
                            if not str(color_id).isdigit():
                                raise ValueError("Invalid color ID.")

                            color_id = int(color_id)

                            if color_id not in existing_colors:
                                raise ValueError(
                                    f"Color {color_id} does not belong to this product."
                                )

                            color_obj = existing_colors[color_id]
                            color_obj.color_name = color_name

                            if color_image:
                                delete_cloudinary_file(color_obj.image)
                                color_obj.image = color_image
                            elif color_item.get("remove_image") is True:
                                delete_cloudinary_file(color_obj.image)
                                color_obj.image = None

                            color_obj.save()

                        else:
                            color_obj = ProductColor.objects.create(
                                product=product,
                                color_name=color_name,
                                image=color_image,
                            )

                        received_color_ids.add(color_obj.id)

                        sync_size_rows(
                            color_item["sizes"],
                            color_obj=color_obj
                        )

                        # If gallery IDs are omitted, retain existing images.
                        gallery_ids_raw = color_item.get(
                            "existing_gallery_image_ids"
                        )

                        if gallery_ids_raw is None:
                            keep_gallery_ids = {
                                img.id for img in color_obj.gallery.all()
                            }
                        else:
                            keep_gallery_ids = normalize_ids(
                                gallery_ids_raw,
                                "existing_gallery_image_ids"
                            )

                        new_color_images = request.FILES.getlist(
                            f"color_images_{index}"
                        )

                        sync_image_records(
                            color_obj.gallery.all(),
                            keep_gallery_ids,
                            new_color_images,
                            lambda img, order, c=color_obj:
                                ProductColorImage.objects.create(
                                    color=c,
                                    image=img,
                                    order=order
                                ),
                        )

                    # Remove colors omitted from the submitted list.
                    for old_color_id, old_color in existing_colors.items():
                        if old_color_id not in received_color_ids:
                            old_sizes = list(old_color.sizes.all())

                            for old_size in old_sizes:
                                ensure_size_not_in_cart(old_size)

                            for gallery_image in old_color.gallery.all():
                                delete_cloudinary_file(gallery_image.image)

                            delete_cloudinary_file(old_color.image)

                            # ProductSize.color may use PROTECT; delete sizes first.
                            old_color.sizes.all().delete()
                            old_color.delete()

                elif size_pricing_sizes is not None:
                    # Size-only mode. An empty colors=[] payload is expected
                    # from the frontend and must not trigger color-mode validation.
                    if not size_pricing_sizes:
                        raise ValueError("At least one size is required.")

                    # Do not silently erase existing color-based data.
                    if (
                        product.colors.exists()
                        or product.product_sizes.filter(
                            color__isnull=False
                        ).exists()
                    ):
                        raise ValueError(
                            "This product currently has color-based pricing. "
                            "Submit the colors payload to update it."
                        )

                    sync_size_rows(
                        size_pricing_sizes,
                        color_obj=None
                    )

                # If both sizes and colors are omitted, leave pricing unchanged.
                    # --------------------------------------------------
                    # SIZE-ONLY PRODUCT GALLERY IMAGES
                    # --------------------------------------------------

                    gallery_ids_raw = request.POST.get(
                        "existing_gallery_image_ids"
                    )

                    new_gallery_images = request.FILES.getlist("images")

                    if gallery_ids_raw is not None or new_gallery_images:

                        gallery_ids = (
                            parse_json_field(
                                "existing_gallery_image_ids",
                                []
                            )
                            if gallery_ids_raw is not None
                            else {
                                item.id
                                for item in product.gallery.all()
                            }
                        )

                        gallery_ids = normalize_ids(
                            gallery_ids,
                            "existing_gallery_image_ids"
                        )

                        sync_image_records(
                            product.gallery.all(),
                            gallery_ids,
                            new_gallery_images,
                            lambda img, order: ProductImage.objects.create(
                                product=product,
                                image=img,
                                order=order
                            )
                        )

            # --------------------------------------------------
            # VARIANT UPDATE
            # --------------------------------------------------

            elif product_type == "variant":

                # Before converting, do not invalidate any customer's
                # active cart selection that still points to a legacy size.
                if convert_to_variants:
                    legacy_sizes = ProductSize.objects.filter(
                        product=product
                    )

                    if CartItem.objects.filter(
                        product_size__in=legacy_sizes
                    ).exists():
                        raise ValueError(
                            "This product has sizes selected in customer carts. "
                            "Clear or update those cart items before converting."
                        )

                existing_variants = {
                    item.id: item
                    for item in product.variants.all()
                }

                received_variant_ids = set()

                for index, variant in enumerate(variants):

                    variant_id = variant.get("id")

                    sku = str(variant.get("sku", "")).strip()

                    variant_stock = parse_integer(
                        variant.get("stock", 0),
                        "variant stock"
                    )

                    options = variant.get("options", [])

                    # UPDATE OR CREATE VARIANT

                    if variant_id:

                        product_variant = existing_variants[
                            int(variant_id)
                        ]

                        product_variant.sku = sku
                        product_variant.stock = variant_stock
                        product_variant.save()

                    else:

                        product_variant = ProductVariant.objects.create(
                            product=product,
                            sku=sku,
                            stock=variant_stock
                        )

                    received_variant_ids.add(product_variant.id)

                    # UPDATE OPTIONS

                    # Preserve existing behavior: options are synchronized
                    # as a complete submitted list.

                    product_variant.options.all().delete()

                    for option in options:

                        ProductVariantOption.objects.create(
                            variant=product_variant,
                            option_name=option["option_name"],
                            option_value=option["option_value"]
                        )

                    # --------------------------------------------------
                    # VARIANT IMAGES: ID-BASED SYNCHRONIZATION
                    # --------------------------------------------------

                    existing_image_ids_raw = variant.get(
                        "existing_image_ids"
                    )

                    if existing_image_ids_raw is None:

                        # Backward compatibility:
                        # If the frontend does not send image IDs,
                        # retain all existing images.

                        keep_image_ids = {
                            image_obj.id
                            for image_obj in product_variant.images.all()
                        }

                    else:

                        keep_image_ids = normalize_ids(
                            existing_image_ids_raw,
                            "existing_image_ids"
                        )

                    new_variant_images = request.FILES.getlist(
                        f"variant_images_{index}"
                    )

                    sync_image_records(
                        product_variant.images.all(),
                        keep_image_ids,
                        new_variant_images,
                        lambda img, order, pv=product_variant:
                            ProductVariantImage.objects.create(
                                variant=pv,
                                image=img,
                                order=order
                            )
                    )

                # --------------------------------------------------
                # DELETE REMOVED VARIANTS
                # --------------------------------------------------

                for variant_id, removed_variant in existing_variants.items():

                    if variant_id not in received_variant_ids:

                        for image_obj in removed_variant.images.all():
                            delete_cloudinary_file(image_obj.image)

                        removed_variant.delete()

                # Remove legacy ProductSize rows only after the new variants
                # have been validated and saved successfully. Keep ProductColor
                # records and their images untouched for safety.
                if convert_to_variants:
                    ProductSize.objects.filter(product=product).delete()

            # --------------------------------------------------
            # DELETE OLD MAIN IMAGE AFTER COMMIT
            # --------------------------------------------------

            if old_main_image_id:
                schedule_cloudinary_delete(old_main_image_id)

            # --------------------------------------------------
            # SUCCESS RESPONSE
            # --------------------------------------------------

            return JsonResponse(
                {
                    "message": "Product updated successfully.",
                    "id": product.id,
                    "hs_code": product.hs_code,
                    "inbound_hs_code": product.inbound_hs_code,
                    "country_of_manufacture": product.country_of_manufacture,
                    "net_weight": str(product.net_weight) if product.net_weight is not None else None,
                    "gross_weight": str(product.gross_weight) if product.gross_weight is not None else None,
                    "merchant_product_id": product.merchant_product_id,
                    "manufacturer_product_id": product.manufacturer_product_id,
                    "standard_manufacturer_product_id": product.standard_manufacturer_product_id,
                    "product_type": product.product_type,
                    "has_size_pricing": product.has_size_pricing,
                    "converted_to_variants": convert_to_variants,
                    "supplier": {
                        "id": product.supplier.id,
                        "name": product.supplier.name
                    } if product.supplier else None,
                    "specification": product.specification
                },
                status=200
            )

    except ValueError as e:

        return JsonResponse(
            {"error": str(e)},
            status=400
        )

    except (InvalidOperation, TypeError, OverflowError):

        return JsonResponse(
            {"error": "Invalid data provided."},
            status=400
        )

    except Exception:

        import logging

        logger = logging.getLogger(__name__)

        logger.exception(
            "Product update failed for product %s",
            product_id
        )

        return JsonResponse(
            {
                "error": (
                    "Product update failed. "
                    "Please check the server logs."
                )
            },
            status=500
        )






    
@csrf_exempt
@require_http_methods(["DELETE"])
@admin_access(StoreManagerOrSuperAdmin)
def delete_product(request, product_id):
    try:
        product = Product.objects.get(id=product_id)

        # ------------------------
        # DELETE MAIN IMAGE
        # ------------------------
        if product.image and getattr(product.image, "public_id", None):
            cloudinary.uploader.destroy(product.image.public_id)

        # ------------------------
        # DELETE GALLERY IMAGES
        # ------------------------
        for img in product.gallery.all():
            if img.image and getattr(img.image, "public_id", None):
                cloudinary.uploader.destroy(img.image.public_id)

        # ------------------------
        # DELETE COLOR IMAGES
        # ------------------------
        for color in product.colors.all():
            if color.image and getattr(color.image, "public_id", None):
                cloudinary.uploader.destroy(color.image.public_id)

        # ------------------------
        # DELETE VARIANT IMAGES
        # ------------------------
        for variant in product.variants.all():
            for image in variant.images.all():
                if image.image and getattr(image.image, "public_id", None):
                    cloudinary.uploader.destroy(image.image.public_id)

        # ------------------------
        # DELETE PRODUCT
        # ------------------------
        product.delete()

        return JsonResponse(
            {"message": "Product deleted successfully"},
            status=200
        )

    except Product.DoesNotExist:
        return JsonResponse(
            {"error": "Product not found"},
            status=404
        )

    except Exception as e:
        return JsonResponse(
            {
                "error": "Something went wrong",
                "details": str(e)
            },
            status=500
        )


@require_http_methods(["GET"])
@admin_access(StoreManagerOrSuperAdmin)
def view_orders(request):

    orders = (
        Order.objects
        .prefetch_related(
            "items__product__supplier",
            "items__product_size",
            "items__product_size__color",
        )
        .all()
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

            items.append({
                "product_name": (
                    item.product.name
                    if item.product else "Product unavailable"
                ),

                "supplier": (
                    item.product.supplier.name
                    if item.product and item.product.supplier
                    else None
                ),

                "quantity": item.quantity,
                "price": str(item.price),

                # New size-pricing details
                "product_size_id": (
                    product_size.id if product_size else None
                ),
                "size": (
                    product_size.size if product_size else None
                ),
                "color_id": color.id if color else None,
                "color_name": color.color_name if color else None,
            })

        data.append({
            "id": order.id,
            "user": order.user.username if order.user else "Guest",
            "email": order.email,
            "phone": order.phone,
            "status": order.status,
            "tracking_link": order.tracking_link,
            "shipped_at": order.shipped_at,
            "total_amount": str(order.total_amount),
            "created_at": order.created_at,
            "items": items
        })

    return JsonResponse({"orders": data}, status=200)


from django.utils import timezone
import json

@require_http_methods(["POST"])
@csrf_exempt
@admin_access(StoreManagerOrSuperAdmin)
def update_order_status(request, order_id):

    try:
        data = json.loads(request.body)

        order = Order.objects.get(id=order_id)

        status = data.get("status")

        allowed_statuses = [
            "pending",
            "processing",
            "completed",
            "cancelled"
        ]

        if status not in allowed_statuses:
            return JsonResponse(
                {
                    "error": "Invalid status. Use shipment API for shipped status."
                },
                status=400
            )

        order.status = status
        order.save()

        return JsonResponse({
            "message": "Order updated successfully",
            "id": order.id,
            "status": order.status
        })

    except Order.DoesNotExist:
        return JsonResponse(
            {"error": "Order not found"},
            status=404
        )

    except Exception as e:
        return JsonResponse(
            {"error": str(e)},
            status=500
        )
    
# @require_http_methods(["GET"])
# @admin_access(StoreManagerOrSuperAdmin)
# def order_detail_api(request, id):
#     order = get_object_or_404(
#         Order.objects.select_related("user")
#         .prefetch_related(
#             "items__product__supplier",
#             "items__size",
#             "items__frame",
#             "items__material"
#         ),
#         id=id
#     )

#     items = []

#     for item in order.items.all():
#         items.append({
#             "product_name": item.product.name if item.product else None,
#             "quantity": item.quantity,
#             "price": float(item.price),
#             "total": float(item.quantity * item.price),

#             "size": item.size.size if item.size else None,
#             "frame": item.frame.name if item.frame else None,
#             "material": item.material.name if item.material else None,

#             "supplier": {
#                 "id": item.product.supplier.id if item.product and item.product.supplier else None,
#                 "name": item.product.supplier.name if item.product and item.product.supplier else None,
#                 "email": item.product.supplier.email if item.product and item.product.supplier else None,
#                 "phone": item.product.supplier.phone if item.product and item.product.supplier else None,
#             }
#         })

#     data = {
#         "id": order.id,
#         "customer": order.user.email if order.user else "Guest",
#         "date": order.created_at,
#         "status": order.status,
#         "payment_status": order.payment_status,
#         "subtotal": float(order.subtotal or 0),
#         "shipping_charge": float(order.shipping_charge or 0),
#         "total_price": float(order.total_amount),
#         "tracking_link": order.tracking_link,
#         "tracking_number": order.tracking_number,
#         "carrier": order.carrier,
#         "shipment_id": order.shipment_id,
#         "items": items
#     }

#     return JsonResponse(data)


@require_http_methods(["GET"])
@admin_access(StoreManagerOrSuperAdmin)
def order_detail_api(request, id):

    order = get_object_or_404(
        Order.objects.select_related("user")
        .prefetch_related(
            "items__product__supplier",
            "items__size",
            "items__frame",
            "items__material",
            "items__product_size",
            "items__product_size__color",
        ),
        id=id
    )

    items = []

    for item in order.items.all():

        product_size = getattr(item, "product_size", None)

        color = (
            product_size.color
            if product_size and product_size.color_id
            else None
        )

        # Prefer colour-specific image
        product_image = None

        if color and color.image:
            product_image = color.image.url

        elif item.product and item.product.image:
            product_image = item.product.image.url

        items.append({
            "product_name": (
                item.product.name if item.product else None
            ),

            "quantity": item.quantity,
            "price": float(item.price),
            "total": float(item.quantity * item.price),

            # Fine Art selection
            "size": item.size.size if item.size else None,
            "frame": item.frame.name if item.frame else None,
            "material": item.material.name if item.material else None,

            # New size-pricing selection
            "product_size_id": (
                product_size.id if product_size else None
            ),
            "product_size": (
                product_size.size if product_size else None
            ),
            "color_id": color.id if color else None,
            "color_name": color.color_name if color else None,

            "product_image": product_image,

            "supplier": {
                "id": (
                    item.product.supplier.id
                    if item.product and item.product.supplier else None
                ),
                "name": (
                    item.product.supplier.name
                    if item.product and item.product.supplier else None
                ),
                "email": (
                    item.product.supplier.email
                    if item.product and item.product.supplier else None
                ),
                "phone": (
                    item.product.supplier.phone
                    if item.product and item.product.supplier else None
                ),
            }
        })

    data = {
        "id": order.id,
        "customer": order.user.email if order.user else "Guest",
        "date": order.created_at,
        "status": order.status,
        "payment_status": order.payment_status,
        "subtotal": float(order.subtotal or 0),
        "shipping_charge": float(order.shipping_charge or 0),
        "total_price": float(order.total_amount),
        "tracking_link": order.tracking_link,
        "tracking_number": order.tracking_number,
        "carrier": order.carrier,
        "shipment_id": order.shipment_id,
        "items": items
    }

    return JsonResponse(data)


@require_http_methods(["GET"])
@admin_access(StoreManagerOrSuperAdmin)
def order_tracking_api(request, order_id):
    order = get_object_or_404(Order, id=order_id)

    tracking_number = order.tracking_number

    if not tracking_number:
        return JsonResponse(
            {"error": "No DHL tracking number found for this order."},
            status=400
        )

    try:
        from ChronasAdmin.services.dhl import DHLService

        dhl = DHLService()
        tracking_data = dhl.track_shipment(tracking_number)

        return JsonResponse({
            "order_id": order.id,
            "carrier": order.carrier,
            "tracking_number": tracking_number,
            "tracking_link": order.tracking_link,
            "tracking_data": tracking_data
        }, status=200)

    except Exception as e:
        return JsonResponse({
            "error": "Unable to retrieve DHL tracking information.",
            "details": str(e)
        }, status=502)
    
@csrf_exempt
@require_http_methods(["POST"])
@admin_access(SuperAdminPermission)
def add_coupon(request):
    try:
        data = json.loads(request.body)

        code = data.get("code")
        discount = data.get("discount")
        expiration_date = data.get("expiration_date")

        if not expiration_date:
            return JsonResponse({"error": "Expiration date is required"}, status=400)

        # Convert string to date
        expiration_date = datetime.strptime(expiration_date, "%Y-%m-%d").date()

        coupon = Coupon.objects.create(
            code=code,
            discount=discount,
            expiration_date=expiration_date
        )

        return JsonResponse({
            "id": coupon.id,
            "code": coupon.code,
            "discount": coupon.discount,
            "expiration_date": coupon.expiration_date,
        }, status=201)

    except json.JSONDecodeError:
        return JsonResponse({"error": "Invalid JSON format"}, status=400)

    except Exception as e:
        return JsonResponse({"error": str(e)}, status=500)
    

@csrf_exempt
@require_http_methods(["GET"])
@admin_access(StoreManagerOrSuperAdmin)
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


@csrf_exempt
@require_http_methods(["PUT"])
@admin_access(SuperAdminPermission)
def update_coupon(request, coupon_id):
    try:
        coupon = Coupon.objects.get(id=coupon_id)
        data = json.loads(request.body)

        code = data.get("code")
        discount = data.get("discount")

        coupon.code = code
        coupon.discount = discount
        coupon.save()

        return JsonResponse({
            "id": coupon.id,
            "code": coupon.code,
            "discount": coupon.discount,
            "created_at": coupon.created_at
        })

    except Coupon.DoesNotExist:
        return JsonResponse({"error": "Coupon not found"}, status=404)

    except json.JSONDecodeError:
        return JsonResponse({"error": "Invalid JSON format"}, status=400)

    
@csrf_exempt
@require_http_methods(["DELETE"])
@admin_access(SuperAdminPermission)
def delete_coupon(request, coupon_id):
    try:
        coupon = Coupon.objects.get(id=coupon_id)
        coupon.delete()

        return JsonResponse({"message": "Coupon deleted successfully"}, status=200)

    except Coupon.DoesNotExist:
        return JsonResponse({"error": "Coupon not found"}, status=404)
       


from django.http import HttpResponse
from ChronasAdmin.models import Order
import stripe
from django.conf import settings

stripe.api_key = settings.STRIPE_SECRET_KEY
import time

@csrf_exempt
def stripe_webhook(request):
 
    payload = request.body
    sig_header = request.META.get("HTTP_STRIPE_SIGNATURE")

    try:
        event = stripe.Webhook.construct_event(
            payload,
            sig_header,
            settings.STRIPE_WEBHOOK_SECRET
        )
    except Exception as e:
        print("Webhook signature error:", str(e))
        return HttpResponse(status=400)

    print("WEBHOOK EVENT:", event["type"])

    if event["type"] == "payment_intent.succeeded":
        intent = event["data"]["object"]

        metadata = intent.get("metadata", {})
        order_id = metadata.get("order_id")

        print("METADATA:", metadata)
        print("ORDER_ID:", order_id)

        if not order_id:
            print("❌ No order_id in metadata")
            return HttpResponse(status=200)

        try:
            order = Order.objects.get(id=int(order_id))

            order.payment_status = "paid"
            order.payment_id = intent["id"]
            order.status = "processing"
            order.save()

            Notification.objects.create(
                title="Payment Received",
                message=f"Payment received for Order #{order.id}. Amount: {order.total_amount}"
            )

            print(f"✅ Order {order_id} marked paid")

            # ✅ CLEAR CART AFTER PAYMENT SUCCESS

            if order.user:
                cart = Cart.objects.filter(user=order.user).first()
            else:
                cart = Cart.objects.filter(guest_id=order.guest_id).first()

            if cart:
                CartItem.objects.filter(cart=cart).delete()
                print("🛒 Cart cleared after payment")

        except Order.DoesNotExist:
            print(f"❌ Order {order_id} not found")

    return HttpResponse(status=200)


from django.http import JsonResponse
from django.views.decorators.http import require_http_methods
from django.db.models import Sum, Avg, Count
from django.utils import timezone
from datetime import timedelta
from collections import defaultdict
from .models import Notification, Order, OrderItem, Product, ProductVariant, ProductVariantImage, ProductVariantOption, Supplier
from collections import defaultdict
from datetime import timedelta
from django.db.models import Sum, Avg, F
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.http import require_http_methods


@require_http_methods(["GET"])
@admin_access(SuperAdminPermission)
def dashboard_stats(request):

    now = timezone.now()
    today = now.date()
    last_30_days = now - timedelta(days=30)
    previous_30_days = now - timedelta(days=60)

    # BASIC COUNTS

    total_orders = Order.objects.count()

    completed_orders = Order.objects.filter(status="completed").count()
    pending_orders = Order.objects.filter(status="pending").count()
    shipped_orders = Order.objects.filter(status="shipped").count()

    # REVENUE

    total_revenue = (
        Order.objects.filter(status="completed")
        .aggregate(total=Sum("total_amount"))["total"]
        or 0
    )

    revenue_last_30_days = (
        Order.objects.filter(
            status="completed",
            created_at__gte=last_30_days
        ).aggregate(total=Sum("total_amount"))["total"]
        or 0
    )

    revenue_previous_30_days = (
        Order.objects.filter(
            status="completed",
            created_at__gte=previous_30_days,
            created_at__lt=last_30_days
        ).aggregate(total=Sum("total_amount"))["total"]
        or 0
    )

    growth_rate = 0
    if revenue_previous_30_days > 0:
        growth_rate = (
            (revenue_last_30_days - revenue_previous_30_days)
            / revenue_previous_30_days
        ) * 100

    # TODAY ORDERS

    today_orders = Order.objects.filter(
        created_at__date=today
    ).count()

    # AVERAGE ORDER VALUE

    avg_order_value = (
        Order.objects.filter(status="completed")
        .aggregate(avg=Avg("total_amount"))["avg"]
        or 0
    )

    # LOW STOCK PRODUCTS

    low_stock_products = Product.objects.filter(
        stock__lt=5
    ).count()

    # MONTHLY SALES (Last 6 Months)

    monthly_sales = defaultdict(float)

    six_months_ago = now - timedelta(days=180)

    orders = Order.objects.filter(
        status="completed",
        created_at__gte=six_months_ago
    )

    for order in orders:
        month_label = order.created_at.strftime("%b")
        monthly_sales[month_label] += float(order.total_amount)

    monthly_sales_data = [
        {"month": k, "revenue": v}
        for k, v in monthly_sales.items()
    ]

    # REVENUE BY CATEGORY

    category_revenue = defaultdict(float)

    items = (
        OrderItem.objects
        .filter(order__status="completed")
        .select_related("product", "product__category")
    )

    for item in items:
        category_name = (
            item.product.category.name
            if item.product and item.product.category
            else "Unknown"
        )

        category_revenue[category_name] += float(
            item.get_total_price()
        )

    category_revenue_data = [
        {"category": k, "revenue": v}
        for k, v in category_revenue.items()
    ]

    # TOP SELLING PRODUCTS

    top_products = (
        OrderItem.objects
        .filter(
            order__status="completed",
            product__isnull=False
        )
        .annotate(
            product_name=F("product__name")
        )
        .values("product_name")
        .annotate(
            total_sold=Sum("quantity")
        )
        .order_by("-total_sold")[:5]
    )

    return JsonResponse({
        "cards": {
            "total_revenue": float(total_revenue),
            "total_orders": total_orders,
            "completed_orders": completed_orders,
            "pending_orders": pending_orders,
            "shipped_orders": shipped_orders,
            "today_orders": today_orders,
            "avg_order_value": float(avg_order_value),
            "low_stock_products": low_stock_products,
            "growth_rate": round(growth_rate, 2),
        },
        "monthly_sales": monthly_sales_data,
        "category_revenue": category_revenue_data,
        "top_products": list(top_products),
    })

# @require_http_methods(["GET"])
# def dashboard_stats(request):

#     now = timezone.now()
#     today = now.date()
#     last_30_days = now - timedelta(days=30)
#     previous_30_days = now - timedelta(days=60)

#     # BASIC COUNTS

#     total_orders = Order.objects.count()

#     completed_orders = Order.objects.filter(status="completed").count()
#     pending_orders = Order.objects.filter(status="pending").count()
#     shipped_orders = Order.objects.filter(status="shipped").count()

#     # REVENUE

#     total_revenue = Order.objects.filter(
#         status="completed"
#     ).aggregate(
#         total=Sum("total_amount")
#     )["total"] or 0

#     revenue_last_30_days = Order.objects.filter(
#         status="completed",
#         created_at__gte=last_30_days
#     ).aggregate(
#         total=Sum("total_amount")
#     )["total"] or 0

#     revenue_previous_30_days = Order.objects.filter(
#         status="completed",
#         created_at__gte=previous_30_days,
#         created_at__lt=last_30_days
#     ).aggregate(
#         total=Sum("total_amount")
#     )["total"] or 0

#     growth_rate = 0
#     if revenue_previous_30_days > 0:
#         growth_rate = (
#             (revenue_last_30_days - revenue_previous_30_days)
#             / revenue_previous_30_days
#         ) * 100

#     # TODAY ORDERS
#     today_orders = Order.objects.filter(
#         created_at__date=today
#     ).count()

#     # AVERAGE ORDER VALUE
#     avg_order_value = Order.objects.filter(
#         status="completed"
#     ).aggregate(
#         avg=Avg("total_amount")
#     )["avg"] or 0

#     # LOW STOCK PRODUCTS

#     low_stock_products = Product.objects.filter(
#         stock__lt=5
#     ).count()

#     # MONTHLY SALES (Last 6 Months)

#     monthly_sales = defaultdict(float)

#     six_months_ago = now - timedelta(days=180)

#     orders = Order.objects.filter(
#         status="completed",
#         created_at__gte=six_months_ago
#     )

#     for order in orders:
#         month_label = order.created_at.strftime("%b")
#         monthly_sales[month_label] += float(order.total_amount)

#     monthly_sales_data = [
#         {"month": k, "revenue": v}
#         for k, v in monthly_sales.items()
#     ]

#     # REVENUE BY CATEGORY

#     category_revenue = defaultdict(float)

#     items = OrderItem.objects.filter(
#         order__status="completed"
#     ).select_related("product")

#     for item in items:
#         category_name = item.product.category.name if item.product and item.product.category else "Unknown"
#         category_revenue[category_name] += float(item.get_total_price())

#     category_revenue_data = [
#         {"category": k, "revenue": v}
#         for k, v in category_revenue.items()
#     ]

#     # TOP SELLING PRODUCTS
#     top_products = (
#         OrderItem.objects
#         .values("product_name")
#         .annotate(total_sold=Sum("quantity"))
#         .order_by("-total_sold")[:5]
#     )


#     return JsonResponse({
#         "cards": {
#             "total_revenue": total_revenue,
#             "total_orders": total_orders,
#             "completed_orders": completed_orders,
#             "pending_orders": pending_orders,
#             "shipped_orders": shipped_orders,
#             "today_orders": today_orders,
#             "avg_order_value": avg_order_value,
#             "low_stock_products": low_stock_products,
#             "growth_rate": round(growth_rate, 2),
#         },
#         "monthly_sales": monthly_sales_data,
#         "category_revenue": category_revenue_data,
#         "top_products": list(top_products),
#     })


from django.contrib.admin.views.decorators import staff_member_required

@csrf_exempt
@require_http_methods(["POST"])
@admin_access(StoreManagerOrSuperAdmin)
def create_subcategory(request):
    try:
        data = json.loads(request.body)
    except Exception:
        return JsonResponse({"error": "Invalid JSON"}, status=400)

    name = data.get("name")

    if not name:
        return JsonResponse({"error": "name required"}, status=400)

    if SubCategory.objects.filter(name__iexact=name).exists():
        return JsonResponse({"error": "Subcategory already exists"}, status=400)

    sub = SubCategory.objects.create(name=name)

    return JsonResponse(
        {"id": sub.id, "name": sub.name},
        status=201
    )

from django.http import JsonResponse
from .models import SubCategory

@admin_access(StoreManagerOrSuperAdmin)
def list_subcategories(request):
    if request.method != "GET":
        return JsonResponse({"error": "GET required"}, status=405)

    subs = SubCategory.objects.all().order_by("name")

    data = [
        {"id": s.id, "name": s.name}
        for s in subs
    ]

    return JsonResponse(data, safe=False)


from django.views.decorators.http import require_http_methods
from django.shortcuts import get_object_or_404
from django.contrib.admin.views.decorators import staff_member_required
import json

@csrf_exempt
@require_http_methods(["PUT", "PATCH"])
@admin_access(StoreManagerOrSuperAdmin)
def update_subcategory(request, pk):
    sub = get_object_or_404(SubCategory, pk=pk)

    try:
        data = json.loads(request.body)
    except Exception:
        return JsonResponse({"error": "Invalid JSON"}, status=400)

    name = data.get("name")

    if not name:
        return JsonResponse({"error": "name required"}, status=400)

    if SubCategory.objects.filter(name__iexact=name).exclude(id=sub.id).exists():
        return JsonResponse({"error": "Subcategory already exists"}, status=400)

    sub.name = name
    sub.save()

    return JsonResponse({"id": sub.id, "name": sub.name})




from django.views.decorators.http import require_http_methods

@csrf_exempt
@require_http_methods(["DELETE"])
@admin_access(StoreManagerOrSuperAdmin)
def delete_subcategory(request, pk):
    sub = get_object_or_404(SubCategory, pk=pk)
    sub.delete()
    return JsonResponse({"message": "Subcategory deleted"})


from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny, IsAdminUser
from rest_framework.response import Response
from django.contrib.auth import authenticate

def get_tokens_for_user(user):
    refresh = RefreshToken.for_user(user)
    return {
        "refresh": str(refresh),
        "access": str(refresh.access_token),
    }
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from django.contrib.auth import authenticate

from django.contrib.auth.models import User
from django.contrib.auth import authenticate

# @api_view(["POST"])
# @permission_classes([AllowAny])
# def admin_login(request):
#     email = request.data.get("email")
#     password = request.data.get("password")

#     try:
#         user_obj = User.objects.get(email=email)
#     except User.DoesNotExist:
#         return Response({"error": "Invalid credentials"}, status=401)

#     user = authenticate(request, username=user_obj.username, password=password)

#     if user is None:
#         return Response({"error": "Invalid credentials"}, status=401)

#     if not user.is_staff:
#         return Response({"error": "Access denied. Admins only."}, status=403)

#     tokens = get_tokens_for_user(user)

#     full_name = f"{user.first_name} {user.last_name}".strip()

#     return Response({
#         "message": "Admin login successful",
#         "user_id": user.id,
#         "email": user.email,
#         "full_name": full_name,
#         "tokens": tokens
#     })


from django.contrib.auth import authenticate
from django.contrib.auth.models import User, Group

from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response


@api_view(["POST"])
@permission_classes([AllowAny])
def admin_login(request):

    email = request.data.get("email")
    password = request.data.get("password")

    # Find user(s). auth.User.email is not unique, so several accounts may
    # share it (a plain .get() would raise MultipleObjectsReturned -> 500).
    # Only an account whose OWN password matches can ever be selected.
    candidates = (
        list(User.objects.filter(email=email).order_by("id"))
        if email else []
    )

    authenticated = []
    for candidate in candidates:
        matched = authenticate(
            request,
            username=candidate.username,
            password=password
        )
        if matched is not None:
            authenticated.append(matched)

    staff_matches = [u for u in authenticated if u.is_staff]

    if len(staff_matches) > 1:
        # Several staff accounts share this email AND this password: we
        # cannot tell which one is meant, so refuse rather than guess.
        user = None
    elif staff_matches:
        user = staff_matches[0]
    elif authenticated:
        user = authenticated[0]   # non-staff -> "Access denied" below
    else:
        user = None

    if user is None:
        return Response(
            {"error": "Invalid credentials"},
            status=401
        )

    # Check staff access
    if not user.is_staff:
        return Response(
            {"error": "Access denied"},
            status=403
        )

    # Identify role
    if user.is_superuser:

        role = "super_admin"

    elif user.groups.filter(
        name="Store Manager"
    ).exists():

        role = "store_manager"

    else:

        return Response(
            {
                "error": (
                    "Access denied. "
                    "No authorized admin role assigned."
                )
            },
            status=403
        )

    # Generate tokens
    tokens = get_tokens_for_user(user)

    full_name = (
        f"{user.first_name} {user.last_name}"
    ).strip()

    return Response(
        {
            "message": "Login successful",

            "user_id": user.id,

            "email": user.email,

            "full_name": full_name,

            "role": role,

            "tokens": tokens
        },
        status=200
    )

@csrf_exempt
def ziina_webhook(request):
    data = json.loads(request.body)
    
    print("Ziina Webhook Data:", data)

    event_type = data.get("event")

    if event_type == "payment_intent.succeeded":

        data = data.get("data", {})
        metadata = data.get("metadata", {})
        order_id = metadata.get("order_id")

        try:
            order = Order.objects.get(id=order_id)

            order.payment_status = "paid"
            order.payment_id = data.get("id")
            order.status = "processing"
            order.save()

            Notification.objects.create(
                title="Payment Received",
                message=f"Payment received for Order #{order.id}. Amount: {order.total_amount}"
            )

            print(f"Ziina order {order_id} paid")

        except Order.DoesNotExist:
            print("Order not found")

    return HttpResponse(status=200)

from django.http import JsonResponse
from django.views.decorators.http import require_http_methods
from .models import Frame, Material


# ---------------- FRAME ---------------- #
@csrf_exempt
@require_http_methods(["POST"])
@admin_access(StoreManagerOrSuperAdmin)
def create_frame(request):

    name = request.POST.get("name")
    extra_price = request.POST.get("extra_price", 0)
    image = request.FILES.get("image")

    frame = Frame.objects.create(
        name=name,
        extra_price=extra_price,
        image=image
    )

    return JsonResponse({
        "message": "Frame created",
        "id": frame.id
    })

@csrf_exempt
@require_http_methods(["GET"])
@admin_access(StoreManagerOrSuperAdmin)
def list_frames(request):

    frames = Frame.objects.all()

    data = []

    for frame in frames:
        data.append({
            "id": frame.id,
            "name": frame.name,
            "extra_price": frame.extra_price,
            "image": frame.image.url if frame.image else None
        })

    return JsonResponse(data, safe=False)

@csrf_exempt
@require_http_methods(["POST"])
@admin_access(StoreManagerOrSuperAdmin)
def update_frame(request, frame_id):

    try:
        frame = Frame.objects.get(id=frame_id)

        name = request.POST.get("name")
        extra_price = request.POST.get("extra_price")
        image = request.FILES.get("image")

        if name:
            frame.name = name

        if extra_price:
            frame.extra_price = extra_price

        if image:
            frame.image = image

        frame.save()

        return JsonResponse({
            "message": "Frame updated successfully"
        })

    except Frame.DoesNotExist:
        return JsonResponse({
            "error": "Frame not found"
        }, status=404)

@csrf_exempt
@require_http_methods(["DELETE"])
@admin_access(StoreManagerOrSuperAdmin)
def delete_frame(request, frame_id):

    try:
        frame = Frame.objects.get(id=frame_id)
        frame.delete()

        return JsonResponse({"message": "Frame deleted"})

    except Frame.DoesNotExist:
        return JsonResponse({"error": "Frame not found"}, status=404)


# ---------------- MATERIAL ---------------- #
@csrf_exempt
@require_http_methods(["POST"])
@admin_access(StoreManagerOrSuperAdmin)
def create_material(request):

    name = request.POST.get("name")
    description = request.POST.get("description")
    extra_price = request.POST.get("extra_price", 0)

    material = Material.objects.create(
        name=name,
        description=description,
        extra_price=extra_price
    )

    return JsonResponse({
        "message": "Material created",
        "id": material.id
    })

@csrf_exempt
@require_http_methods(["GET"])
@admin_access(StoreManagerOrSuperAdmin)
def list_materials(request):

    materials = Material.objects.all()

    data = [
        {
            "id": material.id,
            "name": material.name,
            "description": material.description,
            "extra_price": material.extra_price
        }
        for material in materials
    ]

    return JsonResponse(data, safe=False)


from rest_framework.decorators import api_view, parser_classes
from rest_framework.parsers import MultiPartParser, FormParser
from rest_framework.response import Response
from rest_framework import status

@api_view(["PUT"])
@parser_classes([MultiPartParser, FormParser])
@permission_classes([StoreManagerOrSuperAdmin])
def update_material(request, material_id):
    try:
        material = Material.objects.get(id=material_id)

        material.name = request.data.get("name", material.name)
        material.description = request.data.get("description", material.description)
        material.extra_price = request.data.get("extra_price", material.extra_price)

        material.save()

        return Response({"message": "Material updated successfully"})

    except Material.DoesNotExist:
        return Response(
            {"error": "Material not found"},
            status=status.HTTP_404_NOT_FOUND
        )
# @csrf_exempt
# @require_http_methods(["POST"])
# def update_material(request, material_id):

#     try:
#         material = Material.objects.get(id=material_id)

#         name = request.POST.get("name")
#         description = request.POST.get("description")
#         extra_price = request.POST.get("extra_price")

#         if name:
#             material.name = name

#         if description:
#             material.description = description

#         if extra_price:
#             material.extra_price = extra_price

#         material.save()

#         return JsonResponse({
#             "message": "Material updated successfully"
#         })

#     except Material.DoesNotExist:
#         return JsonResponse({
#             "error": "Material not found"
#         }, status=404)
    
@csrf_exempt
@require_http_methods(["DELETE"])
@admin_access(StoreManagerOrSuperAdmin)
def delete_material(request, material_id):

    try:
        material = Material.objects.get(id=material_id)

        material.delete()

        return JsonResponse({"message": "Material deleted"})

    except Material.DoesNotExist:
        return JsonResponse({"error": "Material not found"}, status=404)




from django.http import JsonResponse
from django.shortcuts import get_object_or_404
from django.views.decorators.http import require_http_methods



from django.http import JsonResponse
from django.views.decorators.http import require_http_methods
import json

@require_http_methods(["POST"])
@csrf_exempt
@admin_access(StoreManagerOrSuperAdmin)
def add_supplier(request):
    try:
        data = json.loads(request.body)

        supplier = Supplier.objects.create(
            name=data.get("name"),
            email=data.get("email"),
            phone=data.get("phone"),

            wechat_id=data.get("wechat_id"),
            country=data.get("country"),
            address=data.get("address"),
            notes=data.get("notes"),
        )

        return JsonResponse({
            "id": supplier.id,
            "name": supplier.name,
            "email": supplier.email,
            "phone": supplier.phone,
            "wechat_id": supplier.wechat_id,
            "country": supplier.country,
            "address": supplier.address,
            "notes": supplier.notes,
        }, status=201)

    except Exception as e:
        return JsonResponse({
            "error": str(e)
        }, status=500)
    


@require_http_methods(["GET"])
@admin_access(StoreManagerOrSuperAdmin)
def supplier_list(request):

    suppliers = Supplier.objects.all().order_by("-id")

    data = [
        {
            "id": supplier.id,
            "name": supplier.name,
            "email": supplier.email,
            "phone": supplier.phone,
            "phone": supplier.phone,
            "wechat_id": supplier.wechat_id,
            "country": supplier.country,
            "address": supplier.address,
            "notes": supplier.notes
        }
        for supplier in suppliers
    ]

    return JsonResponse(data, safe=False)


from django.shortcuts import get_object_or_404

@require_http_methods(["GET"])
@admin_access(StoreManagerOrSuperAdmin)
def supplier_detail(request, id):

    supplier = get_object_or_404(
        Supplier,
        id=id
    )

    return JsonResponse({
        "id": supplier.id,
        "name": supplier.name,
        "email": supplier.email,
        "phone": supplier.phone,
        "wechat_id": supplier.wechat_id,
        "country": supplier.country,
        "address": supplier.address,
        "notes": supplier.notes,
      
    })


@require_http_methods(["PUT"])
@csrf_exempt
@admin_access(StoreManagerOrSuperAdmin)
def update_supplier(request, id):

    try:
        supplier = get_object_or_404(
            Supplier,
            id=id
        )

        data = json.loads(request.body)

        supplier.name = data.get(
            "name",
            supplier.name
        )

        supplier.email = data.get(
            "email",
            supplier.email
        )

        supplier.phone = data.get(
            "phone",
            supplier.phone
        )

        supplier.wechat_id = data.get(
            "wechat_id",
            supplier.wechat_id
        )

        supplier.country = data.get(
            "country",
            supplier.country
        )

        supplier.address = data.get(
            "address",
            supplier.address
        )

        supplier.notes = data.get(
            "notes",
            supplier.notes
        )

        supplier.save()

        return JsonResponse({
            "message": "Supplier updated successfully"
        })

    except Exception as e:
        return JsonResponse({
            "error": str(e)
        }, status=500)
    

@require_http_methods(["DELETE"])
@csrf_exempt
@admin_access(StoreManagerOrSuperAdmin)
def delete_supplier(request, id):

    supplier = get_object_or_404(
        Supplier,
        id=id
    )

    supplier.delete()

    return JsonResponse({
        "message": "Supplier deleted successfully"
    })


@api_view(["GET"])
@permission_classes([StoreManagerOrSuperAdmin])
def get_notifications(request):

    notifications = Notification.objects.all()

    data = [
        {
            "id": n.id,
            "title": n.title,
            "message": n.message,
            "is_read": n.is_read,
            "created_at": n.created_at,
        }
        for n in notifications
    ]

    return Response(data)

from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods
from django.http import JsonResponse
import logging
logger = logging.getLogger(__name__)
from .services.dhl import DHLService
from .utils import send_shipment_email


@require_http_methods(["POST"])
@admin_access(StoreManagerOrSuperAdmin)
@csrf_exempt

def create_shipment(request, order_id):

    try:

        order = Order.objects.prefetch_related(
            "items__product"
        ).get(id=order_id)

        if order.payment_status != "paid":
            return JsonResponse(
                {
                    "error": "Cannot create shipment before payment."
                },
                status=400
            )

        if order.status != "processing":
            return JsonResponse(
                {
                    "error": "Order must be in processing state."
                },
                status=400
            )

        if order.shipment_id:
            return JsonResponse(
                {
                    "error": "Shipment already created."
                },
                status=400
            )

        dhl = DHLService()

        response = dhl.create_shipment(order)

        # tracking_number = (
        #     response.get("shipmentTrackingNumber")
        #     or response.get("trackingNumber")
        #     or ""
        # )

        # shipment_id = (
        #     response.get("shipmentId")
        #     or tracking_number
        # )
        tracking_number = response["shipmentTrackingNumber"]

        shipment_id = tracking_number
        
        tracking_link = (
            "https://www.dhl.com/global-en/home/tracking/"
            f"tracking-express.html?submit=1&tracking-id={tracking_number}"
        )

        order.carrier = "DHL"
        order.shipment_id = shipment_id
        order.tracking_number = tracking_number
        order.tracking_link = tracking_link
        order.shipped_at = timezone.now()
        order.status = "shipped"

        order.save()

        Notification.objects.create(
            title="Shipment Created",
            message=f"Order #{order.id} shipped via DHL"
        )

        # send_shipment_email(order)
        try:
            send_shipment_email(order)
        except Exception:
            logger.exception(
                "Shipment created, but email failed for order #%s",
                order.id
            )

        return JsonResponse({

            "message": "Shipment created successfully.",

            "order_id": order.id,

            "status": order.status,

            "carrier": order.carrier,

            "tracking_number": order.tracking_number,

            "tracking_link": order.tracking_link,

            "shipment_id": order.shipment_id

        })

    except Order.DoesNotExist:

        return JsonResponse(
            {
                "error": "Order not found."
            },
            status=404
        )

    except Exception as e:

        return JsonResponse(
            {
                "error": str(e)
            },
            status=500
        )


from django.shortcuts import get_object_or_404

from rest_framework.decorators import api_view
from rest_framework.response import Response

from .models import ShippingPartner


# CREATE
@api_view(["POST"])
@admin_access(StoreManagerOrSuperAdmin)
def create_shipping_partner(request):

    partner = ShippingPartner.objects.create(
        name=request.data.get("name"),
        shipping_charge=request.data.get("shipping_charge"),
        estimated_delivery=request.data.get("estimated_delivery"),
        availability=request.data.get("availability", "available")
    )

    return Response({
        "message": "Shipping partner created successfully",
        "id": partner.id
    }, status=201)


# READ ALL
@api_view(["GET"])
@permission_classes([StoreManagerOrSuperAdmin])
def get_shipping_partners(request):

    partners = ShippingPartner.objects.all()

    data = []

    for partner in partners:

        data.append({
            "id": partner.id,
            "name": partner.name,
            "shipping_charge": partner.shipping_charge,
            "estimated_delivery": partner.estimated_delivery,
            "availability": partner.availability,
            "created_at": partner.created_at,
            "updated_at": partner.updated_at
        })

    return Response(data)


# READ SINGLE
@api_view(["GET"])
@permission_classes([StoreManagerOrSuperAdmin])
def get_shipping_partner(request, id):

    partner = get_object_or_404(
        ShippingPartner,
        id=id
    )

    data = {
        "id": partner.id,
        "name": partner.name,
        "shipping_charge": partner.shipping_charge,
        "estimated_delivery": partner.estimated_delivery,
        "availability": partner.availability,
        "created_at": partner.created_at,
        "updated_at": partner.updated_at
    }

    return Response(data)


# UPDATE
@api_view(["PUT"])
@admin_access(StoreManagerOrSuperAdmin)
def update_shipping_partner(request, id):

    partner = get_object_or_404(
        ShippingPartner,
        id=id
    )

    partner.name = request.data.get(
        "name",
        partner.name
    )

    partner.shipping_charge = request.data.get(
        "shipping_charge",
        partner.shipping_charge
    )

    partner.estimated_delivery = request.data.get(
        "estimated_delivery",
        partner.estimated_delivery
    )

    partner.availability = request.data.get(
        "availability",
        partner.availability
    )

    partner.save()

    return Response({
        "message": "Shipping partner updated successfully"
    })


# DELETE
@api_view(["DELETE"])
@admin_access(StoreManagerOrSuperAdmin)
def delete_shipping_partner(request, id):

    partner = get_object_or_404(
        ShippingPartner,
        id=id
    )

    partner.delete()

    return Response({
        "message": "Shipping partner deleted successfully"
    })

from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework import status

from .models import DHLShippingRateConfig
from decimal import Decimal, InvalidOperation

@api_view(["GET", "POST"])
@permission_classes([SuperAdminPermission])
def dhl_markup_settings(request):

    config = DHLShippingRateConfig.get_config()

    if request.method == "GET":
        return Response({
            "markup_percentage": str(config.markup_percentage)
        })

    markup = request.data.get("markup_percentage")

    if markup is None:
        return Response(
            {"error": "markup_percentage is required"},
            status=status.HTTP_400_BAD_REQUEST
        )

    try:
        markup = Decimal(str(markup))

        if not markup.is_finite() or markup < 0 or markup > 100:
            raise ValueError

    except (InvalidOperation, ValueError, TypeError):
        return Response(
            {"error": "Markup must be between 0 and 100"},
            status=status.HTTP_400_BAD_REQUEST
        )

    config.markup_percentage = markup
    config.save()

    return Response({
        "message": "DHL markup updated successfully",
        "markup_percentage": str(config.markup_percentage)
    })



from decimal import Decimal, InvalidOperation


@require_http_methods(["GET"])
@admin_access(StoreManagerOrSuperAdmin)
def list_local_delivery_requests(request):

    requests_list = LocalDeliveryRequest.objects.all().order_by("-created_at")

    data = []

    for obj in requests_list:
        data.append({
            "id": obj.id,
            "request_id": obj.request_id,
            "customer_name": obj.customer_name,
            "email": obj.email,
            "phone": obj.phone,
            "subtotal": str(obj.subtotal),
            "currency": obj.currency,
            "delivery_charge": (
                str(obj.delivery_charge)
                if obj.delivery_charge is not None else None
            ),
            "status": obj.status,
            "created_at": obj.created_at.isoformat(),
        })

    return JsonResponse({"requests": data}, status=200)


@require_http_methods(["GET"])
@admin_access(StoreManagerOrSuperAdmin)
def local_delivery_request_detail(request, request_id):

    obj = LocalDeliveryRequest.objects.filter(id=request_id).first()

    if not obj:
        return JsonResponse(
            {"error": "Local delivery request not found"},
            status=404
        )

    return JsonResponse({
        "id": obj.id,
        "request_id": obj.request_id,
        "customer_name": obj.customer_name,
        "email": obj.email,
        "phone": obj.phone,
        "delivery_address": obj.delivery_address,
        "items": obj.items,
        "subtotal": str(obj.subtotal),
        "currency": obj.currency,
        "delivery_charge": (
            str(obj.delivery_charge)
            if obj.delivery_charge is not None else None
        ),
        "status": obj.status,
        "admin_notes": obj.admin_notes,
        "created_at": obj.created_at.isoformat(),
        "updated_at": obj.updated_at.isoformat(),
    }, status=200)


@require_http_methods(["PATCH"])
@csrf_exempt
@admin_access(StoreManagerOrSuperAdmin)
def update_local_delivery_request(request, request_id):

    obj = LocalDeliveryRequest.objects.filter(id=request_id).first()

    if not obj:
        return JsonResponse(
            {"error": "Local delivery request not found"},
            status=404
        )

    try:
        data = json.loads(request.body or "{}")

        if not isinstance(data, dict):
            return JsonResponse(
                {"error": "Invalid request body"},
                status=400
            )

        allowed_statuses = [
            choice[0]
            for choice in LocalDeliveryRequest.STATUS_CHOICES
        ]

        if "status" in data:
            new_status = data["status"]

            if new_status not in allowed_statuses:
                return JsonResponse(
                    {
                        "error": "Invalid status",
                        "allowed_statuses": allowed_statuses
                    },
                    status=400
                )

            obj.status = new_status

        if "delivery_charge" in data:
            charge_value = data["delivery_charge"]

            if charge_value is None:
                obj.delivery_charge = None
            else:
                try:
                    charge = Decimal(str(charge_value))
                except (InvalidOperation, TypeError, ValueError):
                    return JsonResponse(
                        {"error": "Invalid delivery charge"},
                        status=400
                    )

                if not charge.is_finite() or charge < 0:
                    return JsonResponse(
                        {
                            "error": "Delivery charge must be a valid non-negative amount"
                        },
                        status=400
                    )

                obj.delivery_charge = charge.quantize(
                    Decimal("0.01")
                )

        if "admin_notes" in data:
            obj.admin_notes = str(data["admin_notes"])

        if not any(
            key in data
            for key in ("status", "delivery_charge", "admin_notes")
        ):
            return JsonResponse(
                {"error": "No update fields provided"},
                status=400
            )

        obj.save()

        return JsonResponse({
            "message": "Local delivery request updated successfully",
            "request_id": obj.request_id,
            "status": obj.status,
            "delivery_charge": (
                str(obj.delivery_charge)
                if obj.delivery_charge is not None else None
            ),
            "admin_notes": obj.admin_notes,
        }, status=200)

    except json.JSONDecodeError:
        return JsonResponse(
            {"error": "Invalid JSON"},
            status=400
        )

    except Exception:
        import logging
        logging.getLogger(__name__).exception(
            "Local delivery request update failed"
        )
        return JsonResponse(
            {"error": "Unable to update local delivery request"},
            status=500
        )
