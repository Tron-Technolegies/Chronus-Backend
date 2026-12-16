from django.db import models
from django.contrib.auth.models import User
from cloudinary.models import CloudinaryField
from django.core.exceptions import ValidationError
from django.db.models import Q


# Create your models here.
class Category(models.Model):
    name = models.CharField(max_length=100, unique=True)
    description = models.TextField(blank=True)
    subdescription = models.TextField(blank=True)
    image = CloudinaryField("category", blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    priority = models.IntegerField(default=0)

    class Meta:
        ordering = ['priority']
    def __str__(self):
        return self.name
    

class SubCategory(models.Model):
    name = models.CharField(max_length=100)
    
    def __str__(self):
        return self.name

class Brand(models.Model):
    name = models.CharField(max_length=100, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.name
    
class Frame(models.Model):
    name = models.CharField(max_length=50)   # Black, Gold, Silver
    image = CloudinaryField("frame_image", blank=True, null=True)
    extra_price = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    def __str__(self):
        return self.name
    

class Material(models.Model):
    name = models.CharField(max_length=50)   # Premium Canvas / Acrylic Glass
    description = models.TextField(blank=True)
    extra_price = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    def __str__(self):
        return self.name

class Supplier(models.Model):
    name = models.CharField(max_length=200, unique=True)
    email = models.EmailField(blank=True, null=True)
    phone = models.CharField(max_length=20, blank=True, null=True)

    wechat_id = models.CharField(max_length=100, blank=True, null=True)
    country = models.CharField(max_length=100, blank=True, null=True)
    address = models.TextField(blank=True, null=True)
    notes = models.TextField(blank=True, null=True)

    def __str__(self):
        return self.name
    
class Product(models.Model):
    PRODUCT_TYPE_CHOICES = (
    ("fine_art", "Fine Art"),
    ("variant", "Variant Product"),
    )

    has_size_pricing = models.BooleanField(default=False)

    
    GENDER_CHOICES = (
        ("men", "Men"),
        ("women", "Women"),
    )


    name = models.CharField(max_length=200)
    category = models.ForeignKey(Category, on_delete=models.SET_NULL, null=True)
    subcategory = models.ForeignKey(
        SubCategory,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="products"
    )
    gender = models.CharField(max_length=10, choices=GENDER_CHOICES, default='Null')
    brand = models.ForeignKey(Brand, on_delete=models.SET_NULL, null=True)  
    price = models.DecimalField(max_digits=10, decimal_places=2)
    description = models.TextField(blank=True)
    stock = models.PositiveIntegerField(default=0)
    image = CloudinaryField("image", blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    is_featured = models.BooleanField(default=False)
    is_best_seller = models.BooleanField(default=False)
    specification = models.JSONField(blank=True, null=True)
    frames = models.ManyToManyField(Frame, blank=True, related_name="products")
    materials = models.ManyToManyField(Material, blank=True, related_name="products")
    supplier = models.ForeignKey(Supplier,on_delete=models.SET_NULL,null=True,blank=True,related_name="products")
    supplier_cost = models.DecimalField(max_digits=10,decimal_places=2,null=True,blank=True)
    is_published = models.BooleanField(default=True)  
    weight = models.DecimalField(max_digits=8,decimal_places=2,default=0.50,help_text="Weight in kilograms")
    # Customs weight details (in kilograms)
    net_weight = models.DecimalField(
        max_digits=8,
        decimal_places=3,
        null=True,
        blank=True,
        help_text="Product net weight excluding packaging (kg)"
    )

    gross_weight = models.DecimalField(
        max_digits=8,
        decimal_places=3,
        null=True,
        blank=True,
        help_text="Product gross weight including packaging (kg)"
    )

    # DHL / EU Product Identifiers
    merchant_product_id = models.CharField(
        max_length=100,
        blank=True,
        null=True,
        help_text="Merchant Product Identifier (DHL ABW)"
    )

    manufacturer_product_id = models.CharField(
        max_length=100,
        blank=True,
        null=True,
        help_text="Non-standardised Manufacturer Product Identifier (DHL MF)"
    )

    standard_manufacturer_product_id = models.CharField(
        max_length=100,
        blank=True,
        null=True,
        help_text="Standardised Manufacturer Product Identifier (DHL SRV)"
    )
    length = models.DecimalField(max_digits=8,decimal_places=2,default=10.00,help_text="Length in centimeters")
    width = models.DecimalField(max_digits=8,decimal_places=2,default=10.00,help_text="Width in centimeters")
    height = models.DecimalField(max_digits=8,decimal_places=2,default=10.00,help_text="Height in centimeters")
    product_type = models.CharField(max_length=20,choices=PRODUCT_TYPE_CHOICES,default="variant")

    
    hs_code = models.CharField(max_length=20,blank=True,null=True,help_text="HS / commodity code for customs")
    country_of_manufacture = models.CharField(max_length=2,blank=True,null=True,help_text="Two-letter ISO country code")
    inbound_hs_code = models.CharField(max_length=20,blank=True,null=True,help_text="Inbound HS / commodity code for customs")

    def __str__(self):
        return self.name

class ProductColor(models.Model):
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="colors")
    color_name = models.CharField(max_length=50)
    image = CloudinaryField("color_image", blank=True, null=True)

    def __str__(self):
        return f"{self.product.name} - {self.color_name}"


class ProductColorImage(models.Model):
    color = models.ForeignKey(
        ProductColor,
        on_delete=models.CASCADE,
        related_name="gallery"
    )
    image = CloudinaryField("color_image")
    order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["order"]

    def __str__(self):
        return f"{self.color.color_name} image"
    

class FineArtSize(models.Model):
    product = models.ForeignKey(
        Product,
        on_delete=models.CASCADE,
        related_name="sizes"
    )
    size = models.CharField(max_length=50)   # e.g. 12x18
    price = models.DecimalField(max_digits=10, decimal_places=2)
    stock = models.PositiveIntegerField(default=0)
    def __str__(self):
        return f"{self.product.name} - {self.size}"




class ProductSize(models.Model):
    product = models.ForeignKey(
        Product,
        on_delete=models.CASCADE,
        related_name="product_sizes"
    )

    color = models.ForeignKey(
        ProductColor,
        # on_delete=models.PROTECT,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="sizes"
    )

    size = models.CharField(max_length=50)

    price = models.DecimalField(
        max_digits=10,
        decimal_places=2
    )

    stock = models.PositiveIntegerField(default=0)

    supplier_cost = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        null=True,
        blank=True
    )

    class Meta:
        constraints = [
            # Same product + same colour + same size
            # cannot be duplicated.
            models.UniqueConstraint(
                fields=["product", "color", "size"],
                name="unique_product_color_size"
            ),

            # For products without colours:
            # same product + same size cannot be duplicated.
            models.UniqueConstraint(
                fields=["product", "size"],
                condition=Q(color__isnull=True),
                name="unique_product_size_without_color"
            ),
        ]

    def clean(self):
        super().clean()

        # Ensure the selected colour belongs to this product.
        if self.color_id and self.product_id:
            if self.color.product_id != self.product_id:
                raise ValidationError({
                    "color": "This colour does not belong to the selected product."
                })

    def save(self, *args, **kwargs):
        # Validate product-colour relationship before saving.
        self.clean()
        super().save(*args, **kwargs)

    @property
    def effective_supplier_cost(self):
        if self.supplier_cost is not None:
            return self.supplier_cost

        return self.product.supplier_cost

    def __str__(self):
        if self.color:
            return (
                f"{self.product.name} - "
                f"{self.color.color_name} - {self.size}"
            )

        return f"{self.product.name} - {self.size}"


class ProductImage(models.Model):
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="gallery")
    image = CloudinaryField("image")
    order = models.PositiveIntegerField(default=0)

    def __str__(self):
        return f"{self.product.name} image" 
    


