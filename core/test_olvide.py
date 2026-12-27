import re

from django.contrib.auth import get_user_model
from django.core import mail
from django.core.cache import caches
from django.test import TestCase


class OlvideMiClave(TestCase):
    def setUp(self):
        for alias in caches:
            caches[alias].clear()
        self.ana = get_user_model().objects.create_user('ana', 'ana@x.com', 'Vieja-clave-2026')

    def pedir(self, email):
        return self.client.post('/cuenta/olvide/', {'email': email})

    def test_el_link_del_mail_cambia_la_clave(self):
        self.assertContains(self.client.get('/login/'), '/cuenta/olvide/')
        self.assertRedirects(self.pedir('ana@x.com'), '/cuenta/olvide/enviado/')
        link = re.search(r'https?://[^/]+(/cuenta/definir/\S+)', mail.outbox[0].body)[1]
        formulario = self.client.get(link, follow=True).redirect_chain[-1][0]
        self.client.post(formulario, {'new_password1': 'Nueva-clave-2027', 'new_password2': 'Nueva-clave-2027'})
        self.ana.refresh_from_db()
        self.assertTrue(self.ana.check_password('Nueva-clave-2027'))

    def test_no_cuenta_que_mails_existen_y_tiene_tope(self):
        self.assertRedirects(self.pedir('nadie@x.com'), '/cuenta/olvide/enviado/')
        self.assertEqual(len(mail.outbox), 0)
        for _ in range(5):
            self.assertRedirects(self.pedir('ana@x.com'), '/cuenta/olvide/enviado/')
        self.assertEqual(len(mail.outbox), 3)
