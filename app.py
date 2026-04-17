from app import create_app

# Cloud Run/Gunicorn entrypoint expects "app" or callable.
# We use the callable form in Dockerfile: 'app:create_app()'
app = create_app()