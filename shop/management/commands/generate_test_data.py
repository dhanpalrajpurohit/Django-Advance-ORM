import random
from decimal import Decimal
from django.core.management.base import BaseCommand
from django.contrib.auth.models import User
from faker import Faker
from shop.models import Category, Product, Customer, Order, OrderItem

fake = Faker()


class Command(BaseCommand):
    help = 'Generate test data for the e-commerce application'

    def add_arguments(self, parser):
        parser.add_argument(
            '--categories',
            type=int,
            default=10,
            help='Number of categories to create'
        )
        parser.add_argument(
            '--products',
            type=int,
            default=100,
            help='Number of products to create'
        )
        parser.add_argument(
            '--customers',
            type=int,
            default=50,
            help='Number of customers to create'
        )
        parser.add_argument(
            '--orders',
            type=int,
            default=200,
            help='Number of orders to create'
        )

    def handle(self, *args, **options):
        self.stdout.write('Generating test data...')

        # Clear existing data (optional)
        self.stdout.write('Clearing existing data...')
        OrderItem.objects.all().delete()
        Order.objects.all().delete()
        Product.objects.all().delete()
        Category.objects.all().delete()
        Customer.objects.all().delete()
        User.objects.exclude(is_superuser=True).delete()

        # Create Categories
        self.stdout.write('Creating categories...')
        categories = self.create_categories(options['categories'])
        self.stdout.write(self.style.SUCCESS(f'Created {len(categories)} categories'))

        # Create Products
        self.stdout.write('Creating products...')
        products = self.create_products(options['products'], categories)
        self.stdout.write(self.style.SUCCESS(f'Created {len(products)} products'))

        # Create Customers
        self.stdout.write('Creating customers...')
        customers = self.create_customers(options['customers'])
        self.stdout.write(self.style.SUCCESS(f'Created {len(customers)} customers'))

        # Create Orders
        self.stdout.write('Creating orders...')
        orders = self.create_orders(options['orders'], customers, products)
        self.stdout.write(self.style.SUCCESS(f'Created {len(orders)} orders'))

        self.stdout.write(self.style.SUCCESS('Test data generation completed!'))

    def create_categories(self, count):
        """Create categories with some having parent relationships"""
        category_names = [
            'Electronics', 'Clothing', 'Books', 'Home & Garden', 'Sports',
            'Toys & Games', 'Health & Beauty', 'Automotive', 'Food & Beverages',
            'Office Supplies', 'Pet Supplies', 'Music & Instruments',
            'Jewelry', 'Baby Products', 'Arts & Crafts'
        ]
        
        categories = []
        parent_categories = []
        
        # Create parent categories
        for i in range(min(count // 2, len(category_names))):
            category = Category.objects.create(
                name=category_names[i],
                description=fake.paragraph()
            )
            categories.append(category)
            parent_categories.append(category)
        
        # Create subcategories
        remaining = count - len(categories)
        for i in range(remaining):
            parent = random.choice(parent_categories) if parent_categories else None
            category = Category.objects.create(
                name=f"{parent.name if parent else ''} {fake.word().title()}",
                description=fake.paragraph(),
                parent=parent
            )
            categories.append(category)
        
        return categories

    def create_products(self, count, categories):
        """Create products with realistic data"""
        products = []
        
        product_adjectives = ['Premium', 'Deluxe', 'Professional', 'Compact', 
                             'Portable', 'Advanced', 'Classic', 'Modern']
        product_types = ['Widget', 'Gadget', 'Device', 'Tool', 'Kit', 
                        'Set', 'System', 'Equipment']
        
        for _ in range(count):
            cost = Decimal(str(round(random.uniform(5, 200), 2)))
            markup = Decimal(str(random.uniform(1.2, 2.5)))
            price = (cost * markup).quantize(Decimal('0.01'))
            
            product = Product.objects.create(
                name=f"{random.choice(product_adjectives)} {random.choice(product_types)} {fake.word().title()}",
                description=fake.paragraph(nb_sentences=5),
                price=price,
                cost=cost,
                stock=random.randint(0, 200),
                category=random.choice(categories),
                is_active=random.choice([True, True, True, False])  # 75% active
            )
            products.append(product)
        
        return products

    def create_customers(self, count):
        """Create customers with user accounts"""
        customers = []
        cities = ['New York', 'Los Angeles', 'Chicago', 'Houston', 'Phoenix',
                 'Philadelphia', 'San Antonio', 'San Diego', 'Dallas', 'San Jose']
        countries = ['USA', 'Canada', 'UK', 'Australia', 'Germany']
        
        for i in range(count):
            # Create user
            username = fake.user_name() + str(i)
            user = User.objects.create_user(
                username=username,
                email=fake.email(),
                first_name=fake.first_name(),
                last_name=fake.last_name(),
                password='testpass123'
            )
            
            # Create customer
            customer = Customer.objects.create(
                user=user,
                phone=fake.phone_number(),
                address=fake.street_address(),
                city=random.choice(cities),
                country=random.choice(countries)
            )
            customers.append(customer)
        
        return customers

    def create_orders(self, count, customers, products):
        """Create orders with order items"""
        orders = []
        statuses = ['pending', 'processing', 'shipped', 'delivered', 'cancelled']
        status_weights = [10, 15, 20, 50, 5]  # 50% delivered
        
        for _ in range(count):
            customer = random.choice(customers)
            status = random.choices(statuses, weights=status_weights)[0]
            
            # Create order
            order = Order.objects.create(
                customer=customer,
                status=status,
                notes=fake.sentence() if random.random() > 0.7 else ''
            )
            
            # Add 1-5 items to order
            num_items = random.randint(1, 5)
            total_amount = Decimal('0')
            
            selected_products = random.sample(products, min(num_items, len(products)))
            
            for product in selected_products:
                quantity = random.randint(1, 5)
                price = product.price
                
                OrderItem.objects.create(
                    order=order,
                    product=product,
                    quantity=quantity,
                    price=price
                )
                
                total_amount += price * quantity
            
            # Update order total
            order.total_amount = total_amount
            order.save()
            
            orders.append(order)
        
        return orders