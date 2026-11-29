from datetime import timedelta
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase
from django.utils import timezone


class LegacyPaymentMigrationTests(TransactionTestCase):
    def test_existing_paid_visit_is_preserved(self):
        executor = MigrationExecutor(connection)
        latest = executor.loader.graph.leaf_nodes()
        old = [(app, name) for app, name in latest if app not in {'booking', 'payments', 'tracking', 'pharmacy'}]
        old += [('booking', '0004_appointment_payment_status'), ('payments', '0001_initial')]
        try:
            executor.migrate(old)
            apps = executor.loader.project_state(old).apps
            user = apps.get_model('users', 'CustomUser').objects.create(email='legacy@payment.test')
            clinic = apps.get_model('clinics', 'Clinic').objects.create(name='Legacy', email='legacy@clinic.test')
            pet = apps.get_model('pets', 'Pet').objects.create(owner=user, name='Luna', species='cat')
            service = apps.get_model('booking', 'Service').objects.create(clinic=clinic, name='Exam', price='2500.00')
            appointment = apps.get_model('booking', 'Appointment').objects.create(
                owner=user, clinic=clinic, pet=pet, service=service, starts_at=timezone.now()+timedelta(days=1),
                payment_status='paid_on_site',
            )
            MigrationExecutor(connection).migrate(latest)
            from .models import Payment
            payment = Payment.objects.get(appointment_id=appointment.pk)
            self.assertEqual(payment.status, Payment.Status.PAID)
            self.assertEqual(str(payment.amount), '2500.00')
            self.assertEqual(payment.history.count(), 1)
        finally:
            MigrationExecutor(connection).migrate(latest)
