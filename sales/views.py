
import json
from decimal import Decimal
from datetime import datetime, date


from django.conf import settings
from core.json_script import json_para_script
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, F, Q, Sum
from django.db.models.functions import TruncMonth, TruncDay
from django.http import FileResponse, HttpResponse, JsonResponse
from django.shortcuts import render, redirect, get_object_or_404
from django.utils import timezone
from django.views.decorators.http import require_POST

from rest_framework import viewsets
from rest_framework.permissions import IsAuthenticated

from productos.models import Producto

from . import arca, comprobante, servicios
from .servicios import NoSePuedeAnular, anular_venta
from .models import (
    Cliente,
    Presupuesto,
    DetallePresupuesto,
    Venta,
    DetalleVenta,
    Envio,
    Vehiculo,
    Chofer,
)

from .serializers import (
    ClienteVentaSerializer,
    PresupuestoSerializer,
    DetallePresupuestoSerializer,
    VentaSerializer,
)

from .forms import (
    ClienteForm,
    PresupuestoForm,
    DetallePresupuestoFormSet,
    VentaConEnvioForm,
    EnvioForm,
    VehiculoForm,
    ChoferForm,
)



# ============================================================
# VISTAS DE API - DJANGO REST FRAMEWORK
# ============================================================

class ClienteViewSet(viewsets.ModelViewSet):
    queryset = Cliente.objects.all()
    serializer_class = ClienteVentaSerializer
    permission_classes = [IsAuthenticated]


class PresupuestoViewSet(viewsets.ModelViewSet):
    queryset = Presupuesto.objects.all()
    serializer_class = PresupuestoSerializer
    permission_classes = [IsAuthenticated]


class DetallePresupuestoViewSet(viewsets.ModelViewSet):
    queryset = DetallePresupuesto.objects.all()
    serializer_class = DetallePresupuestoSerializer
    permission_classes = [IsAuthenticated]


class VentaViewSet(viewsets.ModelViewSet):
    queryset = Venta.objects.all()
    serializer_class = VentaSerializer
    permission_classes = [IsAuthenticated]


# ============================================================
# CLIENTES
# ============================================================

@login_required
def clientes_view(request):
    query = request.GET.get('q', '')

    clientes = Cliente.objects.all().order_by('-id')

    if query:
        clientes = (
            clientes.filter(nombre__icontains=query)
            | clientes.filter(apellido__icontains=query)
        )

    paginator = Paginator(clientes, 10)
    page_number = request.GET.get('page')
    page_obj = paginator.get_page(page_number)

    context = {
        'page_obj': page_obj,
        'query': query,
    }

    if request.headers.get('HX-Request'):
        return render(
            request,
            'partials/tabla_clientes.html',
            context
        )

    return render(request, 'clientes.html', context)


@login_required
def cliente_crear_editar_view(request, pk=None):

    if pk:
        cliente = get_object_or_404(Cliente, pk=pk)
        titulo = "Editar Cliente"
    else:
        cliente = None
        titulo = "Crear Nuevo Cliente"

    if request.method == 'POST':

        form = ClienteForm(
            request.POST,
            instance=cliente
        )

        if form.is_valid():

            form.save()

            continuar = request.POST.get('continuar') == 'true'

            if continuar and not pk:

                response = render(
                    request,
                    'partials/modal_cliente.html',
                    {
                        'form': ClienteForm(),
                        'titulo': titulo
                    }
                )

                response['HX-Trigger'] = 'refreshTablaClientes'

                return response

            response = HttpResponse()

            response['HX-Trigger'] = (
                'refreshTablaClientes, closeModal'
            )

            return response

    else:

        form = ClienteForm(
            instance=cliente
        )

    return render(
        request,
        'partials/modal_cliente.html',
        {
            'form': form,
            'titulo': titulo,
            'cliente': cliente
        }
    )


