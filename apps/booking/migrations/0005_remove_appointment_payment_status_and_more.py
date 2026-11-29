from django.db import migrations, models


def preserve_legacy_payments(apps, schema_editor):
    Appointment = apps.get_model('booking', 'Appointment')
    Payment = apps.get_model('payments', 'Payment')
    Event = apps.get_model('payments', 'PaymentEvent')
    alias = schema_editor.connection.alias
    for appointment in Appointment.objects.using(alias).select_related('service').iterator():
        appointment.price_snapshot = appointment.service.price
        appointment.save(using=alias, update_fields=['price_snapshot'])
        if appointment.payment_status == 'paid_on_site':
            payment = Payment.objects.using(alias).create(appointment_id=appointment.pk,
                owner_id=appointment.owner_id, amount=appointment.price_snapshot, status='paid',
                method='on_site', idempotency_key=f'legacy:{appointment.pk}')
            Event.objects.using(alias).create(payment=payment, to_status='paid')


def restore_legacy_status(apps, schema_editor):
    Appointment = apps.get_model('booking', 'Appointment')
    Payment = apps.get_model('payments', 'Payment')
    alias = schema_editor.connection.alias
    paid_ids = Payment.objects.using(alias).filter(status='paid', method='on_site').values_list('appointment_id', flat=True)
    Appointment.objects.using(alias).filter(pk__in=paid_ids).update(payment_status='paid_on_site')


class Migration(migrations.Migration):
    dependencies = [('booking', '0004_appointment_payment_status'), ('payments', '0001_initial')]
    operations = [
        migrations.AddField(model_name='appointment', name='price_snapshot',
            field=models.DecimalField(decimal_places=2, default=0, max_digits=10)),
        migrations.RunPython(preserve_legacy_payments, restore_legacy_status),
        migrations.RemoveField(model_name='appointment', name='payment_status'),
    ]
