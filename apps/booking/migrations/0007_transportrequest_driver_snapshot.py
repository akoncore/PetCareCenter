from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('booking', '0006_transportrequest_pickup_latitude_and_more'),
    ]

    operations = [
        migrations.AddField(
            model_name='transportrequest',
            name='driver_snapshot',
            field=models.JSONField(blank=True, default=dict, editable=False),
        ),
    ]
