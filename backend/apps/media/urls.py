from django.urls import path
from .views import MediaUploadUrlView, MediaConfirmView, MediaDetailView, LocalUploadView

app_name = "media"

urlpatterns = [
    path("upload-url", MediaUploadUrlView.as_view(), name="upload-url"),
    path("<uuid:media_id>/confirm", MediaConfirmView.as_view(), name="confirm"),
    path("<uuid:media_id>", MediaDetailView.as_view(), name="detail"),
    path("local-upload/<path:key>", LocalUploadView.as_view(), name="local-upload"),
]
