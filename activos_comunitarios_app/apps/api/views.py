from ..comunity_assets.models import ComunityAsset
from django.db.models import Value
from django.db.models.functions import Replace, Upper
from django import forms
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST
from ..social_recipe.models import Paciente, RecipeProgress, SocialRecipe
from ..sectorization.models import SectorTerritorial,Cesfam

from utilities import tools
# Create your views here.


def _serialize_asset(asset):
    return {
        'asset_id': asset.id,
        'name': asset.nombre,
        'lat': asset.latitude,
        'lng': asset.longitude,
        'description': asset.descripcion,
        'category': asset.tipo_activo,
        'type_display': asset.get_tipo_activo_display() if asset.tipo_activo else None,
        'categoria_mais': asset.categoria_mais,
        'direccion': asset.direccion or 'Dirección no informada',
        'horario': asset.horario,
        'accesible_silla': asset.accesibilidad_silla_ruedas,
        'baño_accesible': asset.baño_accesible,
        'estacionamiento': asset.estacionamiento_general or asset.estacionamiento_discapacidad,
    }


def get_all_valid_assets(request):
    assets_db = ComunityAsset.objects.filter(estado='aprobado')
    return JsonResponse({'assets': [_serialize_asset(asset) for asset in assets_db]})


def get_assets_by_category(request):
    category = request.GET.get('category')
    assets_db = ComunityAsset.objects.filter(
        estado='aprobado',
        tipo_activo=category
    )
    return JsonResponse({'assets': [_serialize_asset(asset) for asset in assets_db]})


def get_paciente(request):
    try:
        rut = request.GET.get('rut', '').strip()
        if not rut:
            return JsonResponse({'success': False, 'message': 'Debe proporcionar un RUT'}, status=400)
            
        p = Paciente.objects.select_related('sector').get(rut=rut)
        
        return JsonResponse({
            'success': True,
            'id': p.id,
            'nombre': p.nombre,
            'rut': p.rut,
            'edad': tools.calcular_edad(p.fecha_nacimiento),
            'fecha_nacimiento': p.fecha_nacimiento.isoformat(),
            'latitude': p.latitude,
            'longitude': p.longitude,
            
            # Validamos si p.sector existe antes de acceder a sus propiedades
            'sector': p.sector.nombre if p.sector else 'Sin sector asignado',
            'sector_id': p.sector.id if p.sector else None,
            'direccion': p.direccion
        })
    except Paciente.DoesNotExist:
        return JsonResponse({'success': False, 'message': 'Paciente no encontrado'}, status=404)
    except Exception as e:
        return JsonResponse({'success': False, 'message': f'Error interno: {str(e)}'}, status=500)
    

def _pacientes_por_rut(rut):
    rut_limpio = ''.join(c for c in rut.upper() if c.isalnum())
    return Paciente.objects.select_related('sector').annotate(
        rut_normalizado=Upper(Replace(Replace('rut', Value('.'), Value('')), Value('-'), Value('')))
    ).filter(rut_normalizado=rut_limpio)


def _serialize_progress(avance):
    return {
        'fecha': avance.fecha_actividad.strftime('%d/%m/%Y'),
        'descripcion': avance.descripcion,
    }


class RecipeProgressForm(forms.Form):
    fecha_actividad = forms.DateField(
        input_formats=['%Y-%m-%d'],
        error_messages={'required': 'Ingrese la fecha de la actividad.', 'invalid': 'Ingrese una fecha válida.'},
    )
    descripcion = forms.CharField(
        max_length=2000, strip=True,
        error_messages={
            'required': 'Describa la actividad realizada.',
            'max_length': 'La descripción no puede superar los 2000 caracteres.',
        },
    )

    def clean_fecha_actividad(self):
        fecha = self.cleaned_data['fecha_actividad']
        if fecha > timezone.localdate():
            raise forms.ValidationError('La fecha de la actividad no puede ser futura.')
        return fecha