@login_required
def api_detalle_cliente(request, pk):

    cliente = get_object_or_404(
        Cliente,
        pk=pk
    )

    return render(
        request,
        'partials/cliente_detalles.html',
        {
            'cliente': cliente
        }
    )


# ============================================================
# PRESUPUESTOS
# ============================================================

@login_required
def presupuestos_view(request):

    query = request.GET.get('q', '')

    presupuestos = (
        Presupuesto.objects
        .select_related('cliente')
        .order_by('-fecha_creacion')
    )

    if query:

        presupuestos = (
            presupuestos.filter(
                cliente__nombre__icontains=query
            )
            | presupuestos.filter(
                id__icontains=query
            )
        )

    paginator = Paginator(
        presupuestos,
        10
    )

    page_number = request.GET.get('page')
    page_obj = paginator.get_page(page_number)

    context = {
        'page_obj': page_obj,
        'query': query
    }

    if request.headers.get('HX-Request'):

        return render(
            request,
            'partials/tabla_presupuestos.html',
            context
        )

    return render(
        request,
        'presupuestos.html',
        context
    )


@login_required
def presupuesto_detalle_view(request, pk):

    presupuesto = get_object_or_404(
        Presupuesto.objects
        .select_related(
            'cliente',
            'presupuestante'
        )
        .prefetch_related(
            'detalles__producto'
        ),
        pk=pk
    )

    return render(
        request,
        'presupuesto_detalle.html',
        {
            'presupuesto': presupuesto
        }
    )


@login_required
def presupuesto_crear_view(request):

    if request.method == 'POST':

        form = PresupuestoForm(
            request.POST
        )

        formset = DetallePresupuestoFormSet(
            request.POST
        )

        if form.is_valid() and formset.is_valid():

            presupuesto = form.save(
                commit=False
            )

            presupuesto.presupuestante = request.user
            presupuesto.save()

            detalles = formset.save(
                commit=False
            )

            for detalle in detalles:

                detalle.presupuesto = presupuesto
                detalle.save()

            subtotal_neto = Decimal('0.00')
            costo_total_presupuesto = Decimal('0.00')
            iva_total_presupuesto = Decimal('0.00')

            for detalle in presupuesto.detalles.all():

                linea_subtotal = (
                    detalle.cantidad
                    * detalle.precio_unitario_historico
                )

                subtotal_neto += linea_subtotal

                linea_costo = (
                    detalle.cantidad
                    * detalle.producto.costo
                )

                costo_total_presupuesto += linea_costo

                alicuota_decimal = (
                    detalle.producto.alicuota
                    / Decimal('100.00')
                )

                iva_total_presupuesto += (
                    linea_subtotal
                    * alicuota_decimal
                )

            presupuesto.costo_total = (
                costo_total_presupuesto
            )

            presupuesto.ganancia_total = (
                subtotal_neto
                - costo_total_presupuesto
            )

            presupuesto.iva_total_discriminado = (
                iva_total_presupuesto
            )

            presupuesto.total = (
                subtotal_neto
                + iva_total_presupuesto
            )

            presupuesto.save()

            return redirect('presupuestos')

    else:

        form = PresupuestoForm()
        formset = DetallePresupuestoFormSet()

    return render(
        request,
        'presupuesto_form.html',
        {
            'form': form,
            'formset': formset
        }
    )


# ============================================================
# PRODUCTOS
# ============================================================

@login_required
def api_buscar_productos(request):

    query = request.GET.get('q', '')

    if query:

        # Busca por nombre, SKU o código de barras (el buscador del POS
        # dice "código o nombre" y antes solo miraba el nombre).
        productos = (
            Producto.objects
            .filter(
                Q(nombre__icontains=query)
                | Q(sku__icontains=query)
                | Q(codigo_barras=query)
            )
            .order_by('nombre')[:8]
        )

    else:

        productos = []

    return render(
        request,
        'partials/producto_search_results.html',
        {
            'productos': productos
        }
    )


# ============================================================
# POS
# ============================================================

