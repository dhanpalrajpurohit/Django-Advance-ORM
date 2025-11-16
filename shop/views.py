from rest_framework import viewsets, status
from rest_framework.decorators import action
from rest_framework.response import Response
from django.db.models import (
    Count, Sum, Avg, Max, Min, F, Q, Case, When, Value,
    DecimalField, IntegerField, CharField, OuterRef, Subquery, Exists
)
from django.db.models.functions import (
    TruncDate, TruncMonth, Concat, Round, ExtractYear, ExtractMonth
)
from datetime import datetime, timedelta
from django_filters.rest_framework import DjangoFilterBackend
from rest_framework.filters import SearchFilter, OrderingFilter

from .models import Category, Product, Customer, Order, OrderItem
from .serializers import (
    CategorySerializer, ProductListSerializer, ProductDetailSerializer,
    CustomerSerializer, OrderListSerializer, OrderDetailSerializer
)


class CategoryViewSet(viewsets.ReadOnlyModelViewSet):
    """
    API endpoint for categories with subcategories and product counts.
    
    Features:
    - List all categories with product counts
    - Prefetch subcategories to avoid N+1 queries
    - Filter by parent category
    """
    queryset = Category.objects.all()
    serializer_class = CategorySerializer
    filter_backends = [DjangoFilterBackend, SearchFilter, OrderingFilter]
    filterset_fields = ['parent']
    search_fields = ['name', 'description']
    ordering_fields = ['name', 'created_at']

    def get_queryset(self):
        # Annotate with product count and prefetch subcategories
        return Category.objects.annotate(
            product_count=Count('products', filter=Q(products__is_active=True))
        ).prefetch_related('subcategories')

    @action(detail=False, methods=['get'])
    def with_products(self, request):
        """Get categories with their active products"""
        categories = Category.objects.prefetch_related(
            'products'
        ).annotate(
            product_count=Count('products', filter=Q(products__is_active=True)),
            avg_price=Avg('products__price', filter=Q(products__is_active=True))
        ).filter(product_count__gt=0)
        
        serializer = self.get_serializer(categories, many=True)
        return Response(serializer.data)


