from django import template

from dashboard.years import ar_year as _ar_year

register = template.Library()


@register.filter(name="ar_year")
def ar_year(value):
    """عرض العام الدراسي بالصيغة الموحدة 2026\\2027م"""
    return _ar_year(value)
