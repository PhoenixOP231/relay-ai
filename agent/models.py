import uuid

from django.contrib.auth.models import User
from django.db import models
from django.utils import timezone


class Owned(models.Model):
    owner = models.ForeignKey(User, on_delete=models.CASCADE)
    updated = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True
        ordering = ["-updated"]


class Preferences(models.Model):
    owner = models.OneToOneField(User, on_delete=models.CASCADE)
    memory = models.BooleanField(default=False)
    retention = models.PositiveIntegerField(default=90)


class Memory(Owned):
    text = models.TextField()
    expires = models.DateTimeField(db_index=True)


class Connection(Owned):
    kind = models.CharField(max_length=10)
    config = models.JSONField()
    encrypted = models.TextField(blank=True)

    class Meta(Owned.Meta):
        indexes = [models.Index(fields=["owner", "kind"])]


class Chat(Owned):
    title = models.CharField(max_length=100)

    class Meta(Owned.Meta):
        indexes = [models.Index(fields=["owner", "-updated"])]


class Run(Owned):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4)
    chat = models.ForeignKey(Chat, on_delete=models.CASCADE, related_name="runs")
    created = models.DateTimeField(default=timezone.now)
    question = models.TextField()
    filename = models.CharField(max_length=150, blank=True)
    answer = models.TextField(blank=True)
    events = models.JSONField(default=list)
    status = models.CharField(max_length=20, default="running")
    approval = models.UUIDField(null=True)
    allowed = models.BooleanField(null=True)
    fingerprint = models.CharField(max_length=64)
    provider_id = models.PositiveBigIntegerField(null=True)

    class Meta:
        ordering = ["created"]
        indexes = [models.Index(fields=["chat", "created"]), models.Index(fields=["owner", "-created"])]
        constraints = [
            models.UniqueConstraint(
                fields=["owner"], condition=models.Q(status="running"), name="one_live_run"
            )
        ]


class Audit(Owned):
    event = models.CharField(max_length=80)
    details = models.JSONField(default=dict)


class Quota(models.Model):
    bucket = models.CharField(primary_key=True, max_length=96)
    count = models.PositiveIntegerField(default=1)
    expires = models.DateTimeField(db_index=True)
