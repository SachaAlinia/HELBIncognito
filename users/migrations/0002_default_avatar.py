from django.db import migrations, models


def use_new_default_avatar(apps, schema_editor):
    profile = apps.get_model('users', 'Profile')
    profiles = profile.objects.using(schema_editor.connection.alias)
    profiles.filter(image='262126695.jpg').update(image='default.jpg')


def restore_old_default_avatar(apps, schema_editor):
    profile = apps.get_model('users', 'Profile')
    profiles = profile.objects.using(schema_editor.connection.alias)
    profiles.filter(image='default.jpg').update(image='262126695.jpg')


class Migration(migrations.Migration):
    dependencies = [
        ('users', '0001_initial'),
    ]

    operations = [
        migrations.AlterField(
            model_name='profile',
            name='image',
            field=models.ImageField(default='default.jpg', upload_to='profile_pics'),
        ),
        migrations.RunPython(use_new_default_avatar, restore_old_default_avatar),
    ]