@login_required
def pos_presupuesto_view(request):

    if request.method == 'POST':

        data = json.loads(
            request.body
        )

        cliente_id = data.get(
            'cliente_id'
        )

        detalles = data.get(
            'detalles',
            []
        )

        cliente = get_object_or_404(
            Cliente,
            id=cliente_id
        )

        presupuesto = Presupuesto.objects.create(
            presupuestante=request.user,
            cliente=cliente,
        )

        subtotal_neto = Decimal('0.00')
        costo_total = Decimal('0.00')

        iva_dict = {}

        for item in detalles:

            producto = get_object_or_404(
                Producto,
                id=item['producto_id']
            )

            cantidad = Decimal(
                str(item['cantidad'])
            )

            precio_unitario_congelado = (
                producto.precio
            )

            DetallePresupuesto.objects.create(
                presupuesto=presupuesto,
                producto=producto,
                cantidad=cantidad,
                precio_unitario_historico=(
                    precio_unitario_congelado
                )
            )

            linea_subtotal = (
                cantidad
                * precio_unitario_congelado
            )

            linea_costo = (
                cantidad
                * producto.costo
            )

            subtotal_neto += linea_subtotal
            costo_total += linea_costo

            alicuota_str = str(
                producto.alicuota
            )

            valor_iva = (
                linea_subtotal
                * (
                    producto.alicuota
                    / Decimal('100.00')
                )
            )

            if alicuota_str in iva_dict:

                iva_dict[alicuota_str] += (
                    valor_iva
                )

            else:

                iva_dict[alicuota_str] = (
                    valor_iva
                )

        iva_json = {
            key: float(value)
            for key, value in iva_dict.items()
        }

        suma_iva_total = sum(
            iva_dict.values()
        )

        presupuesto.costo_total = costo_total

        presupuesto.ganancia_total = (
            subtotal_neto
            - costo_total
        )

        presupuesto.iva_total_discriminado = (
            iva_json
        )

        presupuesto.total = (
            subtotal_neto
            + suma_iva_total
        )

        # Si el presupuesto viene del Previsualizador de obra, guardamos el detalle
        obra = data.get('obra')
        if isinstance(obra, dict) and obra.get('elementos'):
            from construccion.views import snapshot_obra
            try:
                presupuesto.obra = snapshot_obra(obra)
            except Exception:
                presupuesto.obra = None

        presupuesto.save()

        return JsonResponse({
            'status': 'success',
            'presupuesto_id': presupuesto.id
        })

    clientes = Cliente.objects.all()

    return render(
        request,
        'pos_presupuesto.html',
        {
            'clientes': clientes
        }
    )


@login_required
def actualizar_precios_presupuesto(
    request,
    presupuesto_id
):

    presupuesto = get_object_or_404(
        Presupuesto,
        id=presupuesto_id
    )

    servicios.actualizar_precios(presupuesto)

    return redirect(
        'presupuesto_detalle',
        pk=presupuesto.id
    )


