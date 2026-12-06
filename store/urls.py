from django.urls import path
from . import views

urlpatterns = [
    path('', views.dashboard, name='dashboard'),
    path('inventory/', views.inventory, name='inventory'),
    path('pos/', views.pos_billing, name='pos_billing'),
    path('parties/', views.parties, name='parties'),
    path('sales/', views.sales_history, name='sales_history'),
    path('add-shop/', views.add_shop, name='add_shop'),
    path('add-product/', views.add_product, name='add_product'),
    path('bulk-upload/', views.bulk_upload, name='bulk_upload'),
    path('collect-payment/<int:party_id>/', views.collect_payment, name='collect_payment'),
    path('receipt/<int:sale_id>/', views.receipt, name='receipt'),
    path('ai-scanner/', views.ai_scanner, name='ai_scanner'),
    path('price-finder/', views.price_finder, name='price_finder'),
    path('login/', views.user_login, name='user_login'),
    path('register/', views.user_register, name='user_register'),
    path('logout/', views.user_logout, name='user_logout'),
]