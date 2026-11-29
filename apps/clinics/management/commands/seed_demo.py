from decimal import Decimal
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from apps.booking.models import Service
from apps.clinics.models import Clinic, ClinicMembership
from apps.pets.models import Pet
from apps.users.models import CustomUser


class Command(BaseCommand):
    help = 'Create idempotent fictional demo data. DEBUG only unless --force is supplied.'

    def add_arguments(self, parser):
        parser.add_argument('--force', action='store_true')
        parser.add_argument('--password', default='DemoOnly-2026!')

    def handle(self, *args, **options):
        if not settings.DEBUG and not options['force']:
            raise CommandError('seed_demo requires DEBUG=1 or explicit --force.')
        with transaction.atomic():
            clinic, _ = Clinic.objects.get_or_create(email='clinic@petcare.example', defaults={
                'name': 'PetCare Demo', 'city': 'Almaty', 'address': 'Fictional Demo Street 11',
                'phone': '+77000000000', 'timezone': 'Asia/Almaty',
                'opening_hours': {day: [['09:00', '18:00']] for day in ['mon', 'tue', 'wed', 'thu', 'fri']},
            })
            users = {}
            for name, role in [('admin', ClinicMembership.Role.ADMIN), ('staff', ClinicMembership.Role.STAFF),
                               ('driver', ClinicMembership.Role.TRANSPORT), ('owner1', None), ('owner2', None)]:
                user, created = CustomUser.objects.get_or_create(email=f'{name}@petcare.example', defaults={
                    'first_name': name.title(), 'last_name': 'Demo',
                })
                if created:
                    user.set_password(options['password'])
                    user.save(update_fields=['password'])
                users[name] = user
                if role:
                    ClinicMembership.objects.get_or_create(user=user, clinic=clinic, defaults={'role': role})
            for owner, name, species in [('owner1', 'Luna', 'cat'), ('owner2', 'Rex', 'dog')]:
                Pet.objects.get_or_create(owner=users[owner], name=name, defaults={
                    'clinic': clinic, 'species': species, 'size': Pet.Size.SMALL,
                })
            for name, duration, price in [('Checkup', 30, '5000'), ('Vaccination', 30, '7000'),
                                          ('Grooming', 60, '10000'), ('Lab visit', 45, '8000')]:
                Service.objects.get_or_create(clinic=clinic, name=name, defaults={
                    'duration_minutes': duration, 'price': Decimal(price),
                })
        self.stdout.write(self.style.SUCCESS('Demo clinic, 5 users, 2 pets and 4 services are ready.'))
