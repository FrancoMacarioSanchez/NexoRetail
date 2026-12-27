"""«Mi empresa» (datos que salen en los comprobantes) y «Primeros pasos». Solo gerencia (core/roles.py)."""
from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect, render

from customers.models import Client
from sales.arca import solo_digitos

from .equipo import CLASES
from .roles import es_gerencia

PESOS_CUIT = (5, 4, 3, 2, 7, 6, 5, 4, 3, 2)


def cuit_valido(cuit):
    if len(cuit) != 11:
        return False
    resto = 11 - sum(int(n) * p for n, p in zip(cuit, PESOS_CUIT)) % 11
    return int(cuit[-1]) == {11: 0, 10: 9}.get(resto, resto)


class EmpresaForm(forms.ModelForm):
    class Meta:
        model = Client
        fields = ['nombre', 'cuit', 'condicion_fiscal', 'punto_venta', 'direccion', 'telefono', 'email',
                  'ingresos_brutos', 'inicio_actividades', 'texto_comprobantes']
        labels = {'nombre': 'Razón social o nombre', 'cuit': 'CUIT', 'condicion_fiscal': 'Condición fiscal',
                  'punto_venta': 'Punto de venta de ARCA', 'direccion': 'Domicilio', 'telefono': 'Teléfono', 'email': 'Email'}
        help_texts = {'cuit': '11 números, sin guiones.', 'nombre': '',
                      'punto_venta': 'El que diste de alta en ARCA como «Web Services». No sirve el de Comprobantes en línea.'}
        widgets = {'inicio_actividades': forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d'),
                   'texto_comprobantes': forms.Textarea(attrs={'rows': 3})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for campo in self.fields.values():
            campo.widget.attrs['class'] = CLASES
        self.fields['condicion_fiscal'].choices = [
            ('CF', 'Elegí una opción'), *[c for c in Client.CONDICION_FISCAL_CHOICES if c[0] != 'CF']]
        if self.initial.get('direccion') == 'generic':
            self.initial['direccion'] = ''

    def clean_cuit(self):
        cuit = solo_digitos(self.cleaned_data.get('cuit'))
        if cuit and not cuit_valido(cuit):
            raise forms.ValidationError('Ese CUIT no es válido. Revisá los números.')
        if cuit and Client.objects.filter(cuit=cuit).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError('Ese CUIT ya está cargado en otra empresa.')
        return cuit or None

    def clean_punto_venta(self):
        punto = solo_digitos(self.cleaned_data.get('punto_venta'))
        if punto and not 0 < int(punto) < 100000:
            raise forms.ValidationError('El punto de venta es un número entre 1 y 99999.')
        return punto.zfill(4)[-5:] if punto else None

    def save(self, commit=True):
        # La autorización en ARCA es de un CUIT: si cambia, hay que volver a activarla
        if 'cuit' in self.changed_data:
            self.instance.delegacion_aprobada = False
        return super().save(commit)


def pasos(empresa):
    """[(titulo, detalle, url, listo)] de la puesta en marcha."""
    from productos.models import Producto
    from sales.models import Cliente, Presupuesto, Venta
    from .models import Empleado
    datos = bool(getattr(empresa, 'cuit', None) and getattr(empresa, 'punto_venta', None)
                 and getattr(empresa, 'condicion_fiscal', 'CF') != 'CF')
    return [
        ('Completá los datos de tu empresa', 'Salen en los comprobantes y hacen falta para facturar.', 'empresa', datos),
        ('Cargá tus productos', 'Subí tu lista en Excel o cargalos de a uno.', 'importar_productos', Producto.objects.exists()),
        ('Agregá tu primer cliente', 'Con CUIT o DNI, para que la factura salga a su nombre.', 'clientes', Cliente.objects.exists()),
        ('Hacé un presupuesto', 'Elegís los productos y se calcula el IVA solo.', 'pos_presupuesto',
         Presupuesto.objects.exists() or Venta.objects.exists()),
        ('Convertilo en venta', 'Desde el presupuesto: factura o remito, cobro y envío.', 'presupuestos', Venta.objects.exists()),
        ('Sumá a tu equipo', 'Cada persona ve solo lo que necesita para su trabajo.', 'equipo', Empleado.objects.exists()),
    ]


def _gerencia(request):
    if not es_gerencia(request.user):
        raise PermissionDenied


@login_required
def empresa_view(request):
    _gerencia(request)
    empresa = Client.objects.get(pk=request.tenant.pk)
    form = EmpresaForm(request.POST or None, instance=empresa)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, 'Guardamos los datos de tu empresa.')
        return redirect('empresa')
    return render(request, 'empresa_form.html', {'form': form, 'empresa': Client.objects.get(pk=empresa.pk)})


@login_required
def guia_view(request):
    _gerencia(request)
    lista = pasos(request.tenant)
    return render(request, 'primeros_pasos.html', {'pasos': lista, 'hechos': sum(p[3] for p in lista)})
