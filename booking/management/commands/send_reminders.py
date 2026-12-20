import logging
import time
from pathlib import Path

from django.core.management.base import BaseCommand

from booking.notifications import send_due_reminders

log = logging.getLogger("booking.reminders")
# Touched after every run so Docker's health check can tell the worker is still going.
HEARTBEAT = Path("/tmp/reminder-worker-heartbeat")


class Command(BaseCommand):
    help = "Send SMS/email reminders for upcoming appointments. Run from cron, or with --loop."

    def add_arguments(self, parser):
        parser.add_argument("--loop", type=int, metavar="SECONDS",
                            help="Keep running, checking every SECONDS (for the Docker worker).")

    def handle(self, *args, loop=None, **options):
        while True:
            try:
                sent = send_due_reminders()
                if sent or not loop:
                    self.stdout.write(f"Sent {sent} reminder(s).")
            except Exception:
                if not loop:
                    raise
                log.exception("Reminder run failed; retrying next round")
            if not loop:
                return
            HEARTBEAT.touch()
            time.sleep(loop)
