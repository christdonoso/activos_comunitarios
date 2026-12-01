from django.contrib.auth.decorators import login_required
from django.db.models import Value
from django.db.models.functions import Replace, Upper
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, render, redirect
from django.urls import reverse
from django.utils import timezone
from django.contrib import messages
from ..social_recipe.models import SocialRecipe, Paciente
from ..users.models import Usuario
from ..comunity_assets.models import ComunityAsset
from utilities.tools import calcular_edad, validar_rut_chileno


# Create your views here.

def create_recipe(request):
    if request.method == 'POST':
        # 1. Recuperar IDs de los campos ocultos
        paciente_id = request.POST.get('paciente_id')
        activo_id = request.POST.get('activo_id')
        
        # 2. Obtener instancias
        try:
            paciente = Paciente.objects.get(id=paciente_id)
            activo = ComunityAsset.objects.get(id=activo_id)
            profesional = Usuario.get_usuario(request)
            
            # 3. Crear la receta
            nueva_receta = SocialRecipe.objects.create(
                paciente=paciente,
                profesional=profesional,
                activo=activo,
                objetivo_salud=request.POST.get('objetivo_salud'),
                frecuencia=request.POST.get('frecuencia'),
                duracion=request.POST.get('duracion'),
                notas_adicionales=request.POST.get('notas_adicionales')
            )
            
            messages.success(request, f"Receta {nueva_receta.codigo_seguimiento} generada con éxito.")
            return redirect(f"{reverse('create_recipe')}?receta_id={nueva_receta.pk}")
            
        except Exception as e:
            messages.error(request, f"Error al generar receta: {str(e)}")
            return redirect('create_recipe')

    # Si es GET: Cargar activos aprobados para el Step 2
    activos = ComunityAsset.objects.filter(estado='aprobado')
    pdf_recipe = None
    receta_id = request.GET.get('receta_id')
    if request.user.is_authenticated and receta_id:
        pdf_recipe = SocialRecipe.objects.filter(
            pk=receta_id,
            profesional__user_id=request.user.pk
        ).first()

    return render(request, 'social_recipe/create_recipe.html', {
        'activos': activos,
        'pdf_recipe': pdf_recipe,
    })


def search_recipe_patient(request):
    rut = request.GET.get('rut', '').strip()
    rut_normalizado = ''.join(caracter for caracter in rut.upper() if caracter.isalnum())
    if not rut_normalizado:
        return JsonResponse({'success': False, 'message': 'Debe ingresar un RUT.'}, status=400)
    if not validar_rut_chileno(rut_normalizado):
        return JsonResponse({'success': False, 'message': 'El RUT ingresado no es válido.'}, status=400)

    pacientes = Paciente.objects.select_related('sector').annotate(
        rut_normalizado=Upper(
            Replace(
                Replace('rut', Value('.'), Value('')),
                Value('-'),
                Value(''),
            )
        )
    ).filter(rut_normalizado=rut_normalizado)

    if not pacientes.exists():
        return JsonResponse({'success': False, 'message': 'Paciente no encontrado.'}, status=404)
    if pacientes.count() > 1:
        return JsonResponse({
            'success': False,
            'message': 'Hay más de un paciente con ese RUT; contacte a soporte para corregir el registro.'
        }, status=409)

    paciente = pacientes.get()
    return JsonResponse({
        'success': True,
        'id': paciente.id,
        'nombre': paciente.nombre,
        'rut': paciente.rut,
        'edad': calcular_edad(paciente.fecha_nacimiento),
        'fecha_nacimiento': paciente.fecha_nacimiento.isoformat(),
        'latitude': paciente.latitude,
        'longitude': paciente.longitude,
        'sector': paciente.sector.nombre if paciente.sector else 'Sin sector asignado',
        'sector_id': paciente.sector_id,
        'direccion': paciente.direccion,
    })


@login_required
def download_recipe_pdf(request, receta_id):
    receta = get_object_or_404(
        SocialRecipe.objects.select_related(
            'paciente__sector',
            'activo',
            'profesional__cesfam',
            'profesional__user',
        ),
        pk=receta_id,
        profesional__user_id=request.user.pk,
    )
    fecha = timezone.localtime(receta.fecha_emision).date()
    meses = (
        'enero', 'febrero', 'marzo', 'abril', 'mayo', 'junio',
        'julio', 'agosto', 'septiembre', 'octubre', 'noviembre', 'diciembre',
    )
    context = {
        'recipe': receta,
        'patient_age': calcular_edad(receta.paciente.fecha_nacimiento),
        'cesfam_nombre': receta.profesional.cesfam.nombre if receta.profesional.cesfam else 'CESFAM',
        'fecha_emision': f'{fecha.day} de {meses[fecha.month - 1]} de {fecha.year}',
    }
    return render(request, 'pdf/code.html', context)



@login_required
def my_recipes(request):
    recetas = SocialRecipe.objects.filter(
        profesional__user_id=request.user.pk
    ).select_related('paciente', 'activo').prefetch_related('avances').order_by('-fecha_emision')
    return render(request, 'social_recipe/my_recipes.html', {'recetas': recetas})
