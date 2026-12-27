from .models import Clinic


def demo_clinic():
    """Share the fictional clinic without creating any seed accounts."""
    clinic, _ = Clinic.objects.get_or_create(email='clinic@petcare.example', defaults={
        'name': 'PetCare Demo', 'city': 'Almaty', 'address': 'Fictional Demo Street 11',
        'phone': '+77000000000', 'timezone': 'Asia/Almaty',
        'opening_hours': {day: [['09:00', '18:00']] for day in ['mon', 'tue', 'wed', 'thu', 'fri']},
    })
    return clinic
