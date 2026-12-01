from datetime import date, timedelta

from django.contrib.auth.models import User
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from apps.comunity_assets.models import ComunityAsset
from apps.sectorization.models import Cesfam, SectorTerritorial
from apps.social_recipe.models import Paciente, RecipeProgress, SocialRecipe
from apps.users.models import Usuario


class SocialRecipeFlowTests(TestCase):
    def setUp(self):
        cesfam = Cesfam.objects.create(nombre='CESFAM de prueba')
        sector = SectorTerritorial.objects.create(
            cesfam=cesfam,
            nombre='Sector de prueba',
            geojson={},
        )
        user = User.objects.create_user(username='profesional', password='test-password')
        Usuario.objects.create(
            user=user,
            cesfam=cesfam,
            sector=sector,
            fullname='Profesional de prueba',
            rut='11111111-1',
            email='profesional@example.com',
            city='Comuna de prueba',
            user_type='PROF',
        )
        self.client.force_login(user)
        self.paciente = Paciente.objects.create(
            rut='12345678-5',
            nombre='Paciente de prueba',
            fecha_nacimiento=date(1980, 1, 1),
            direccion='Dirección del paciente',
            sector=sector,
        )
        self.activo = ComunityAsset.objects.create(
            nombre='Taller comunitario registrado',
            tipo_activo='organizacion_social',
            categoria_mais='social',
            direccion='Calle Real 123',
            comuna='Comuna real',
            region='Región real',
            horario='Martes 10:00',
            descripcion='Descripción guardada para el activo.',
            latitude=-33.0,
            longitude=-71.0,
            estado='aprobado',
        )

    def test_asset_selection_and_recipe_pdf_use_saved_data(self):
        response = self.client.get(reverse('create_recipe'))

        self.assertContains(response, self.activo.nombre)
        self.assertContains(response, self.activo.descripcion)
        self.assertContains(response, self.activo.horario)
        self.assertContains(response, 'data-asset-initials')
        self.assertContains(response, '5 veces por semana (días hábiles)')
        self.assertContains(response, 'Ciclo de 12 sesiones')

        response = self.client.post(reverse('create_recipe'), {
            'paciente_id': self.paciente.id,
            'activo_id': self.activo.id,
            'objetivo_salud': 'Promover la participación comunitaria.',
            'frecuencia': '2 veces por semana',
            'duracion': '3 meses',
            'notas_adicionales': 'Asistir con ropa cómoda.',
        }, follow=True)

        receta = SocialRecipe.objects.get()
        self.assertContains(response, 'Descargar PDF')
        pdf_response = self.client.get(reverse('download_recipe_pdf', args=[receta.id]))

        self.assertContains(pdf_response, self.paciente.nombre)
        self.assertContains(pdf_response, self.activo.nombre)
        self.assertContains(pdf_response, 'Promover la participación comunitaria.')
        self.assertContains(pdf_response, 'Calle Real 123')
        self.assertContains(pdf_response, 'receta-social-')
        self.assertContains(pdf_response, 'html2pdf')
        self.assertContains(pdf_response, 'download-pdf-button')

    def test_patient_search_accepts_rut_with_different_format(self):
        response = self.client.get(reverse('search_recipe_patient'), {'rut': '12.345.678-5'})

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()['success'])
        self.assertEqual(response.json()['id'], self.paciente.id)

    def test_patient_search_rejects_rut_with_invalid_check_digit(self):
        response = self.client.get(reverse('search_recipe_patient'), {'rut': '12.345.678-0'})

        self.assertEqual(response.status_code, 400)
        self.assertFalse(response.json()['success'])

    def test_public_recipe_lookup_returns_every_recipe(self):
        profesional = Usuario.objects.get(user__username='profesional')
        for frecuencia in ('2 veces por semana', '3 veces por semana'):
            SocialRecipe.objects.create(
                paciente=self.paciente,
                profesional=profesional,
                activo=self.activo,
                objetivo_salud='Objetivo',
                frecuencia=frecuencia,
                duracion='3 meses',
            )

        response = self.client.get(reverse('get_social_recipe'), {'rut': '12.345.678-5'})

        self.assertEqual(response.status_code, 200)
        recetas = response.json()['recetas']
        self.assertEqual(len(recetas), 2)
        self.assertEqual({r['frecuencia'] for r in recetas}, {'2 veces por semana', '3 veces por semana'})

    def test_public_assets_api_exposes_mais_category_for_filters(self):
        response = self.client.get('/api/get_all_valid_assets')

        asset = response.json()['assets'][0]
        self.assertEqual(asset['categoria_mais'], 'social')
        self.assertEqual(asset['direccion'], 'Calle Real 123')

    def create_recipe(self, paciente=None, profesional=None):
        return SocialRecipe.objects.create(
            paciente=paciente or self.paciente,
            profesional=profesional or Usuario.objects.get(user__username='profesional'),
            activo=self.activo,
            objetivo_salud='Objetivo',
            frecuencia='2 veces por semana',
            duracion='3 meses',
        )

    def test_patient_records_activity_and_professional_sees_it(self):
        receta = self.create_recipe()
        client = Client(enforce_csrf_checks=True)
        page = client.get(reverse('user_assets_view'))
        self.assertContains(page, 'Registrar actividad')
        token = client.cookies['csrftoken'].value
        response = client.post(reverse('add_recipe_progress', args=[receta.id]), {
            'rut': '12.345.678-5',
            'fecha_actividad': timezone.localdate().isoformat(),
            'descripcion': 'Caminé por la plaza.',
            'csrfmiddlewaretoken': token,
        })
        self.assertEqual(response.status_code, 201)
        self.assertEqual(RecipeProgress.objects.get().receta, receta)
        self.assertEqual(response.json()['avances'][0]['descripcion'], 'Caminé por la plaza.')

        lookup = client.get(reverse('get_social_recipe'), {'rut': self.paciente.rut})
        self.assertEqual(lookup.json()['recetas'][0]['avances'][0]['descripcion'], 'Caminé por la plaza.')
        self.assertIn('no-store', lookup['Cache-Control'])
        professional_view = self.client.get(reverse('my_recipes'))
        self.assertContains(professional_view, 'Caminé por la plaza.')

    def test_progress_validation_and_recipe_patient_binding(self):
        receta = self.create_recipe()
        url = reverse('add_recipe_progress', args=[receta.id])
        payload = {'rut': self.paciente.rut, 'fecha_actividad': timezone.localdate().isoformat(), 'descripcion': 'Caminé'}
        self.assertEqual(self.client.get(url).status_code, 405)
        for changes in (
            {'fecha_actividad': (timezone.localdate() + timedelta(days=1)).isoformat()},
            {'fecha_actividad': 'invalid'},
            {'descripcion': '   '},
            {'descripcion': 'x' * 2001},
            {'rut': ''},
        ):
            self.assertEqual(self.client.post(url, {**payload, **changes}).status_code, 400)
        other = Paciente.objects.create(
            rut='11111111-1', nombre='Otra persona',
            fecha_nacimiento=date(1980, 1, 1), direccion='Otra dirección',
        )
        self.assertEqual(self.client.post(url, {**payload, 'rut': other.rut}).status_code, 404)
        self.assertEqual(self.client.post(url, {**payload, 'rut': '99999999-9'}).status_code, 404)
        self.assertFalse(RecipeProgress.objects.exists())
        self.assertEqual(Client(enforce_csrf_checks=True).post(url, payload).status_code, 403)

    def test_only_issuing_professional_sees_reported_progress(self):
        receta = self.create_recipe()
        RecipeProgress.objects.create(receta=receta, fecha_actividad=timezone.localdate(), descripcion='<b>Actividad privada</b>')
        response = self.client.get(reverse('my_recipes'))
        self.assertContains(response, '&lt;b&gt;Actividad privada&lt;/b&gt;', html=False)
        other_user = User.objects.create_user(username='otro', password='test-password')
        self.client.force_login(other_user)
        response = self.client.get(reverse('my_recipes'))
        self.assertNotContains(response, 'Actividad privada')
        self.client.logout()
        self.assertEqual(self.client.get(reverse('my_recipes')).status_code, 302)

    def test_progress_is_specific_to_each_recipe(self):
        first = self.create_recipe()
        second = self.create_recipe()
        RecipeProgress.objects.create(receta=first, fecha_actividad=timezone.localdate(), descripcion='Primera actividad')
        response = self.client.get(reverse('get_social_recipe'), {'rut': self.paciente.rut})
        recetas = {receta['id']: receta for receta in response.json()['recetas']}
        self.assertEqual(len(recetas[first.id]['avances']), 1)
        self.assertEqual(recetas[second.id]['avances'], [])