@login_required
def presupuesto_editar_view(
    request,
    pk
):

    presupuesto = get_object_or_404(
        Presupuesto,
        pk=pk
    )

    if request.method == 'POST':

        try:

            data = json.loads(
                request.body
            )

            cliente_id = data.get(
                'cliente_id'
            )

            detalles_data = data.get(
                'detalles',
                []
            )

            cliente = get_object_or_404(
                Cliente,
                id=cliente_id
            )

            presupuesto.cliente = cliente

            presupuesto.detalles.all().delete()

            subtotal_neto = Decimal('0.00')
            costo_total = Decimal('0.00')

            iva_dict = {}

            for item in detalles_data:

                producto = get_object_or_404(
                    Producto,
                    id=item['producto_id']
                )

                cantidad = Decimal(
                    str(item['cantidad'])
                )

                precio_unitario = (
                    producto.precio
                )

                DetallePresupuesto.objects.create(
                    presupuesto=presupuesto,
                    producto=producto,
                    cantidad=cantidad,
                    precio_unitario_historico=(
                        precio_unitario
                    )
                )

                linea_subtotal = (
                    cantidad
                    * precio_unitario
                )

                linea_costo = (
                    cantidad
                    * producto.costo
                )

                subtotal_neto += linea_subtotal
                costo_total += linea_costo

                alicuota_str = str(
                    producto.alicuota
                )

                valor_iva = (
                    linea_subtotal
                    * (
                        producto.alicuota
                        / Decimal('100.00')
                    )
                )

                if alicuota_str in iva_dict:

                    iva_dict[alicuota_str] += float(
                        valor_iva
                    )

                else:

                    iva_dict[alicuota_str] = float(
                        valor_iva
                    )

            suma_iva_total = Decimal(
                str(sum(iva_dict.values()))
            )

            presupuesto.costo_total = (
                costo_total
            )

            presupuesto.ganancia_total = (
                subtotal_neto
                - costo_total
            )

            presupuesto.iva_total_discriminado = (
                iva_dict
            )

            presupuesto.total = (
                subtotal_neto
                + suma_iva_total
            )

            presupuesto.save()

            return JsonResponse({
                'status': 'success',
                'presupuesto_id': presupuesto.id
            })

        except Exception as e:

            return JsonResponse(
                {
                    'status': 'error',
                    'message': str(e)
                },
                status=400
            )

    clientes = Cliente.objects.all()

    detalles_iniciales = []

    for detalle in presupuesto.detalles.all():

        detalles_iniciales.append({
            'producto_id': detalle.producto.id,
            'nombre': detalle.producto.nombre,
            'precio': float(
                detalle.precio_unitario_historico
            ),
            'alicuota': float(
                detalle.producto.alicuota
            ),
            'cantidad': float(
                detalle.cantidad
            )
        })

    context = {
        'presupuesto': presupuesto,
        'clientes': clientes,
        'detalles_iniciales': json_para_script(
            detalles_iniciales
        ),
        'es_edicion': True
    }

    return render(
        request,
        'pos_presupuesto.html',
        context
    )
import json
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib import messages
from django.db import transaction
from django.utils import timezone
from django.contrib.auth.decorators import login_required