class ProductViewSet(viewsets.ReadOnlyModelViewSet):
    """
    API endpoint for products with advanced filtering and aggregations.
    
    Features:
    - Search by name and description
    - Filter by category, price range, stock status
    - Sort by various fields
    - Detailed product statistics
    """
    filter_backends = [DjangoFilterBackend, SearchFilter, OrderingFilter]
    filterset_fields = ['category', 'is_active']
    search_fields = ['name', 'description']
    ordering_fields = ['name', 'price', 'stock', 'created_at']

    def get_queryset(self):
        queryset = Product.objects.select_related('category').annotate(
            profit_margin=Round(
                ((F('price') - F('cost')) / F('price')) * 100,
                2
            )
        )
        
        # Filter by price range
        min_price = self.request.query_params.get('min_price')
        max_price = self.request.query_params.get('max_price')
        
        if min_price:
            queryset = queryset.filter(price__gte=min_price)
        if max_price:
            queryset = queryset.filter(price__lte=max_price)
        
        # Filter by stock status
        stock_status = self.request.query_params.get('stock_status')
        if stock_status == 'in_stock':
            queryset = queryset.filter(stock__gt=0)
        elif stock_status == 'out_of_stock':
            queryset = queryset.filter(stock=0)
        elif stock_status == 'low_stock':
            queryset = queryset.filter(stock__gt=0, stock__lte=10)
        
        return queryset

    def get_serializer_class(self):
        if self.action == 'retrieve':
            return ProductDetailSerializer
        return ProductListSerializer

    def retrieve(self, request, *args, **kwargs):
        # Add order statistics for product detail
        product = self.get_object()
        product = Product.objects.filter(pk=product.pk).annotate(
            times_ordered=Count('orderitem'),
            total_sold=Sum('orderitem__quantity'),
            profit_margin=Round(
                ((F('price') - F('cost')) / F('price')) * 100,
                2
            )
        ).first()
        
        serializer = self.get_serializer(product)
        return Response(serializer.data)

    @action(detail=False, methods=['get'])
    def by_price_category(self, request):
        """Categorize products by price range"""
        products = Product.objects.annotate(
            price_category=Case(
                When(price__lt=20, then=Value('Budget')),
                When(price__lt=50, then=Value('Mid-range')),
                When(price__lt=100, then=Value('Premium')),
                default=Value('Luxury'),
                output_field=CharField()
            )
        ).values('price_category').annotate(
            count=Count('id'),
            avg_price=Avg('price'),
            total_stock=Sum('stock')
        ).order_by('price_category')
        
        return Response(products)

    @action(detail=False, methods=['get'])
    def top_sellers(self, request):
        """Get top selling products"""
        limit = int(request.query_params.get('limit', 10))
        
        products = Product.objects.annotate(
            times_ordered=Count('orderitem'),
            total_sold=Sum('orderitem__quantity'),
            revenue=Sum(F('orderitem__quantity') * F('orderitem__price'))
        ).filter(times_ordered__gt=0).order_by('-total_sold')[:limit]
        
        serializer = ProductDetailSerializer(products, many=True)
        return Response(serializer.data)

    @action(detail=False, methods=['get'])
    def low_stock(self, request):
        """Get products with low stock"""
        threshold = int(request.query_params.get('threshold', 10))
        
        products = Product.objects.filter(
            stock__gt=0,
            stock__lte=threshold,
            is_active=True
        ).select_related('category').order_by('stock')
        
        serializer = ProductListSerializer(products, many=True)
        return Response(serializer.data)

    @action(detail=False, methods=['get'])
    def never_ordered(self, request):
        """Get products that have never been ordered"""
        has_been_ordered = OrderItem.objects.filter(product=OuterRef('pk'))
        
        products = Product.objects.annotate(
            been_ordered=Exists(has_been_ordered)
        ).filter(been_ordered=False, is_active=True)
        
        serializer = ProductListSerializer(products, many=True)
        return Response(serializer.data)

    @action(detail=False, methods=['get'])
    def profit_analysis(self, request):
        """Analyze product profitability"""
        products = Product.objects.annotate(
            profit_margin=Round(
                ((F('price') - F('cost')) / F('price')) * 100,
                2
            ),
            potential_profit=F('stock') * (F('price') - F('cost')),
            times_sold=Count('orderitem')
        ).values(
            'id', 'name', 'price', 'cost', 'stock', 
            'profit_margin', 'potential_profit', 'times_sold'
        ).order_by('-profit_margin')
        
        return Response(products)


