"""«Olvidé mi contraseña»: manda por mail un link de un solo uso para elegir una nueva."""
from django.contrib.auth.views import PasswordResetView
from django.db import connection
from django.http import HttpResponseRedirect

from core.limite_ingreso import fallos, ip_de, sumar

MAX_POR_IP, MAX_POR_MAIL = 10, 3     # pedidos cada 15 minutos


class OlvideView(PasswordResetView):
    template_name = 'registration/olvide.html'
    email_template_name = 'registration/olvide_mail.txt'
    subject_template_name = 'registration/olvide_asunto.txt'
    success_url = '/cuenta/olvide/enviado/'

    def form_valid(self, form):
        email = form.cleaned_data['email'].strip().lower()
        claves = [(f'olvide-mail:{f'{connection.schema_name}:{email}'}', MAX_POR_MAIL), (f'olvide-ip:{ip_de(self.request)}', MAX_POR_IP)]
        # Pasado el tope no se manda nada y se responde igual: la respuesta no cuenta qué mails existen.
        if any(fallos(c) >= tope for c, tope in claves):
            return HttpResponseRedirect(self.get_success_url())
        for c, tope in claves:
            sumar(c, tope)
        return super().form_valid(form)