from .models import Presupuesto, Venta, DetalleVenta, Envio, MedioPago
from .forms import VentaConEnvioForm
@login_required
def presupuesto_convertir_view(request, pk):
    presupuesto = get_object_or_404(Presupuesto, pk=pk)

    if hasattr(presupuesto, 'venta_asociada') and presupuesto.venta_asociada:
        messages.warning(request, "Este presupuesto ya cuenta con una venta generada.")
        return redirect('presupuesto_detalle', pk=pk)

    # Configuraciones de ARCA desde el Tenant
    punto_venta_tenant = getattr(request.tenant, 'punto_venta', None)

    # Sugerir el receptor
    ultima_venta = Venta.objects.filter(cliente=presupuesto.cliente).order_by('-fecha').first()
    if ultima_venta and ultima_venta.receptor:
        receptor_sugerido = ultima_venta.receptor
    else:
        receptor_sugerido = str(presupuesto.cliente) if presupuesto.cliente else "Consumidor Final"

    # Diccionario de reglas para el frontend (JavaScript)
    medios_pago_config = {
        m.id: m.permite_comprobante_interno 
        for m in MedioPago.objects.all()
    }

    if request.method == 'POST':
        post_data = request.POST.copy()
        post_data['receptor'] = receptor_sugerido
        post_data['punto_venta'] = punto_venta_tenant or '0001'

        form = VentaConEnvioForm(post_data)

        if form.is_valid():
            tipo_factura = form.cleaned_data.get('tipo_factura')
            
            # --- VALIDACIÓN DE FACTURACIÓN ELECTRÓNICA ---
            if tipo_factura in ['A', 'B', 'C']:
                problema = arca.problema_para_facturar(request.tenant, presupuesto.cliente, tipo_factura)
                if problema:
                    messages.error(request, problema)
                    return redirect('presupuesto_convertir', pk=pk)

            try:
                # Transacción para asegurar que se crea todo (venta, detalles, envíos) o nada
                with transaction.atomic():
                    venta = form.save(commit=False)
                    venta.presupuesto = presupuesto
                    venta.vendedor = request.user
                    venta.cliente = presupuesto.cliente
                    venta.receptor = receptor_sugerido
                    venta.punto_venta = punto_venta_tenant or '0001'
                    venta.costo_total = presupuesto.costo_total
                    venta.ganancia_total = presupuesto.ganancia_total
                    venta.iva_total_discriminado = presupuesto.iva_total_discriminado
                    
                    costo_envio = form.cleaned_data.get('costo_envio', 0) or 0
                    requiere_envio = form.cleaned_data.get('requiere_envio')
                    
                    venta.costo_envio = costo_envio if requiere_envio else 0
                    venta.totales = presupuesto.total + (costo_envio if requiere_envio else 0)
                    venta.save()

                    # Detalles y descuento de stock
                    for detalle_presupuesto in presupuesto.detalles.select_related('producto').all():
                        DetalleVenta.objects.create(
                            venta=venta,
                            producto=detalle_presupuesto.producto,
                            cantidad=detalle_presupuesto.cantidad,
                            precio_unitario_historico=detalle_presupuesto.precio_unitario_historico
                        )

                        Producto.objects.filter(pk=detalle_presupuesto.producto_id).update(
                            stock_actual=F('stock_actual') - detalle_presupuesto.cantidad)

                    # Logística
                    if requiere_envio:
                        Envio.objects.create(
                            venta=venta,
                            fecha_programada=(form.cleaned_data.get('fecha_programada') or presupuesto.fecha_entrega or timezone.now().date()),
                            estado='P',
                            vehiculo=form.cleaned_data.get('vehiculo'),
                            chofer=form.cleaned_data.get('chofer'),
                            direccion_entrega=(form.cleaned_data.get('direccion_entrega') or (presupuesto.cliente.direcciones if presupuesto.cliente else "Retira en local")),
                            observaciones=form.cleaned_data.get('observaciones_envio')
                        )

                # --- LLAMADA A LA API DE ARCA (Fuera de la transacción de DB) ---
                if tipo_factura in ['A', 'B', 'C']:
                    try:
                        arca.emitir_factura(venta, request.tenant)
                        messages.success(request, f'Venta registrada. Factura {venta.tipo_factura} {venta.numero} autorizada por ARCA.')
                    except arca.ErrorArca as e:
                        messages.warning(request, f'La venta quedó guardada, pero sin factura. {e}')
                    return redirect('venta_detalle', pk=venta.pk)
                else:
                    messages.success(request, f'¡Remito #{venta.id} registrado con éxito y stock descontado!')

                return redirect('presupuesto_detalle', pk=pk)

            except Exception as e:
                messages.error(request, f'Ocurrió un error interno al procesar la venta: {e}')
        else:
            messages.error(request, "Por favor, revisa los datos del formulario.")

    else:
        # GET: Armamos el form inicial
        letras = arca.letras_posibles(request.tenant, presupuesto.cliente)
        lista = letras and not arca.problema_para_facturar(request.tenant, presupuesto.cliente, letras[0])
        form = VentaConEnvioForm(
            initial={
                'tipo_factura': letras[0] if lista else 'X',
                'receptor': receptor_sugerido,
                'punto_venta': punto_venta_tenant or '0001',
                'requiere_envio': False,
                'direccion_entrega': (presupuesto.cliente.direcciones if presupuesto.cliente else "")
            }
        )

    return render(
        request,
        'partials/modal_convertir_venta.html',
        {
            'form': form,
            'presupuesto': presupuesto,
            'medios_config_json': json_para_script(medios_pago_config)
        }
    )

