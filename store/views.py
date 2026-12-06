import csv
import io
import json
from decimal import Decimal
from django.shortcuts import render, redirect, get_object_or_404
from django.db.models import Q, Sum
from django.utils import timezone
from .models import Shop, Party, Product, Sale, SaleItem
from django.conf import settings
from google import genai
from google.genai import types
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.models import User

def get_shop_context(request):
    shops = Shop.objects.all()
    shop_id = request.GET.get('shop') or request.session.get('active_shop_id')
    active_shop = None

    if shop_id:
        active_shop = Shop.objects.filter(id=shop_id).first()
    if not active_shop and shops.exists():
        active_shop = shops.first()

    if active_shop:
        request.session['active_shop_id'] = active_shop.id

    return shops, active_shop


def dashboard(request):
    shops, active_shop = get_shop_context(request)
    today = timezone.now().date()

    today_sales = Decimal('0.00')
    today_profit = Decimal('0.00')
    total_udhaar = Decimal('0.00')
    low_stock_products = []
    recent_sales = []

    if active_shop:
        today_qs = Sale.objects.filter(shop=active_shop, created_at__date=today)
        today_sales = today_qs.aggregate(total=Sum('total_amount'))['total'] or Decimal('0.00')
        today_profit = today_qs.aggregate(total=Sum('total_profit'))['total'] or Decimal('0.00')
        total_udhaar = Party.objects.filter(shop=active_shop).aggregate(total=Sum('balance_due'))['total'] or Decimal('0.00')

        all_products = Product.objects.filter(shop=active_shop)
        low_stock_products = [p for p in all_products if p.is_low_stock][:6]
        recent_sales = Sale.objects.filter(shop=active_shop).order_by('-created_at')[:6]

    context = {
        'shops': shops,
        'active_shop': active_shop,
        'active_page': 'dashboard',
        'today_sales': today_sales,
        'today_profit': today_profit,
        'total_udhaar': total_udhaar,
        'low_stock_products': low_stock_products,
        'recent_sales': recent_sales,
    }
    return render(request, 'store/dashboard.html', context)


def inventory(request):
    shops, active_shop = get_shop_context(request)
    query = request.GET.get('q', '').strip()
    products = Product.objects.none()
    low_stock_count = 0

    if active_shop:
        products = Product.objects.filter(shop=active_shop).order_by('-updated_at')
        low_stock_count = sum(1 for p in products if p.is_low_stock)
        if query:
            products = products.filter(
                Q(name__icontains=query) | Q(rack_location__icontains=query) | Q(category__icontains=query)
            )

    context = {
        'shops': shops,
        'active_shop': active_shop,
        'active_page': 'inventory',
        'products': products,
        'query': query,
        'low_stock_count': low_stock_count,
    }
    return render(request, 'store/inventory.html', context)


