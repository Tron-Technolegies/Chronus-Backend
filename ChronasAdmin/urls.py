from django.urls import path
from . import views

urlpatterns = [
    path("adminlogin/", views.admin_login, name='login'),
    path('view_users/', views.view_users, name='view_users'),
    path('add_category/', views.add_category, name='add_category'),
    path('view_categories/', views.view_categories, name='view_categories'),
    path('update_category/<int:category_id>/', views.update_category, name='update_category'),
    path('delete_category/<int:category_id>/', views.delete_category, name='delete_category'),

    path('add_brand/', views.add_brand, name='add_brand'),
    path('view_brands/', views.view_brands, name='view_brands'),
    path('update_brand/<int:brand_id>/', views.update_brand, name='update_brand'),
    path('delete_brand/<int:brand_id>/', views.delete_brand, name='delete_brand'),

    path('add_products/', views.add_products, name='add_products'),
    path('view_products/', views.view_products, name='view_products'),
    path('update_product/<int:product_id>/', views.update_product, name='update_product'),
    path('delete_product/<int:product_id>/', views.delete_product, name='delete_product'),

    path('view_orders/', views.view_orders, name='view_orders'),
    path('update_order/<int:order_id>/', views.update_order_status, name='update_order_status'),
    path('order_detail_api/<int:id>/', views.order_detail_api, name='order_detail_api'),

    path('add_coupon/', views.add_coupon, name='add_coupon'),
    path('view_coupons/', views.view_coupons, name='view_coupons'),
    path('update_coupon/<int:coupon_id>/', views.update_coupon, name='update_coupon'),
    path('delete_coupon/<int:coupon_id>/', views.delete_coupon, name='delete_coupon'),

    path("stripe/webhook/", views.stripe_webhook, name='stripe_webhook'),
    path("dashboard_stats/", views.dashboard_stats, name='dashboard_stats'),

    path("subcategories/create/", views.create_subcategory, name="create_subcategory"),
    path("subcategories/", views.list_subcategories, name='subcategories'),
    path("subcategories/<int:pk>/update/", views.update_subcategory, name='update_subcategory'),
    path("subcategories/<int:pk>/delete/", views.delete_subcategory, name='delete_subcategory'),
    path("payments/ziina/webhook/", views.ziina_webhook, name='ziina_webhook'),
    
    # FRAME
    path("frames/create/", views.create_frame, name="create_frame"),
    path("frames/", views.list_frames, name="list_frames"),
    path("frames/update/<int:frame_id>/", views.update_frame, name="update_frame"),
    path("frames/delete/<int:frame_id>/", views.delete_frame, name="delete_frame"),

    # MATERIAL
    path("materials/create/", views.create_material, name="create_material"),
    path("materials/", views.list_materials, name="list_materials"),
    path("materials/update/<int:material_id>/", views.update_material, name="update_material"),
    path("materials/delete/<int:material_id>/", views.delete_material, name="delete_material"),
    


    path("supplier_list/", views.supplier_list, name="supplier_list"),
    path("add_supplier/", views.add_supplier, name="add_supplier"),
    path("supplier_detail/<int:id>/", views.supplier_detail, name="supplier_detail"),
    path("update_supplier/<int:id>/", views.update_supplier, name="update_supplier"),
    path("delete_supplier/<int:id>/", views.delete_supplier, name="delete_supplier"),


    path("notifications/", views.get_notifications, name="get_notifications"),
    path("create_shipment/<int:order_id>/",views.create_shipment,name="create_shipment"),

    path("orders/<int:order_id>/create-shipment/",views.create_shipment,name="create_shipment"),

    path("products/<int:product_id>/",views.view_single_product,name="view_single_product"),

 

    path("shipping-partners/",views.get_shipping_partners,name="get_shipping_partners"),
    path("shipping-partners/create/",views.create_shipping_partner,name="create_shipping_partner"),
    path("shipping-partners/<int:id>/",views.get_shipping_partner,name="get_shipping_partner"),
    path("shipping-partners/<int:id>/update/",views.update_shipping_partner,name="update_shipping_partner"),
    path("shipping-partners/<int:id>/delete/",views.delete_shipping_partner,name="delete_shipping_partner"),

    path("orders/<int:order_id>/tracking/",views.order_tracking_api,name="order_tracking_api"),

    # DHL Shipping Rates
    path("dhl/markup/", views.dhl_markup_settings, name="dhl_markup_settings"),

        # LOCAL SAME-DAY DELIVERY
    path("local-delivery/", views.list_local_delivery_requests, name="list_local_delivery_requests"),
    path("local-delivery/<int:request_id>/", views.local_delivery_request_detail, name="local_delivery_request_detail"),
    path("local-delivery/<int:request_id>/update/", views.update_local_delivery_request, name="update_local_delivery_request"),
    
    ]