# ============================================================
# VENTAS
# ============================================================

@login_required
def ventas_view(request):

    query = request.GET.get('q', '')
    fecha_desde = request.GET.get(
        'fecha_desde',
        ''
    )
    fecha_hasta = request.GET.get(
        'fecha_hasta',
        ''
    )
    cliente_id = request.GET.get(
        'cliente_id',
        ''
    )
    vendedor_id = request.GET.get(
        'vendedor_id',
        ''
    )
    estado_envio = request.GET.get(
        'estado_envio',
        ''
    )

    ventas = (
        Venta.objects
        .select_related(
            'cliente',
            'vendedor',
            'envio'
        )
        .order_by('-fecha')
    )

    if query:

        ventas = ventas.filter(
            Q(receptor__icontains=query)
            | Q(id__icontains=query)
            | Q(cae__icontains=query)
        )

    if fecha_desde:

        ventas = ventas.filter(
            fecha__date__gte=fecha_desde
        )

    if fecha_hasta:

        ventas = ventas.filter(
            fecha__date__lte=fecha_hasta
        )

    if cliente_id:

        ventas = ventas.filter(
            cliente_id=cliente_id
        )

    if vendedor_id:

        ventas = ventas.filter(
            vendedor_id=vendedor_id
        )

    if estado_envio:

        if estado_envio == 'SIN_ENVIO':

            ventas = ventas.filter(
                envio__isnull=True
            )

        else:

            ventas = ventas.filter(
                envio__estado=estado_envio
            )

    paginator = Paginator(
        ventas,
        15
    )

    page_number = request.GET.get(
        'page'
    )

    page_obj = paginator.get_page(
        page_number
    )

    User = get_user_model()

    context = {
        'page_obj': page_obj,
        'query': query,
        'fecha_desde': fecha_desde,
        'fecha_hasta': fecha_hasta,
        'cliente_id': cliente_id,
        'vendedor_id': vendedor_id,
        'estado_envio': estado_envio,
        'clientes': Cliente.objects.all().order_by('nombre'),
        'vendedores': User.objects.filter(
            is_active=True
        ).order_by('username'),
        'estados_envio': Envio.ESTADO_CHOICES,
    }

    if request.headers.get('HX-Request'):

        return render(
            request,
            'partials/tabla_ventas.html',
            context
        )

    return render(
        request,
        'ventas.html',
        context
    )


@login_required
def venta_detalle_view(request, pk):

    venta = get_object_or_404(
        Venta.objects.select_related(
            'cliente',
            'vendedor',
            'presupuesto'
        ),
        pk=pk
    )

    detalles = venta.detalles.select_related('producto')

    return render(
        request,
        'venta_detalle.html',
        {
            'venta': venta,
            'detalles': detalles,
        }
    )


# ============================================================
# ENVÍOS
# ============================================================

@login_required
def envio_crear_editar_view(
    request,
    venta_id
):

    venta = get_object_or_404(
        Venta,
        id=venta_id
    )

    envio = getattr(
        venta,
        'envio',
        None
    )

    if request.method == 'POST':

        form = EnvioForm(
            request.POST,
            instance=envio
        )

        if form.is_valid():

            nuevo_envio = form.save(
                commit=False
            )

            nuevo_envio.venta = venta
            nuevo_envio.save()

            return HttpResponse(
                '<script>window.location.reload();</script>'
            )

    else:

        initial_data = {}

        if (
            not envio
            and venta.cliente
            and venta.cliente.direcciones
        ):

            initial_data[
                'direccion_entrega'
            ] = venta.cliente.direcciones

        form = EnvioForm(
            instance=envio,
            initial=initial_data
        )

    return render(
        request,
        'partials/modal_envio.html',
        {
            'form': form,
            'venta': venta,
            'envio': envio
        }
    )


