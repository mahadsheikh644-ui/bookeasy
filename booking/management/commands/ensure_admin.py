import os

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = "Create the owner account from ADMIN_USERNAME / ADMIN_PASSWORD if it doesn't exist."

    def handle(self, *args, **options):
        username, password = os.environ.get("ADMIN_USERNAME"), os.environ.get("ADMIN_PASSWORD")
        if not username or not password or password == "change-me":
            self.stdout.write("ADMIN_USERNAME/ADMIN_PASSWORD not set; skipping owner account.")
            return
        User = get_user_model()
        if User.objects.filter(username=username).exists():
            return
        User.objects.create_superuser(username=username, password=password, email="")
        self.stdout.write(self.style.SUCCESS(f"Created owner account '{username}'."))
