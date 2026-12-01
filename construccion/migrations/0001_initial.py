from django.db import migrations, models


MEZCLAS_INICIALES = [
    # (nombre, uso, descripcion, cemento kg, cal kg, arena m3, piedra m3, orden)
    ('Mortero de asiento 1/4 : 1 : 4', 'MAMPOSTERIA',
     'Cemento, cal y arena. Uso general para levantar muros.', 95, 160, 1.10, 0, 1),
    ('Mortero cementicio 1 : 3', 'MAMPOSTERIA',
     'Cemento y arena. Cimientos, capas aisladoras, muros portantes.', 470, 0, 1.05, 0, 2),
    ('Revoque grueso 1/4 : 1 : 3', 'REVOQUE_GRUESO',
     'Jaharro a la cal reforzado.', 120, 210, 1.05, 0, 1),
    ('Revoque fino 1/8 : 1 : 3', 'REVOQUE_FINO',
     'Enlucido a la cal con arena fina.', 60, 230, 1.00, 0, 1),
    ('Contrapiso de cascote 1/4 : 1 : 4 : 8', 'CONTRAPISO',
     'Cemento, cal, arena y cascote (cascote en "piedra").', 50, 90, 0.50, 1.00, 1),
    ('Contrapiso 1 : 3 : 6', 'CONTRAPISO',
     'Cemento, arena y piedra partida.', 220, 0, 0.50, 0.95, 2),
    ('Hormigón H-21 (1 : 2 : 3)', 'HORMIGON',
     'Losas, vigas, columnas y plateas.', 350, 0, 0.60, 0.80, 1),
    ('Hormigón H-17 (1 : 3 : 3)', 'HORMIGON',
     'Bases, veredas y hormigón de limpieza.', 300, 0, 0.70, 0.70, 2),
]


def cargar_mezclas(apps, schema_editor):
    Mezcla = apps.get_model('construccion', 'Mezcla')
    if Mezcla.objects.exists():
        return
    for nombre, uso, desc, cem, cal, arena, piedra, orden in MEZCLAS_INICIALES:
        Mezcla.objects.create(
            nombre=nombre, uso=uso, descripcion=desc,
            cemento_kg_m3=cem, cal_kg_m3=cal,
            arena_m3_m3=arena, piedra_m3_m3=piedra, orden=orden,
        )


class Migration(migrations.Migration):

    initial = True

    dependencies = []

    operations = [
        migrations.CreateModel(
            name='Mezcla',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('nombre', models.CharField(max_length=120)),
                ('uso', models.CharField(choices=[('MAMPOSTERIA', 'Asiento de mampostería'), ('REVOQUE_GRUESO', 'Revoque grueso'), ('REVOQUE_FINO', 'Revoque fino'), ('CONTRAPISO', 'Contrapiso'), ('HORMIGON', 'Hormigón (losa, platea, viga, columna)')], max_length=20)),
                ('descripcion', models.CharField(blank=True, default='', max_length=255)),
                ('cemento_kg_m3', models.DecimalField(decimal_places=2, default=0, max_digits=8, verbose_name='Cemento (kg/m³)')),
                ('cal_kg_m3', models.DecimalField(decimal_places=2, default=0, max_digits=8, verbose_name='Cal (kg/m³)')),
                ('arena_m3_m3', models.DecimalField(decimal_places=3, default=0, max_digits=6, verbose_name='Arena (m³/m³)')),
                ('piedra_m3_m3', models.DecimalField(decimal_places=3, default=0, max_digits=6, verbose_name='Piedra / cascote (m³/m³)')),
                ('activo', models.BooleanField(default=True)),
                ('orden', models.PositiveIntegerField(default=0)),
            ],
            options={
                'verbose_name': 'Mezcla',
                'verbose_name_plural': 'Mezclas',
                'ordering': ['uso', 'orden', 'nombre'],
            },
        ),
        migrations.RunPython(cargar_mezclas, migrations.RunPython.noop),
    ]
