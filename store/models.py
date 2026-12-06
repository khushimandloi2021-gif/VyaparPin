from django.db import models
from django.contrib.auth.models import User


class Shop(models.Model):
    name = models.CharField(max_length=150)
    address = models.CharField(max_length=255, blank=True)
    phone = models.CharField(max_length=20, blank=True)
    gst_number = models.CharField(max_length=30, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.name


class UserProfile(models.Model):
    ROLE_CHOICES = (
        ('OWNER', 'Owner'),
        ('HELPER', 'Helper'),
    )
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name='profile')
    role = models.CharField(max_length=10, choices=ROLE_CHOICES, default='HELPER')
    shops = models.ManyToManyField(Shop, blank=True)

    def __str__(self):
        return f"{self.user.username} ({self.role})"


class Party(models.Model):
    """Customers & Udhaar (Khata) Management"""
    shop = models.ForeignKey(Shop, on_delete=models.CASCADE, related_name='parties')
    name = models.CharField(max_length=150)
    phone = models.CharField(max_length=15, blank=True)
    balance_due = models.DecimalField(max_digits=12, decimal_places=2, default=0)  # Udhaar amount
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.name} (Due: ₹{self.balance_due})"


class Product(models.Model):
    shop = models.ForeignKey(Shop, on_delete=models.CASCADE, related_name='products')
    name = models.CharField(max_length=200)
    category = models.CharField(max_length=100, blank=True, default='General')
    image = models.ImageField(upload_to='products/', blank=True, null=True)
    cost_price = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    selling_price = models.DecimalField(max_digits=10, decimal_places=2)
    min_selling_price = models.DecimalField(max_digits=10, decimal_places=2, blank=True, null=True)
    quantity = models.PositiveIntegerField(default=0)
    low_stock_limit = models.PositiveIntegerField(default=5)
    rack_location = models.CharField(max_length=100, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    @property
    def is_low_stock(self):
        return self.quantity <= self.low_stock_limit

    def __str__(self):
        return f"{self.name} ({self.shop.name})"


class Sale(models.Model):
    PAYMENT_MODES = (
        ('CASH', 'Cash'),
        ('UPI', 'UPI / Online'),
        ('CREDIT', 'Credit (Udhaar)'),
    )
    shop = models.ForeignKey(Shop, on_delete=models.CASCADE, related_name='sales')
    party = models.ForeignKey(Party, on_delete=models.SET_NULL, null=True, blank=True, related_name='sales')
    sold_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)
    customer_name = models.CharField(max_length=150, blank=True, default="Walk-in Customer")
    customer_phone = models.CharField(max_length=15, blank=True)
    payment_mode = models.CharField(max_length=10, choices=PAYMENT_MODES, default='CASH')
    subtotal = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    discount = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    gst_percent = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    total_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    amount_paid = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    total_profit = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    @property
    def balance_due(self):
        return self.total_amount - self.amount_paid

    def __str__(self):
        return f"Invoice #{self.id} - {self.shop.name} - ₹{self.total_amount}"


class SaleItem(models.Model):
    sale = models.ForeignKey(Sale, on_delete=models.CASCADE, related_name='items')
    product = models.ForeignKey(Product, on_delete=models.SET_NULL, null=True)
    product_name = models.CharField(max_length=200)
    quantity = models.PositiveIntegerField(default=1)
    selling_price = models.DecimalField(max_digits=10, decimal_places=2)
    cost_price = models.DecimalField(max_digits=10, decimal_places=2, default=0)

    @property
    def line_total(self):
        return self.selling_price * self.quantity

    def __str__(self):
        return f"{self.product_name} x {self.quantity}"