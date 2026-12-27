from datetime import timedelta
from django.utils import timezone
from decimal import Decimal
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from apps.booking.models import Service
from apps.clinics.models import Clinic, ClinicMembership, DriverProfile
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
            DriverProfile.objects.get_or_create(user=users["driver"], defaults={
                "vehicle_model": "Toyota Camry", "vehicle_color": "White",
                "license_plate": "DEMO 01", "phone": "+70000000000",
            })
            for owner, name, species in [('owner1', 'Luna', 'cat'), ('owner2', 'Rex', 'dog')]:
                Pet.objects.get_or_create(owner=users[owner], name=name, defaults={
                    'clinic': clinic, 'species': species, 'size': Pet.Size.SMALL,
                })
            for name, duration, price in [('Checkup', 30, '5000'), ('Vaccination', 30, '7000'),
                                          ('Grooming', 60, '10000'), ('Lab visit', 45, '8000')]:
                Service.objects.get_or_create(clinic=clinic, name=name, defaults={
                    'duration_minutes': duration, 'price': Decimal(price),
                })
            from apps.booking.models import Appointment
            from apps.payments.models import Payment, PaymentEvent
            service = Service.objects.get(clinic=clinic, name="Checkup")
            appointment, _ = Appointment.objects.get_or_create(
                owner=users["owner1"], clinic=clinic, pet=Pet.objects.get(owner=users["owner1"], name="Luna"),
                service=service, defaults={"starts_at": timezone.now()+timedelta(days=2), "price_snapshot": service.price},
            )
            payment, created = Payment.objects.get_or_create(appointment=appointment, defaults={
                "owner": users["owner1"], "amount": appointment.price_snapshot,
                "provider": "mock", "idempotency_key": "seed-demo",
            })
            if created:
                PaymentEvent.objects.create(payment=payment, to_status=payment.status)
            from apps.pharmacy.models import ProductCategory, Product, StockItem
            category, _ = ProductCategory.objects.get_or_create(clinic=clinic, name="Demo supplies")
            for sku, name, price, prescription in [("DEMO-CARE", "Demo care supply", "300", False),
                                                    ("DEMO-RX", "Demo prescription product", "500", True)]:
                product, _ = Product.objects.get_or_create(clinic=clinic, sku=sku, defaults={
                    "name": name, "category": category, "price": Decimal(price),
                    "requires_prescription": prescription,
                })
                StockItem.objects.get_or_create(product=product, defaults={"quantity": 10})
        self.stdout.write(self.style.SUCCESS('Demo clinic, 5 users, 2 pets and 4 services are ready.'))