class ProductVariant(models.Model):
    product = models.ForeignKey(Product,on_delete=models.CASCADE,related_name="variants")
    sku = models.CharField(max_length=100,unique=True)
    stock = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True)
   
    def __str__(self):
        return f"{self.product.name} ({self.sku})"
    
class ProductVariantOption(models.Model):
    variant = models.ForeignKey(ProductVariant,on_delete=models.CASCADE,related_name="options")
    option_name = models.CharField(max_length=100)
    option_value = models.CharField(max_length=100)

    def __str__(self):
        return f"{self.option_name}: {self.option_value}"


class ProductVariantImage(models.Model):
    variant = models.ForeignKey(ProductVariant,on_delete=models.CASCADE,related_name="images")
    image = CloudinaryField("variant_image")
    order = models.PositiveIntegerField(default=0)

    def __str__(self):
        return f"{self.variant.sku} Image"


class Order(models.Model):
    STATUS_CHOICES = (
        ("pending", "Pending"),
        ("processing", "Processing"),
        ("shipped", "Shipped"),
        ("completed", "Completed"),
        ("cancelled", "Cancelled"),
    )

    user = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL)
    guest_id = models.CharField(max_length=100, null=True, blank=True)

    # Customer info (even for logged in users)
    email = models.EmailField(default="test@example.com")
    phone = models.CharField(max_length=20, default='null')
    shipping_address = models.TextField(default='null')

    total_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    currency = models.CharField(max_length=10,default="USD")
    
    payment_status = models.CharField(max_length=20, default="pending")
    payment_id = models.CharField(max_length=200, null=True, blank=True)

    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default="pending")

    tracking_link = models.URLField(null=True, blank=True)
    shipped_at = models.DateTimeField(null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)


    tracking_number = models.CharField(max_length=255, blank=True, null=True)
    shipment_id = models.CharField(max_length=255, blank=True, null=True)
    carrier = models.CharField(max_length=255, blank=True, null=True)



    receiver_name = models.CharField(max_length=200, blank=True)
    address_line_1 = models.CharField(max_length=255, blank=True)
    address_line_2 = models.CharField(max_length=255, blank=True)
    city = models.CharField(max_length=100, blank=True)
    state = models.CharField(max_length=100, blank=True)
    country = models.CharField(max_length=100, blank=True)
    postal_code = models.CharField(max_length=20, blank=True)

    label_url = models.URLField(null=True, blank=True)

        # DHL pickup details
    dhl_pickup_confirmation_number = models.CharField(
        max_length=255,
        null=True,
        blank=True
    )

    dhl_pickup_status = models.CharField(
        max_length=30,
        default="not_requested"
    )

    dhl_pickup_scheduled_at = models.DateTimeField(
        null=True,
        blank=True
    )

    dhl_pickup_response = models.JSONField(
        null=True,
        blank=True
    )

    shipping_partner = models.ForeignKey("ShippingPartner",on_delete=models.SET_NULL,null=True,blank=True)
    shipping_charge = models.DecimalField(max_digits=12,decimal_places=2,default=0)

    subtotal = models.DecimalField(max_digits=12,decimal_places=2,default=0)

    stock_restored = models.BooleanField(default=False)

    dhl_service_code = models.CharField(
        max_length=50,
        null=True,
        blank=True
    )

    dhl_service_name = models.CharField(
        max_length=150,
        null=True,
        blank=True
    )

    def __str__(self):
        return f"Order #{self.id}"



