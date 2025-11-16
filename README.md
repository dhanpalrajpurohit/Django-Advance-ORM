## Setup the Project

### Step-by-Step Guide
```bash
# 1. Clone or create project directory
mkdir ecommerce_orm_project
cd ecommerce_orm_project

# 2. Create virtual environment
python -m venv venv
source venv/bin/activate  # Windows: venv\Scripts\activate

# 3. Install dependencies
pip install -r requirements.txt

# 4. Run migrations
python manage.py makemigrations
python manage.py migrate

# 5. Create superuser (for admin access)
python manage.py createsuperuser
# Username: admin
# Email: admin@example.com
# Password: admin123

# 6. Generate test data
python manage.py generate_test_data --categories=15 --products=100 --customers=50 --orders=200

# 7. Run development server
python manage.py runserver

# 8. Access the application
# API Root: http://localhost:8000/api/
# Admin Panel: http://localhost:8000/admin/
# API Documentation: http://localhost:8000/api/docs/
# ReDoc: http://localhost:8000/api/redoc/
```