@login_required
def envios_pendientes_view(request):

    envios = (
        Envio.objects
        .exclude(
            estado__in=['E', 'X']
        )
        .select_related(
            'venta__cliente',
            'chofer',
            'vehiculo'
        )
        .order_by(
            'fecha_programada'
        )
    )

    context = {
        'envios': envios,
        'estados': Envio.ESTADO_CHOICES,
    }

    return render(
        request,
        'envios.html',
        context
    )


@login_required
def cambiar_estado_envio(
    request,
    pk
):

    if request.method == 'POST':

        envio = get_object_or_404(
            Envio,
            pk=pk
        )

        nuevo_estado = request.POST.get(
            'estado'
        )

        if nuevo_estado in dict(
            Envio.ESTADO_CHOICES
        ):

            envio.estado = nuevo_estado
            envio.save()

        return render(
            request,
            'partials/badge_estado_envio.html',
            {
                'envio': envio,
                'estados': Envio.ESTADO_CHOICES
            }
        )

    return HttpResponse(
        status=405
    )


# ============================================================
# VEHÍCULOS
# ============================================================

@login_required
def vehiculos_view(request):

    vehiculos = Vehiculo.objects.all()

    form = VehiculoForm(
        request.POST or None
    )

    if (
        request.method == 'POST'
        and form.is_valid()
    ):

        form.save()

        return redirect(
            'vehiculos_list'
        )

    return render(
        request,
        'vehiculos.html',
        {
            'vehiculos': vehiculos,
            'form': form
        }
    )


# ============================================================
# CHOFERES
# ============================================================

@login_required
def choferes_view(request):

    choferes = Chofer.objects.all()

    form = ChoferForm(
        request.POST or None
    )

    if (
        request.method == 'POST'
        and form.is_valid()
    ):

        form.save()

        return redirect(
            'choferes_list'
        )

    return render(
        request,
        'choferes.html',
        {
            'choferes': choferes,
            'form': form
        }
    )


# ============================================================
# CLIENTE - DETALLE
# ============================================================

@login_required
def cliente_detalle_view(
    request,
    pk
):

    cliente = get_object_or_404(
        Cliente,
        pk=pk
    )

    pedidos = (
        Venta.objects
        .filter(cliente=cliente)
        .select_related(
            'vendedor',
            'envio'
        )
        .order_by('-fecha')
    )

    if request.method == 'POST':

        form = ClienteForm(
            request.POST,
            instance=cliente
        )

        if form.is_valid():

            form.save()

            messages.success(
                request,
                'Datos del cliente actualizados correctamente.'
            )

            return redirect(
                'cliente_detalle',
                pk=cliente.pk
            )

    else:

        form = ClienteForm(
            instance=cliente
        )

    context = {
        'cliente': cliente,
        'pedidos': pedidos,
        'form': form,
    }

    return render(
        request,
        'cliente_detalle.html',
        context
    )


# ============================================================
# INFORMES DE GERENCIA
# ============================================================

@login_required
def informes_gerencia_view(request):

    fecha_inicio = request.GET.get(
        'fecha_inicio'
    )

    fecha_fin = request.GET.get(
        'fecha_fin'
    )

    ventas_qs = Venta.vigentes.all()

    if fecha_inicio:

        ventas_qs = ventas_qs.filter(
            fecha__date__gte=fecha_inicio
        )

    if fecha_fin:

        ventas_qs = ventas_qs.filter(
            fecha__date__lte=fecha_fin
        )

    resumen_periodo = ventas_qs.aggregate(
        total_facturado=Sum('totales'),
        cantidad_ventas=Count('id')
    )

    ventas_diarias = (
        ventas_qs
        .annotate(
            dia=TruncDay('fecha')
        )
        .values('dia')
        .annotate(
            total_dia=Sum('totales'),
            cantidad=Count('id')
        )
        .order_by('-dia')
    )

    totales_mensuales = (
        Venta.vigentes
        .all()
        .annotate(
            mes=TruncMonth('fecha')
        )
        .values('mes')
        .annotate(
            total_mes=Sum('totales'),
            cantidad=Count('id')
        )
        .order_by('-mes')
    )

    context = {
        'resumen_periodo': resumen_periodo,
        'ventas_diarias': ventas_diarias,
        'totales_mensuales': totales_mensuales,
        'fecha_inicio': fecha_inicio or '',
        'fecha_fin': fecha_fin or '',
    }

    return render(
        request,
        'informes.html',
        context
    )

