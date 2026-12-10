from django.conf import settings
from django.db.models.signals import post_save
from django.dispatch import receiver


@receiver(post_save, sender=settings.AUTH_USER_MODEL)
def make_profile(sender, instance, created, **kwargs):
    """Every login gets a profile. The first superuser is the owner; everyone else starts as a designer."""
    if created:
        from .models import Profile
        role = Profile.Role.OWNER if instance.is_superuser else Profile.Role.DESIGNER
        Profile.objects.get_or_create(user=instance, defaults={"role": role})