class CustomerViewSet(viewsets.ReadOnlyModelViewSet):
    """
    API endpoint for customers with order statistics.
    
    Features:
    - List customers with order counts and total spent
    - Customer purchase analysis
    - VIP customer identification
    """
    serializer_class = CustomerSerializer
    filter_backends = [DjangoFilterBackend, SearchFilter, OrderingFilter]
    search_fields = ['user__username', 'user__email', 'city', 'country']
    ordering_fields = ['created_at', 'total_spent', 'total_orders']

    def get_queryset(self):
        return Customer.objects.select_related('user').annotate(
            total_orders=Count('orders'),
            total_spent=Sum(
                'orders__total_amount',
                filter=Q(orders__status='delivered')
            )
        )

    @action(detail=True, methods=['get'])
    def analysis(self, request, pk=None):
        """Detailed customer behavior analysis"""
        customer = self.get_object()
        
        # Aggregate order statistics
        customer_stats = Customer.objects.filter(pk=pk).annotate(
            total_orders=Count('orders'),
            completed_orders=Count('orders', filter=Q(orders__status='delivered')),
            cancelled_orders=Count('orders', filter=Q(orders__status='cancelled')),
            pending_orders=Count('orders', filter=Q(orders__status='pending')),
            total_spent=Sum('orders__total_amount', filter=Q(orders__status='delivered')),
            avg_order_value=Avg('orders__total_amount', filter=Q(orders__status='delivered'))
        ).first()
        
        # Get favorite categories
        favorite_categories = Category.objects.filter(
            products__orderitem__order__customer=customer
        ).annotate(
            purchase_count=Count('products__orderitem')
        ).values('id', 'name', 'purchase_count').order_by('-purchase_count')[:5]
        
        # Get frequently bought products
        favorite_products = Product.objects.filter(
            orderitem__order__customer=customer
        ).annotate(
            times_purchased=Count('orderitem'),
            total_quantity=Sum('orderitem__quantity')
        ).values(
            'id', 'name', 'times_purchased', 'total_quantity'
        ).order_by('-times_purchased')[:10]
        
        # Calculate customer lifetime value
        days_active = (datetime.now().date() - customer.created_at.date()).days
        
        return Response({
            'customer': CustomerSerializer(customer).data,
            'statistics': {
                'days_active': days_active,
                'total_orders': customer_stats.total_orders,
                'completed_orders': customer_stats.completed_orders,
                'cancelled_orders': customer_stats.cancelled_orders,
                'pending_orders': customer_stats.pending_orders,
                'total_spent': customer_stats.total_spent or 0,
                'avg_order_value': customer_stats.avg_order_value or 0,
            },
            'favorite_categories': list(favorite_categories),
            'favorite_products': list(favorite_products),
        })

    @action(detail=False, methods=['get'])
    def vip_customers(self, request):
        """Get VIP customers (high spending)"""
        min_spent = request.query_params.get('min_spent', 1000)
        
        customers = Customer.objects.annotate(
            total_spent=Sum('orders__total_amount', filter=Q(orders__status='delivered')),
            order_count=Count('orders', filter=Q(orders__status='delivered'))
        ).filter(
            total_spent__gte=min_spent
        ).select_related('user').order_by('-total_spent')
        
        serializer = self.get_serializer(customers, many=True)
        return Response(serializer.data)

    @action(detail=False, methods=['get'])
    def by_status(self, request):
        """Categorize customers by their spending level"""
        customers = Customer.objects.annotate(
            total_spent=Sum('orders__total_amount', filter=Q(orders__status='delivered')),
            vip_status=Case(
                When(total_spent__gte=1000, then=Value('VIP')),
                When(total_spent__gte=500, then=Value('Premium')),
                When(total_spent__gte=100, then=Value('Regular')),
                default=Value('New'),
                output_field=CharField()
            )
        ).values('vip_status').annotate(
            count=Count('id'),
            total_revenue=Sum('total_spent')
        ).order_by('-total_revenue')
        
        return Response(customers)