# ============================================================
# COMPROBANTES, CAE Y ANULACIÓN
# ============================================================

@login_required
def descargar_remito_pdf(request, pk):
    """PDF del comprobante de la venta (factura con CAE o remito). ?nota=1: su nota de crédito."""
    venta = get_object_or_404(Venta.objects.select_related('cliente', 'medio_pago', 'vendedor'), pk=pk)
    nota = bool(request.GET.get('nota')) and bool(venta.nc_cae)
    nombre = f"{'NotaCredito' if nota else 'Comprobante'}_{venta.tipo_factura}_{venta.punto_venta}_{venta.pk:08d}.pdf"
    return FileResponse(comprobante.armar_pdf(venta, request.tenant, nota), as_attachment=True, filename=nombre)


descargar_factura_pdf = descargar_remito_pdf


@login_required
@require_POST
def venta_pedir_cae_view(request, pk):
    """Reintenta la factura de una venta que quedó sin CAE."""
    venta = get_object_or_404(Venta, pk=pk)
    if not venta.falta_cae:
        messages.info(request, 'Esta venta no tiene una factura pendiente.')
        return redirect('venta_detalle', pk=pk)
    problema = arca.problema_para_facturar(request.tenant, venta.cliente, venta.tipo_factura)
    if problema:
        messages.error(request, problema)
        return redirect('venta_detalle', pk=pk)
    try:
        arca.emitir_factura(venta, request.tenant)
        messages.success(request, f'Factura {venta.tipo_factura} {venta.numero} autorizada por ARCA.')
    except arca.ErrorArca as e:
        messages.error(request, str(e))
    return redirect('venta_detalle', pk=pk)


@login_required
@require_POST
def venta_anular_view(request, pk):
    """Anula la venta: vuelve el stock y, si tenía CAE, emite la nota de crédito. Solo gerencia (core/roles.py)."""
    motivo = request.POST.get('motivo', '').strip()
    if not motivo:
        messages.error(request, 'Escribí por qué se anula la venta.')
        return redirect('venta_detalle', pk=pk)
    try:
        venta = anular_venta(pk, request.user, motivo, request.tenant)
        messages.success(request, 'Venta anulada. El stock volvió al inventario.' + (
            f' Se emitió la nota de crédito {venta.nc_numero}.' if venta.nc_cae else ''))
    except (arca.ErrorArca, NoSePuedeAnular) as e:
        messages.error(request, f'La venta no se anuló. {e}')
    return redirect('venta_detalle', pk=pk)


# ============================================================
# MEDIOS DE PAGO
# ============================================================

from django.shortcuts import render, redirect, get_object_or_404
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from .models import MedioPago
from .forms import MedioPagoForm

@login_required
def medios_pago_list_view(request):
    medios = MedioPago.objects.all().order_by('id')
    return render(request, 'medios_pago_list.html', {'medios': medios})

@login_required
def medio_pago_form_view(request, pk=None):
    if pk:
        medio = get_object_or_404(MedioPago, pk=pk)
        titulo = "Editar Medio de Pago"
    else:
        medio = None
        titulo = "Nuevo Medio de Pago"

    if request.method == 'POST':
        form = MedioPagoForm(request.POST, instance=medio)
        if form.is_valid():
            form.save()
            messages.success(request, f'Medio de pago guardado exitosamente.')
            return redirect('medios_pago_list')
    else:
        form = MedioPagoForm(instance=medio)

    return render(request, 'medio_pago_form.html', {
        'form': form,
        'titulo': titulo,
        'medio': medio
    })