def pos_billing(request):
    shops, active_shop = get_shop_context(request)

    if request.method == 'POST' and active_shop:
        cart_json = request.POST.get('cart_data', '[]')
        cart_items = json.loads(cart_json)

        customer_name = request.POST.get('customer_name', '').strip() or 'Walk-in Customer'
        customer_phone = request.POST.get('customer_phone', '').strip()
        payment_mode = request.POST.get('payment_mode', 'CASH')
        discount = Decimal(request.POST.get('discount') or 0)
        gst_percent = Decimal(request.POST.get('gst_percent') or 0)

        if cart_items:
            subtotal = Decimal('0.00')
            total_profit = Decimal('0.00')

            for item in cart_items:
                prod = Product.objects.filter(id=item['id'], shop=active_shop).first()
                qty = int(item['qty'])
                if prod and qty > 0:
                    subtotal += prod.selling_price * qty
                    total_profit += (prod.selling_price - prod.cost_price) * qty

            after_discount = max(Decimal('0.00'), subtotal - discount)
            gst_amount = (after_discount * gst_percent) / Decimal('100')
            total_amount = after_discount + gst_amount
            amount_paid = Decimal('0.00') if payment_mode == 'CREDIT' else total_amount

            # Party (Customer) create ya update karo agar phone ya Credit hai
            party = None
            if customer_phone or payment_mode == 'CREDIT':
                party, _ = Party.objects.get_or_create(
                    shop=active_shop,
                    name=customer_name,
                    defaults={'phone': customer_phone}
                )
                if customer_phone and not party.phone:
                    party.phone = customer_phone
                if payment_mode == 'CREDIT':
                    party.balance_due += total_amount
                party.save()

            sale = Sale.objects.create(
                shop=active_shop,
                party=party,
                sold_by=request.user if request.user.is_authenticated else None,
                customer_name=customer_name,
                customer_phone=customer_phone,
                payment_mode=payment_mode,
                subtotal=subtotal,
                discount=discount,
                gst_percent=gst_percent,
                total_amount=total_amount,
                amount_paid=amount_paid,
                total_profit=total_profit,
            )

            for item in cart_items:
                prod = Product.objects.filter(id=item['id'], shop=active_shop).first()
                qty = int(item['qty'])
                if prod and qty > 0:
                    SaleItem.objects.create(
                        sale=sale,
                        product=prod,
                        product_name=prod.name,
                        quantity=qty,
                        selling_price=prod.selling_price,
                        cost_price=prod.cost_price,
                    )
                    prod.quantity = max(0, prod.quantity - qty)
                    prod.save()

            return redirect('receipt', sale_id=sale.id)

    products = Product.objects.filter(shop=active_shop, quantity__gt=0).order_by('name') if active_shop else []
    parties_list = Party.objects.filter(shop=active_shop).order_by('name') if active_shop else []

    context = {
        'shops': shops,
        'active_shop': active_shop,
        'active_page': 'pos',
        'products': products,
        'parties': parties_list,
    }
    return render(request, 'store/pos.html', context)


def parties(request):
    shops, active_shop = get_shop_context(request)
    parties_list = Party.objects.filter(shop=active_shop).order_by('-balance_due', 'name') if active_shop else []
    total_due = sum(p.balance_due for p in parties_list)

    context = {
        'shops': shops,
        'active_shop': active_shop,
        'active_page': 'parties',
        'parties': parties_list,
        'total_due': total_due,
    }
    return render(request, 'store/parties.html', context)


def collect_payment(request, party_id):
    if request.method == 'POST':
        party = get_object_or_404(Party, id=party_id)
        amount = Decimal(request.POST.get('amount') or 0)
        if amount > 0:
            party.balance_due = max(Decimal('0.00'), party.balance_due - amount)
            party.save()
    return redirect('parties')


def sales_history(request):
    shops, active_shop = get_shop_context(request)
    sales = Sale.objects.filter(shop=active_shop).order_by('-created_at') if active_shop else []

    context = {
        'shops': shops,
        'active_shop': active_shop,
        'active_page': 'sales',
        'sales': sales,
    }
    return render(request, 'store/sales.html', context)


def receipt(request, sale_id):
    sale = get_object_or_404(Sale, id=sale_id)
    return render(request, 'store/receipt.html', {'sale': sale})


def add_shop(request):
    if request.method == 'POST':
        name = request.POST.get('name', '').strip()
        address = request.POST.get('address', '').strip()
        phone = request.POST.get('phone', '').strip()
        gst_number = request.POST.get('gst_number', '').strip()
        if name:
            shop = Shop.objects.create(name=name, address=address, phone=phone, gst_number=gst_number)
            request.session['active_shop_id'] = shop.id
    return redirect('dashboard')


def add_product(request):
    if request.method == 'POST':
        shop_id = request.POST.get('shop_id')
        shop = get_object_or_404(Shop, id=shop_id)
        name = request.POST.get('name', '').strip()
        category = request.POST.get('category', '').strip() or 'General'
        cost_price = request.POST.get('cost_price') or 0
        selling_price = request.POST.get('selling_price') or 0
        quantity = request.POST.get('quantity') or 0
        low_stock_limit = request.POST.get('low_stock_limit') or 5
        rack_location = request.POST.get('rack_location', '').strip()
        image = request.FILES.get('image')

        if name:
            Product.objects.create(
                shop=shop,
                name=name,
                category=category,
                cost_price=cost_price,
                selling_price=selling_price,
                quantity=quantity,
                low_stock_limit=low_stock_limit,
                rack_location=rack_location,
                image=image,
            )
    return redirect('inventory')