class OrderViewSet(viewsets.ReadOnlyModelViewSet):
    """
    API endpoint for orders with advanced filtering and analytics.
    
    Features:
    - Filter by status, date range, customer
    - Order statistics and trends
    - Revenue analysis
    """
    filter_backends = [DjangoFilterBackend, SearchFilter, OrderingFilter]
    filterset_fields = ['status', 'customer']
    search_fields = ['customer__user__username', 'notes']
    ordering_fields = ['created_at', 'total_amount']

    def get_queryset(self):
        queryset = Order.objects.select_related(
            'customer__user'
        ).prefetch_related('items__product')
        
        # Filter by date range
        start_date = self.request.query_params.get('start_date')
        end_date = self.request.query_params.get('end_date')
        
        if start_date:
            queryset = queryset.filter(created_at__gte=start_date)
        if end_date:
            queryset = queryset.filter(created_at__lte=end_date)
        
        return queryset

    def get_serializer_class(self):
        if self.action == 'retrieve':
            return OrderDetailSerializer
        return OrderListSerializer

    def list(self, request, *args, **kwargs):
        queryset = self.filter_queryset(self.get_queryset())
        
        # Add item count annotation
        queryset = queryset.annotate(
            item_count=Count('items')
        )
        
        page = self.paginate_queryset(queryset)
        if page is not None:
            serializer = self.get_serializer(page, many=True)
            return self.get_paginated_response(serializer.data)

        serializer = self.get_serializer(queryset, many=True)
        return Response(serializer.data)

    @action(detail=False, methods=['get'])
    def statistics(self, request):
        """Get overall order statistics"""
        today = datetime.now().date()
        last_30_days = today - timedelta(days=30)
        last_7_days = today - timedelta(days=7)
        
        stats = {
            'total_orders': Order.objects.count(),
            'pending_orders': Order.objects.filter(status='pending').count(),
            'processing_orders': Order.objects.filter(status='processing').count(),
            'shipped_orders': Order.objects.filter(status='shipped').count(),
            'delivered_orders': Order.objects.filter(status='delivered').count(),
            'cancelled_orders': Order.objects.filter(status='cancelled').count(),
            
            'total_revenue': Order.objects.filter(
                status='delivered'
            ).aggregate(total=Sum('total_amount'))['total'] or 0,
            
            'pending_revenue': Order.objects.filter(
                status__in=['pending', 'processing']
            ).aggregate(total=Sum('total_amount'))['total'] or 0,
            
            'avg_order_value': Order.objects.filter(
                status='delivered'
            ).aggregate(avg=Avg('total_amount'))['avg'] or 0,
            
            'last_30_days': {
                'orders': Order.objects.filter(created_at__gte=last_30_days).count(),
                'revenue': Order.objects.filter(
                    created_at__gte=last_30_days,
                    status='delivered'
                ).aggregate(total=Sum('total_amount'))['total'] or 0,
            },
            
            'last_7_days': {
                'orders': Order.objects.filter(created_at__gte=last_7_days).count(),
                'revenue': Order.objects.filter(
                    created_at__gte=last_7_days,
                    status='delivered'
                ).aggregate(total=Sum('total_amount'))['total'] or 0,
            }
        }
        
        return Response(stats)

    @action(detail=False, methods=['get'])
    def daily_trends(self, request):
        """Get daily order trends"""
        days = int(request.query_params.get('days', 30))
        start_date = datetime.now().date() - timedelta(days=days)
        
        trends = Order.objects.filter(
            created_at__gte=start_date
        ).annotate(
            date=TruncDate('created_at')
        ).values('date').annotate(
            order_count=Count('id'),
            total_revenue=Sum('total_amount', filter=Q(status='delivered')),
            avg_order_value=Avg('total_amount')
        ).order_by('date')
        
        return Response(trends)

    @action(detail=False, methods=['get'])
    def monthly_trends(self, request):
        """Get monthly order trends"""
        months = int(request.query_params.get('months', 12))
        start_date = datetime.now().date() - timedelta(days=months*30)
        
        trends = Order.objects.filter(
            created_at__gte=start_date
        ).annotate(
            month=TruncMonth('created_at')
        ).values('month').annotate(
            order_count=Count('id'),
            total_revenue=Sum('total_amount', filter=Q(status='delivered')),
            avg_order_value=Avg('total_amount')
        ).order_by('month')
        
        return Response(trends)

    @action(detail=False, methods=['get'])
    def by_status_summary(self, request):
        """Get order summary grouped by status"""
        summary = Order.objects.values('status').annotate(
            count=Count('id'),
            total_amount=Sum('total_amount'),
            avg_amount=Avg('total_amount')
        ).order_by('-count')
        
        return Response(summary)

    @action(detail=False, methods=['get'])
    def high_value_orders(self, request):
        """Get high value orders"""
        min_amount = request.query_params.get('min_amount', 500)
        
        orders = Order.objects.filter(
            total_amount__gte=min_amount
        ).select_related('customer__user').annotate(
            item_count=Count('items')
        ).order_by('-total_amount')
        
        serializer = self.get_serializer(orders, many=True)
        return Response(serializer.data)


