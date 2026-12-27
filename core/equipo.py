"""Pantalla «Equipo»: gerencia da de alta a las personas del corralón y les pone el rol."""
from django import forms
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render

from .models import Empleado
from .roles import es_gerencia

User = get_user_model()
CLASES = 'w-full px-4 py-2 rounded-lg bg-gray-50 dark:bg-gray-900 border border-gray-200 dark:border-gray-700 text-gray-800 dark:text-white'

QUE_VE = (
    ('Administrador', 'Todo, incluidos costos, márgenes, compras, informes y configuración.'),
    ('Vendedor', 'Presupuestos, ventas, clientes, obra y envíos. Ve precios de venta y stock.'),
    ('Cajero / Facturación', 'Presupuestos, ventas y cobros, comprobantes y clientes.'),
    ('Logística y Depósito', 'Stock, recepción de pedidos, envíos, vehículos, choferes y remitos.'),
)


class PersonaForm(forms.Form):
    nombre = forms.CharField(max_length=150, label='Nombre')
    apellido = forms.CharField(max_length=150, label='Apellido', required=False)
    usuario = forms.CharField(max_length=150, label='Usuario para ingresar', validators=[User.username_validator])
    email = forms.EmailField(label='Email', required=False)
    rol = forms.ChoiceField(choices=Empleado.ROL_CHOICES, initial='VENDEDOR', label='Rol')
    clave = forms.CharField(label='Contraseña', required=False, widget=forms.PasswordInput, strip=False)
    activo = forms.BooleanField(label='Puede ingresar', required=False, initial=True)

    def __init__(self, *args, persona=None, **kwargs):
        self.persona = persona
        super().__init__(*args, **kwargs)
        for campo in self.fields.values():
            if not isinstance(campo, forms.BooleanField):
                campo.widget.attrs['class'] = CLASES
        self.fields['clave'].required = persona is None
        self.fields['clave'].widget.attrs['autocomplete'] = 'new-password'

    def clean_usuario(self):
        usuario = self.cleaned_data['usuario']
        otros = User.objects.filter(username__iexact=usuario)
        if self.persona:
            otros = otros.exclude(pk=self.persona.pk)
        if otros.exists():
            raise ValidationError('Ya hay una persona con ese usuario.')
        return usuario

    def clean(self):
        datos = super().clean()
        if datos.get('clave'):
            provisorio = User(username=datos.get('usuario', ''), first_name=datos.get('nombre', ''),
                              last_name=datos.get('apellido', ''), email=datos.get('email', ''))
            try:
                validate_password(datos['clave'], provisorio)
            except ValidationError as e:
                self.add_error('clave', e)
        return datos

    @transaction.atomic
    def save(self):
        d, persona = self.cleaned_data, self.persona or User()
        persona.username, persona.first_name, persona.last_name, persona.email = d['usuario'], d['nombre'], d['apellido'], d['email']
        persona.is_active = d['activo']
        if d['clave']:
            persona.set_password(d['clave'])
        persona.save()
        Empleado.objects.update_or_create(usuario=persona, defaults={'rol': d['rol'], 'activo': d['activo']})
        return persona


def _solo_gerencia(request):
    if not es_gerencia(request.user):
        raise PermissionDenied


@login_required
def equipo_view(request):
    _solo_gerencia(request)
    personas = User.objects.select_related('empleado_perfil').order_by('-is_active', 'first_name', 'username')
    return render(request, 'equipo_list.html', {'personas': personas, 'que_ve': QUE_VE})


@login_required
def equipo_form_view(request, pk=None):
    _solo_gerencia(request)
    persona = get_object_or_404(User, pk=pk) if pk else None
    # La cuenta dueña no se toca desde acá, y nadie se cambia el rol ni se da de baja a sí mismo.
    if persona and (persona.is_superuser or persona.pk == request.user.pk):
        messages.error(request, 'Esa cuenta no se puede cambiar desde esta pantalla.')
        return redirect('equipo')
    perfil = getattr(persona, 'empleado_perfil', None)
    inicial = persona and {
        'nombre': persona.first_name, 'apellido': persona.last_name, 'usuario': persona.username, 'email': persona.email,
        'rol': perfil.rol if perfil else 'VENDEDOR', 'activo': persona.is_active and (perfil is None or perfil.activo),
    }
    form = PersonaForm(request.POST or None, persona=persona, initial=inicial)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, 'Listo, el equipo quedó actualizado.')
        return redirect('equipo')
    return render(request, 'equipo_form.html', {'form': form, 'persona': persona, 'que_ve': QUE_VE})
