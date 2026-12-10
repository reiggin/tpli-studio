from decimal import Decimal

from django import template

register = template.Library()


@register.filter
def hm(minutes):
    """90 -> 1:30"""
    try:
        m = int(minutes or 0)
    except (TypeError, ValueError):
        return ""
    return f"{m // 60}:{m % 60:02d}"


@register.filter
def hrs(value):
    """Decimal hours with one place: 12.5"""
    try:
        return f"{Decimal(value or 0):.1f}"
    except Exception:
        return ""


@register.filter
def usd(value):
    try:
        return f"${Decimal(value or 0):,.2f}"
    except Exception:
        return ""


@register.filter
def person(user):
    if not user:
        return ""
    return user.get_full_name() or user.username


@register.filter
def first_name(user):
    if not user:
        return ""
    return user.first_name or user.username