def bulk_upload(request):
    if request.method == 'POST':
        shop_id = request.POST.get('shop_id')
        shop = get_object_or_404(Shop, id=shop_id)
        csv_file = request.FILES.get('csv_file')

        if csv_file and csv_file.name.endswith('.csv'):
            decoded = csv_file.read().decode('utf-8-sig')
            reader = csv.DictReader(io.StringIO(decoded))
            for row in reader:
                name = (row.get('name') or '').strip()
                if name:
                    Product.objects.create(
                        shop=shop,
                        name=name,
                        category=(row.get('category') or 'General').strip(),
                        selling_price=Decimal(row.get('selling_price') or 0),
                        cost_price=Decimal(row.get('cost_price') or 0),
                        quantity=int(row.get('quantity') or 0),
                        rack_location=(row.get('rack_location') or '').strip(),
                    )
    return redirect('inventory')

def ai_scanner(request):
    shops, active_shop = get_shop_context(request)
    extracted_items = []
    error_msg = None
    success_msg = None

    if request.method == 'POST' and active_shop:
        action = request.POST.get('action')

        # 1. Bill Photo Scan karna (Gemini AI)
        if action == 'scan' and request.FILES.get('bill_image'):
            api_key = getattr(settings, 'GEMINI_API_KEY', '')
            if not api_key or api_key == 'YAHAN_APNI_KEY_PASTE_KARO':
                error_msg = "Please add your GEMINI_API_KEY in config/settings.py first."
            else:
                try:
                    img_file = request.FILES['bill_image']
                    img_bytes = img_file.read()
                    client = genai.Client(api_key=api_key)

                    prompt = (
                        "You are an Indian retail inventory assistant. Read this wholesale bill/invoice image "
                        "and extract all purchased products as a JSON array. Each object must have: "
                        "'name' (string), 'quantity' (integer, default 1), 'cost_price' (number, per unit rate), "
                        "and 'selling_price' (number, suggest ~20% margin over cost_price). "
                        "Return ONLY valid JSON array, no markdown or extra text."
                    )

                    response = client.models.generate_content(
                        model='gemini-2.5-flash',
                        contents=[
                            types.Part.from_bytes(data=img_bytes, mime_type=img_file.content_type),
                            prompt,
                        ],
                    )

                    raw_text = response.text.strip()
                    if raw_text.startswith('```'):
                        raw_text = raw_text.split('\n', 1)[1].rsplit('```', 1)[0].strip()
                    extracted_items = json.loads(raw_text)
                except Exception as e:
                    error_msg = f"AI Scan failed: {str(e)}"

        # 2. Scanned Items ko Inventory mein Save/Update karna
        elif action == 'save':
            names = request.POST.getlist('name')
            qtys = request.POST.getlist('quantity')
            costs = request.POST.getlist('cost_price')
            sellings = request.POST.getlist('selling_price')

            added_count = 0
            for n, q, c, s in zip(names, qtys, costs, sellings):
                n = n.strip()
                if not n:
                    continue
                qty_val = int(q or 0)
                cost_val = Decimal(c or 0)
                sell_val = Decimal(s or 0)

                prod, created = Product.objects.get_or_create(
                    shop=active_shop,
                    name__iexact=n,
                    defaults={
                        'name': n,
                        'quantity': qty_val,
                        'cost_price': cost_val,
                        'selling_price': sell_val,
                    }
                )
                if not created:
                    prod.quantity += qty_val
                    if cost_val > 0:
                        prod.cost_price = cost_val
                    if sell_val > 0:
                        prod.selling_price = sell_val
                    prod.save()
                added_count += 1

            success_msg = f"✅ {added_count} items successfully added/updated in {active_shop.name}!"

    context = {
        'shops': shops,
        'active_shop': active_shop,
        'active_page': 'ai_scanner',
        'extracted_items': extracted_items,
        'error_msg': error_msg,
        'success_msg': success_msg,
    }
    return render(request, 'store/ai_scanner.html', context)