class DashboardViewSet(viewsets.ViewSet):
    """
    Dashboard API endpoint with comprehensive analytics.
    
    Demonstrates:
    - Complex aggregations
    - Multiple query optimizations
    - Window functions
    - Subqueries
    """
    
    @action(detail=False, methods=['get'])
    def overview(self, request):
        """Get complete dashboard overview"""
        today = datetime.now().date()
        last_30_days = today - timedelta(days=30)
        
        # Product Statistics
        product_stats = Product.objects.aggregate(
            total_products=Count('id'),
            active_products=Count('id', filter=Q(is_active=True)),
            total_stock=Sum('stock'),
            avg_price=Avg('price'),
            low_stock_count=Count('id', filter=Q(stock__lte=10, stock__gt=0))
        )
        
        # Order Statistics
        order_stats = Order.objects.aggregate(
            total_orders=Count('id'),
            pending=Count('id', filter=Q(status='pending')),
            processing=Count('id', filter=Q(status='processing')),
            shipped=Count('id', filter=Q(status='shipped')),
            delivered=Count('id', filter=Q(status='delivered')),
            cancelled=Count('id', filter=Q(status='cancelled'))
        )
        
        # Revenue Statistics
        revenue_stats = Order.objects.filter(status='delivered').aggregate(
            total_revenue=Sum('total_amount'),
            avg_order_value=Avg('total_amount'),
            max_order=Max('total_amount'),
            min_order=Min('total_amount')
        )
        
        # Recent Revenue (Last 30 days)
        recent_revenue = Order.objects.filter(
            created_at__gte=last_30_days,
            status='delivered'
        ).aggregate(
            revenue=Sum('total_amount'),
            orders=Count('id')
        )
        
        # Customer Statistics
        customer_stats = Customer.objects.aggregate(
            total_customers=Count('id'),
            active_customers=Count('id', filter=Q(orders__isnull=False))
        )
        
        # Top Products
        top_products = Product.objects.annotate(
            times_sold=Count('orderitem'),
            quantity_sold=Sum('orderitem__quantity'),
            revenue=Sum(F('orderitem__quantity') * F('orderitem__price'))
        ).filter(times_sold__gt=0).order_by('-quantity_sold')[:5].values(
            'id', 'name', 'times_sold', 'quantity_sold', 'revenue'
        )
        
        # Top Customers
        top_customers = Customer.objects.annotate(
            total_spent=Sum('orders__total_amount', filter=Q(orders__status='delivered')),
            order_count=Count('orders')
        ).filter(total_spent__isnull=False).order_by('-total_spent')[:5].values(
            'id', 'user__username', 'total_spent', 'order_count'
        )
        
        return Response({
            'products': product_stats,
            'orders': order_stats,
            'revenue': revenue_stats,
            'recent_performance': recent_revenue,
            'customers': customer_stats,
            'top_products': list(top_products),
            'top_customers': list(top_customers)
        })

    @action(detail=False, methods=['get'])
    def revenue_analysis(self, request):
        """Detailed revenue analysis with trends"""
        # Monthly revenue for last 12 months
        twelve_months_ago = datetime.now().date() - timedelta(days=365)
        
        monthly_revenue = Order.objects.filter(
            created_at__gte=twelve_months_ago,
            status='delivered'
        ).annotate(
            year=ExtractYear('created_at'),
            month=ExtractMonth('created_at')
        ).values('year', 'month').annotate(
            revenue=Sum('total_amount'),
            orders=Count('id'),
            avg_order=Avg('total_amount')
        ).order_by('year', 'month')
        
        # Revenue by category
        category_revenue = Category.objects.annotate(
            revenue=Sum(
                F('products__orderitem__quantity') * F('products__orderitem__price'),
                filter=Q(products__orderitem__order__status='delivered')
            ),
            orders=Count('products__orderitem__order', distinct=True)
        ).filter(revenue__isnull=False).order_by('-revenue').values(
            'id', 'name', 'revenue', 'orders'
        )
        
        # Revenue by customer segment
        customer_segments = Customer.objects.annotate(
            total_spent=Sum('orders__total_amount', filter=Q(orders__status='delivered')),
            segment=Case(
                When(total_spent__gte=1000, then=Value('VIP')),
                When(total_spent__gte=500, then=Value('Premium')),
                When(total_spent__gte=100, then=Value('Regular')),
                default=Value('New'),
                output_field=CharField()
            )
        ).values('segment').annotate(
            customer_count=Count('id'),
            total_revenue=Sum('total_spent'),
            avg_spent=Avg('total_spent')
        ).order_by('-total_revenue')
        
        return Response({
            'monthly_trends': list(monthly_revenue),
            'by_category': list(category_revenue),
            'by_customer_segment': list(customer_segments)
        })

    @action(detail=False, methods=['get'])
    def inventory_status(self, request):
        """Inventory analysis and alerts"""
        # Stock levels
        stock_levels = Product.objects.aggregate(
            total_items=Sum('stock'),
            out_of_stock=Count('id', filter=Q(stock=0, is_active=True)),
            low_stock=Count('id', filter=Q(stock__lte=10, stock__gt=0, is_active=True)),
            adequate_stock=Count('id', filter=Q(stock__gt=10, is_active=True))
        )
        
        # Products needing reorder
        low_stock_products = Product.objects.filter(
            stock__lte=10,
            stock__gt=0,
            is_active=True
        ).values('id', 'name', 'stock', 'category__name').order_by('stock')[:20]
        
        # Out of stock but selling products
        out_of_stock_sellers = Product.objects.filter(
            stock=0,
            is_active=True
        ).annotate(
            times_sold=Count('orderitem')
        ).filter(times_sold__gt=0).values(
            'id', 'name', 'times_sold', 'category__name'
        ).order_by('-times_sold')[:10]
        
        # Stock value by category
        category_stock_value = Category.objects.annotate(
            stock_count=Sum('products__stock'),
            stock_value=Sum(F('products__stock') * F('products__price')),
            product_count=Count('products', filter=Q(products__is_active=True))
        ).filter(stock_count__gt=0).values(
            'id', 'name', 'stock_count', 'stock_value', 'product_count'
        ).order_by('-stock_value')
        
        return Response({
            'overview': stock_levels,
            'low_stock_alerts': list(low_stock_products),
            'out_of_stock_sellers': list(out_of_stock_sellers),
            'stock_value_by_category': list(category_stock_value)
        })

    @action(detail=False, methods=['get'])
    def customer_insights(self, request):
        """Customer behavior insights"""
        # New vs Returning customers (last 30 days)
        thirty_days_ago = datetime.now() - timedelta(days=30)
        
        # Customer lifetime value distribution
        ltv_distribution = Customer.objects.annotate(
            lifetime_value=Sum('orders__total_amount', filter=Q(orders__status='delivered')),
            order_count=Count('orders')
        ).filter(lifetime_value__isnull=False).values('lifetime_value', 'order_count')
        
        # Average orders per customer
        avg_orders = Customer.objects.annotate(
            order_count=Count('orders')
        ).aggregate(
            avg_orders=Avg('order_count'),
            max_orders=Max('order_count')
        )
        
        # Customer acquisition by month
        acquisition_trends = Customer.objects.annotate(
            month=TruncMonth('created_at')
        ).values('month').annotate(
            new_customers=Count('id')
        ).order_by('-month')[:12]
        
        # Repeat purchase rate
        customers_with_orders = Customer.objects.annotate(
            order_count=Count('orders')
        )
        
        repeat_customers = customers_with_orders.filter(order_count__gte=2).count()
        total_customers = customers_with_orders.filter(order_count__gte=1).count()
        repeat_rate = (repeat_customers / total_customers * 100) if total_customers > 0 else 0
        
        return Response({
            'avg_orders_per_customer': avg_orders,
            'repeat_purchase_rate': round(repeat_rate, 2),
            'total_repeat_customers': repeat_customers,
            'acquisition_trends': list(acquisition_trends)
        })
