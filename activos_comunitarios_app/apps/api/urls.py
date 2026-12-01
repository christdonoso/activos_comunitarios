"""
URL configuration for activos_comunitarios_app project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/5.2/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""

from django.urls import path
from apps.api import views


urlpatterns = [
    path('get_paciente/', views.get_paciente, name='get_paciente'),
    path('get_all_valid_assets', views.get_all_valid_assets),
    path('get_social_recipe', views.get_social_recipe, name='get_social_recipe'),
    path('social-recipe/<int:receta_id>/progress/', views.add_recipe_progress, name='add_recipe_progress'),
    path('get_assets_by_category',views.get_assets_by_category, name='get_assets_by_category'),
    path('get_all_sectors',views.get_all_sectors, name='get_all_sectors'),
    path('get_sectors_by_cesfam/<int:cesfam_id>/', views.get_sectors_by_cesfam, name='get_sectors_by_cesfam'),
    path('get_cesfams_by_city/', views.get_cesfams_by_city, name='get_cesfams_by_city')
]