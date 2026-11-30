from datetime import date

from django.test import TestCase
from django.urls import reverse

from apps.sectorization.models import Cesfam, SectorTerritorial
from apps.social_recipe.models import Paciente


class EditPacienteTests(TestCase):
    def test_create_paciente_updates_existing_patient(self):
        cesfam = Cesfam.objects.create(nombre='CESFAM de prueba')
        sector = SectorTerritorial.objects.create(
            cesfam=cesfam,
            nombre='Sector de prueba',
            geojson={},
        )
        paciente = Paciente.objects.create(
            rut='12345678-9',
            nombre='Nombre anterior',
            fecha_nacimiento=date(1980, 1, 1),
            direccion='Dirección anterior',
            sector=sector,
        )

        response = self.client.post(reverse('create_paciente'), {
            'paciente_id': paciente.id,
            'rut': paciente.rut,
            'nombre': 'Nombre actualizado',
            'fecha_nacimiento': '1980-01-01',
            'direccion': 'Dirección actualizada',
        })

        paciente.refresh_from_db()
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()['updated'])
        self.assertEqual(Paciente.objects.count(), 1)
        self.assertEqual(paciente.nombre, 'Nombre actualizado')
        self.assertEqual(paciente.direccion, 'Dirección actualizada')
        self.assertEqual(paciente.sector, sector)
