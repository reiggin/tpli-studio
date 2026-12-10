"""Who sees what.

Owner and Admin see every project, rates and money. A Designer sees the projects they lead or are on,
and their own time, but no rates or dollar amounts.
"""
from django.db.models import Q

from .models import Profile, Project


def profile(user):
    if not user.is_authenticated:
        return None
    try:
        return user.profile
    except Profile.DoesNotExist:
        role = Profile.Role.OWNER if user.is_superuser else Profile.Role.DESIGNER
        return Profile.objects.create(user=user, role=role)


def sees_everything(user):
    p = profile(user)
    return bool(p and p.sees_everything)


def sees_money(user):
    p = profile(user)
    return bool(p and p.sees_money)


def visible_projects(user):
    qs = Project.objects.all()
    if sees_everything(user):
        return qs
    return qs.filter(Q(lead_designer=user) | Q(team=user)).distinct()


def can_see_project(user, project):
    return visible_projects(user).filter(pk=project.pk).exists()