class OrderItem(models.Model):
    order = models.ForeignKey(Order, related_name="items", on_delete=models.CASCADE)
    product = models.ForeignKey(Product, on_delete=models.SET_NULL, null=True, blank=True)
    quantity = models.PositiveIntegerField(default=1)
    price = models.DecimalField(max_digits=10, decimal_places=2)
    size = models.ForeignKey(FineArtSize, on_delete=models.SET_NULL, null=True, blank=True)
    frame = models.ForeignKey(Frame, on_delete=models.SET_NULL, null=True, blank=True)
    material = models.ForeignKey(Material, on_delete=models.SET_NULL, null=True, blank=True)
    variant = models.ForeignKey(ProductVariant,on_delete=models.SET_NULL,null=True,blank=True,related_name="order_items")
    product_size = models.ForeignKey(ProductSize,on_delete=models.SET_NULL,null=True,blank=True,related_name="order_items")


    supplier_cost_snapshot = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        null=True,
        blank=True
    )

    selected_color_snapshot = models.CharField(
        max_length=100,
        blank=True,
        default=""
    )

    selected_size_snapshot = models.CharField(
        max_length=100,
        blank=True,
        default=""
    )
    def get_total_price(self):
        return self.quantity * self.price



def generate_local_delivery_request_id():
    from django.utils.crypto import get_random_string
    return "LSD-" + get_random_string(10).upper()


