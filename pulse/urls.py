from django.urls import path
from . import views

urlpatterns = [
    path('auth/register/', views.RegisterView.as_view(), name='register'),
    path('auth/login/', views.LoginView.as_view(), name='login'),
    path('alerts/', views.PriceAlertListCreateView.as_view(), name='alert-list-create'),
    path('alerts/<int:id>/', views.PriceAlertDeleteView.as_view(), name='alert-delete'),
    path('flights/price/', views.get_flight_price, name='flight-price'),
    path('admin/summary/', views.AdminSummaryView.as_view(), name='admin-summary'),
]
