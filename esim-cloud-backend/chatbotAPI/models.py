from datetime import timedelta

from django.conf import settings
from django.db import models
from django.db.models import F
from django.utils import timezone


class GeminiQuota(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                                primary_key=True)
    window_start = models.DateTimeField(default=timezone.now)
    attempts = models.PositiveIntegerField(default=0)

    @classmethod
    def reserve(cls, user):
        """Return seconds to wait, or zero after reserving one paid attempt."""
        quota, _ = cls.objects.get_or_create(user=user)
        now = timezone.now()
        window = timedelta(minutes=1)
        rows = cls.objects.filter(pk=user.pk)
        # Conditional writes let only one worker reset an expired window and
        # keep the limit check and increment in a single database operation.
        if quota.window_start <= now - window:
            rows.filter(window_start__lte=now - window).update(
                window_start=now, attempts=0)
        if rows.filter(attempts__lt=settings.GEMINI_REQUESTS_PER_MINUTE).update(
                attempts=F('attempts') + 1):
            return 0
        quota.refresh_from_db()
        return max(1, (quota.window_start + window - now).total_seconds())
