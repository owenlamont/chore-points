from workers import asgi

from chore_points.app import app


Default = asgi.entrypoint(app)