def price_finder(request):
    shops, active_shop = get_shop_context(request)
    matched_products = []
    detected_label = ""
    error_msg = None

    if active_shop:
        all_products = list(Product.objects.filter(shop=active_shop))

        if request.method == 'POST':
            # 1. Photo se Price, Rack & Stock dhundhna (Gemini AI)
            if request.FILES.get('product_image'):
                api_key = getattr(settings, 'GEMINI_API_KEY', '')
                if not api_key or api_key == 'YAHAN_APNI_KEY_PASTE_KARO':
                    error_msg = "Please add your GEMINI_API_KEY in config/settings.py first."
                else:
                    try:
                        img_file = request.FILES['product_image']
                        img_bytes = img_file.read()
                        client = genai.Client(api_key=api_key)

                        inventory_list = [
                            {"id": p.id, "name": p.name, "category": p.category}
                            for p in all_products
                        ]

                        prompt = (
                            f"Identify the retail/hardware/auto-parts product shown in this image. "
                            f"Also match it against this shop inventory list: {json.dumps(inventory_list)}. "
                            f"Return ONLY a JSON object with: "
                            f"'identified_name' (short item name) and "
                            f"'matched_ids' (list of matching integer product IDs from the inventory list, empty list if no match)."
                        )

                        response = client.models.generate_content(
                            model='gemini-2.5-flash',
                            contents=[
                                types.Part.from_bytes(data=img_bytes, mime_type=img_file.content_type),
                                prompt,
                            ],
                        )

                        raw_text = response.text.strip()
                        if raw_text.startswith('```'):
                            raw_text = raw_text.split('\n', 1)[1].rsplit('```', 1)[0].strip()
                        result = json.loads(raw_text)

                        detected_label = result.get('identified_name', 'Unknown Item')
                        matched_ids = result.get('matched_ids', [])
                        matched_products = [p for p in all_products if p.id in matched_ids]

                        if not matched_products and detected_label:
                            first_word = detected_label.split()[0].lower()
                            matched_products = [p for p in all_products if first_word in p.name.lower()]

                    except Exception as e:
                        error_msg = f"Photo scan failed: {str(e)}"

            # 2. Product Name se Price, Rack & Stock dhundhna
            elif request.POST.get('search_name'):
                detected_label = request.POST.get('search_name', '').strip()
                matched_products = [
                    p for p in all_products
                    if detected_label.lower() in p.name.lower() or detected_label.lower() in p.category.lower()
                ]

    context = {
        'shops': shops,
        'active_shop': active_shop,
        'active_page': 'price_finder',
        'matched_products': matched_products,
        'detected_label': detected_label,
        'error_msg': error_msg,
    }
    return render(request, 'store/price_finder.html', context)
def user_login(request):
    error = None
    if request.method == 'POST':
        username = request.POST.get('username', '').strip()
        password = request.POST.get('password', '').strip()
        user = authenticate(request, username=username, password=password)
        if user is not None:
            login(request, user)
            return redirect('dashboard')
        else:
            error = "Invalid username or password. Please try again."
    return render(request, 'store/login.html', {'error': error})


def user_register(request):
    error = None
    if request.method == 'POST':
        full_name = request.POST.get('full_name', '').strip()
        username = request.POST.get('username', '').strip()
        password = request.POST.get('password', '').strip()
        role = request.POST.get('role', 'owner')

        if User.objects.filter(username=username).exists():
            error = "This username is already taken. Choose another one."
        elif username and password:
            user = User.objects.create_user(
                username=username,
                password=password,
                first_name=full_name
            )
            if role == 'owner':
                user.is_staff = True
                user.is_superuser = True
                user.save()
            login(request, user)
            return redirect('dashboard')
    return render(request, 'store/register.html', {'error': error})


def user_logout(request):
    logout(request)
    return redirect('user_login')