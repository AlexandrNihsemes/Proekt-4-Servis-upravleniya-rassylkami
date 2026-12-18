"""Клиентское кеширование: добавляет заголовок Cache-Control к публичным страницам."""

from django.conf import settings


class ClientCacheControlMiddleware:
    """Устанавливает Cache-Control для GET-запросов анонимных пользователей к главной."""

    PUBLIC_PATHS = {"/", "/home/"}

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        if (
            request.method == "GET"
            and request.path in self.PUBLIC_PATHS
            and response.status_code == 200
            and not (request.user.is_authenticated if hasattr(request, "user") else False)
        ):
            response["Cache-Control"] = f"public, max-age={settings.CACHE_MIDDLEWARE_SECONDS}"
        return response
