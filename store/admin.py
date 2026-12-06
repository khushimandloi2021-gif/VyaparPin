from django.contrib import admin
from .models import Shop, UserProfile, Party, Product, Sale, SaleItem

admin.site.register(Shop)
admin.site.register(UserProfile)
admin.site.register(Party)
admin.site.register(Product)
admin.site.register(Sale)
admin.site.register(SaleItem)