from datetime import timedelta

from django.contrib.sessions.models import Session
from django.core.management.base import BaseCommand
from django.utils import timezone

from agent.models import Memory, Quota, Run


class Command(BaseCommand):
    help = "Purge expired notes, counters and sessions. Close abandoned runs without replay."

    def handle(self, *args, **options):
        now = timezone.now()
        notes = Memory.objects.filter(expires__lte=now).delete()[0]
        Quota.objects.filter(expires__lte=now).delete()
        Session.objects.filter(expire_date__lte=now).delete()
        interrupted = Run.objects.filter(
            status="running", created__lt=now - timedelta(seconds=200)
        ).update(
            status="interrupted",
            approval=None,
            answer="Interrupted. Verify external actions before retrying.",
        )
        self.stdout.write(f"Removed {notes} expired memories. Closed {interrupted} interrupted runs.")
