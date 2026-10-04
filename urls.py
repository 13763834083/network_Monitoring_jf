from django.urls import path
from capture import views

urlpatterns = [
    path('login', views.login_view, name='login'),
    path('logout', views.logout_view, name='logout'),
    path('', views.index, name='index'),
    path('api/stats', views.api_stats, name='api_stats'),
    path('api/sessions', views.api_sessions, name='api_sessions'),
    path('api/packets', views.api_packets, name='api_packets'),
    path('api/recent', views.api_recent, name='api_recent'),
    path('api/status', views.api_status, name='api_status'),
    path('api/capture/toggle', views.api_capture_toggle, name='api_capture_toggle'),
    path('api/reset', views.api_reset, name='api_reset'),
]