class LocalDeliveryRequest(models.Model):

    STATUS_CHOICES = [
        ("pending_confirmation", "Pending Confirmation"),
        ("confirmed", "Confirmed"),
        ("payment_pending", "Payment Pending"),
        ("paid", "Paid"),
        ("rejected", "Rejected"),
        ("cancelled", "Cancelled"),
    ]

    request_id = models.CharField(
        max_length=30,
        unique=True,
        default=generate_local_delivery_request_id,
        editable=False
    )

    user = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True
    )

    guest_id = models.CharField(
        max_length=100,
        null=True,
        blank=True
    )

    customer_name = models.CharField(max_length=200)
    email = models.EmailField()
    phone = models.CharField(max_length=30)

    delivery_address = models.JSONField()
    items = models.JSONField()

    subtotal = models.DecimalField(
        max_digits=12,
        decimal_places=2
    )

    currency = models.CharField(
        max_length=10,
        default="AED"
    )

    delivery_charge = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        null=True,
        blank=True
    )

    status = models.CharField(
        max_length=30,
        choices=STATUS_CHOICES,
        default="pending_confirmation"
    )

    admin_notes = models.TextField(blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.request_id

class Coupon(models.Model):
    code = models.CharField(max_length=10, unique=True)
    discount = models.DecimalField(max_digits=5, decimal_places=2)
    expiration_date = models.DateField()
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.code


from django.db import models
from django.contrib.auth.models import User

class Notification(models.Model):
    title = models.CharField(max_length=255)
    message = models.TextField()
    is_read = models.BooleanField(default=False)

    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.title

    class Meta:
        ordering = ['-created_at']


from django.db import models


class ShippingPartner(models.Model):

    AVAILABILITY_CHOICES = [
        ("available", "Available"),
        ("unavailable", "Unavailable"),
    ]

    name = models.CharField(max_length=150,unique=True)

    shipping_charge = models.DecimalField(max_digits=10,decimal_places=2,default=0)

    estimated_delivery = models.CharField(max_length=100,blank=True,null=True)

    availability = models.CharField(max_length=20,choices=AVAILABILITY_CHOICES,default="available")

    created_at = models.DateTimeField(auto_now_add=True)

    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name



class PaymentAttempt(models.Model):

    GATEWAY_CHOICES = [
        ("tabby", "Tabby"),
        ("ziina", "Ziina"),
    ]

    STATUS_CHOICES = [
        ("pending", "Pending"),
        ("authorized", "Authorized"),
        ("completed", "Completed"),
        ("rejected", "Rejected"),
        ("failed", "Failed"),
        ("expired", "Expired"),
        ("cancelled", "Cancelled"),
    ]

    order = models.ForeignKey(
        Order,
        on_delete=models.CASCADE,
        related_name="payment_attempts"
    )

    gateway = models.CharField(
        max_length=20,
        choices=GATEWAY_CHOICES
    )

    payment_id = models.CharField(
        max_length=200,
        unique=True,
        null=True,
        blank=True
    )

    status = models.CharField(
        max_length=30,
        choices=STATUS_CHOICES,
        default="pending"
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.gateway} - Order #{self.order_id} - {self.status}"



class DHLShippingRateConfig(models.Model):
    markup_percentage = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=10.00
    )
    updated_at = models.DateTimeField(auto_now=True)

    def save(self, *args, **kwargs):
        self.pk = 1  # Keep a single configuration record
        super().save(*args, **kwargs)

    @classmethod
    def get_config(cls):
        config, _ = cls.objects.get_or_create(pk=1)
        return config

    def __str__(self):
        return f"DHL Markup: {self.markup_percentage}%"