@never_cache
def get_social_recipe(request):
    # Normaliza el RUT: sin puntos, guiones ni espacios
    rut_limpio = ''.join(c for c in request.GET.get('rut', '').upper() if c.isalnum())
    if not rut_limpio:
        return JsonResponse({"success": False, "message": "Debe ingresar un RUT."}, status=400)

    try:
        paciente = _pacientes_por_rut(rut_limpio).get()

        recetas = SocialRecipe.objects.filter(paciente=paciente).select_related('activo').prefetch_related('avances').order_by('-fecha_emision')
        if not recetas:
            return JsonResponse({
                "success": False,
                "message": "Paciente encontrado, pero no tiene una receta social asignada todavía."
            }, status=404)

        # El frontend usa ids de filtro distintos a los del modelo
        mapeo_frontend = {
            'estres': 'promocion_estres',
            'deporte': 'promocion_deporte',
            'social': 'participacion_social',
            'taller': 'promocion_taller',
        }

        recetas_data = [
            {
                "id": receta.id,
                "codigo": receta.codigo_seguimiento,
                "fecha": timezone.localtime(receta.fecha_emision).strftime('%d/%m/%Y'),
                "objetivo": receta.objetivo_salud,
                "frecuencia": receta.frecuencia,
                "duracion": receta.duracion,
                "nombre_activo": receta.activo.nombre,
                "id_activo": receta.activo.id,
                "categoria_front": mapeo_frontend.get(receta.activo.categoria_mais, 'otro'),
                "lat": receta.activo.latitude,
                "lng": receta.activo.longitude,
                "acc_silla": receta.activo.accesibilidad_silla_ruedas,
                "baño_acc": receta.activo.baño_accesible,
                "parking": receta.activo.estacionamiento_general or receta.activo.estacionamiento_discapacidad,
                "avances": [_serialize_progress(avance) for avance in receta.avances.all()],
            }
            for receta in recetas
        ]

        return JsonResponse({
            "success": True,
            "paciente": {
                "nombre": paciente.nombre,
                "sector": paciente.sector.nombre if paciente.sector else "No asignado",
            },
            "recetas": recetas_data,
        })

    except Paciente.DoesNotExist:
        return JsonResponse({
            "success": False,
            "message": "El RUT ingresado no existe en nuestra base de datos de pacientes."
        }, status=404)

    except Paciente.MultipleObjectsReturned:
        return JsonResponse({
            "success": False,
            "message": "Hay más de un paciente con ese RUT; contacte a su CESFAM."
        }, status=409)

    except Exception:
        return JsonResponse({
            "success": False,
            "message": "Error interno del servidor al procesar la solicitud."
        }, status=500)


@never_cache
@require_POST
def add_recipe_progress(request, receta_id):
    rut = request.POST.get('rut', '').strip()
    if not rut:
        return JsonResponse({'success': False, 'message': 'Debe ingresar un RUT.'}, status=400)

    try:
        paciente = _pacientes_por_rut(rut).get()
    except Paciente.DoesNotExist:
        return JsonResponse({'success': False, 'message': 'Receta no encontrada para este RUT.'}, status=404)
    except Paciente.MultipleObjectsReturned:
        return JsonResponse({'success': False, 'message': 'Hay más de un paciente con ese RUT; contacte a su CESFAM.'}, status=409)

    receta = SocialRecipe.objects.filter(pk=receta_id, paciente=paciente).first()
    if receta is None:
        return JsonResponse({'success': False, 'message': 'Receta no encontrada para este RUT.'}, status=404)

    form = RecipeProgressForm(request.POST)
    if not form.is_valid():
        return JsonResponse({'success': False, 'message': 'Revise la fecha y describa la actividad (máximo 2000 caracteres).', 'errors': form.errors}, status=400)

    RecipeProgress.objects.create(receta=receta, **form.cleaned_data)
    return JsonResponse({
        'success': True,
        'avances': [_serialize_progress(item) for item in receta.avances.all()],
    }, status=201)


def get_all_sectors(request):
    # Esta vista servirá para cargar los sectores al iniciar el mapa
    perfil = request.user.usuario
    sectores = SectorTerritorial.objects.filter(cesfam=perfil.cesfam).values('id', 'nombre', 'poblacion', 'color', 'geojson')
    return JsonResponse(list(sectores), safe=False)


def get_sectors_by_cesfam(request,cesfam_id):

    sectores = SectorTerritorial.objects.filter(cesfam_id=cesfam_id).values('id', 'nombre')
    
    # Convertimos el QuerySet a una lista y la enviamos como JSON
    return JsonResponse(list(sectores), safe=False)


def get_cesfams_by_city(request):
    city = request.GET.get('city', None)
    if city:
        # Filtramos y devolvemos solo ID y Nombre para el select
        centros = Cesfam.objects.filter(city__iexact=city).values('id', 'nombre')
        return JsonResponse(list(centros), safe=False)
    return JsonResponse([], safe=False)