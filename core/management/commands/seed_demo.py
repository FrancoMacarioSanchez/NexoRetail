"""Corralón de demostración: stock completo de materiales, clientes, presupuestos, ventas, envíos y solicitudes.

    python manage.py seed_demo                 # lo crea (si ya existe, no lo toca)
    python manage.py seed_demo --nueva-clave   # otra contraseña para los usuarios demo
    python manage.py seed_demo --rehacer       # lo borra y lo crea de nuevo
    python manage.py seed_demo --borrar        # lo borra (schema incluido)

Solo toca el corralón marcado como demo (schema rtldemo y email demo@corexit.tech). La contraseña se genera
al crearlo y se muestra una sola vez: no queda escrita en el repo (con --password se elige una).
Las ventas son remitos internos (X): el demo no tiene delegación en ARCA y nunca pide CAE.
El corralón demo no se manda al Hub en corex_push_metricas.
"""
import random
import secrets
from datetime import datetime, time, timedelta
from decimal import Decimal

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import connection
from django.utils import timezone
from django_tenants.utils import schema_context

from customers.models import Client, Domain

DEMO_SCHEMA = "rtldemo"
DEMO_EMAIL = "demo@corexit.tech"
D = Decimal


def _when(day, hour, minute=0):
    return timezone.make_aware(datetime.combine(day, time(hour, minute)))


class Command(BaseCommand):
    help = "Crea (o borra) el corralón de demostración con stock completo y movimientos inventados."

    def add_arguments(self, parser):
        parser.add_argument("--nombre", default="Corralón Demo")
        parser.add_argument("--dominio", help="Dominio del demo (por defecto rtldemo.<NEXO_TENANT_DOMAIN_BASE>)")
        parser.add_argument("--password", help="Contraseña de los usuarios demo (si no, se genera)")
        parser.add_argument("--dias", type=int, default=90)
        parser.add_argument("--nueva-clave", action="store_true")
        parser.add_argument("--rehacer", action="store_true")
        parser.add_argument("--borrar", action="store_true")

    def handle(self, *args, **o):
        tenant = Client.objects.filter(schema_name=DEMO_SCHEMA).first()
        if tenant and tenant.email != DEMO_EMAIL:
            raise CommandError(f"El schema {DEMO_SCHEMA} es de un corralón real (no es demo). No se toca.")
        if tenant and (o["borrar"] or o["rehacer"]):
            tenant.delete(force_drop=True)
            self.stdout.write(self.style.WARNING("Corralón demo borrado."))
            tenant = None
        if o["borrar"]:
            return

        password = o["password"] or secrets.token_urlsafe(9)
        if tenant:
            if not (o["nueva_clave"] or o["password"]):
                self.stdout.write("El corralón demo ya existe (no se tocó). "
                                  "Usá --nueva-clave para otra contraseña o --rehacer para empezar de cero.")
                return
            with schema_context(DEMO_SCHEMA):
                for u in get_user_model().objects.all():
                    u.set_password(password)
                    u.save(update_fields=["password"])
            self._resumen(tenant, password, "Contraseña nueva del corralón demo")
            return

        from customers.corex import dominio_para
        dominio = o["dominio"] or dominio_para(DEMO_SCHEMA)
        if Domain.objects.filter(domain=dominio).exists():
            raise CommandError(f"El dominio {dominio} ya está en uso.")
        self.stdout.write("Creando schema, migraciones y datos de ejemplo (puede tardar un minuto)...")
        tenant = Client(schema_name=DEMO_SCHEMA, nombre=o["nombre"], email=DEMO_EMAIL, cuit="20111111112",
                        telefono="0348 442-0000", direccion="Ruta 25 km 4, Escobar", condicion_fiscal="RI",
                        punto_venta="0001", delegacion_aprobada=False, activo=True,
                        pagado_hasta=timezone.localdate() + timedelta(days=3650))
        tenant.save()
        Domain.objects.create(domain=dominio, tenant=tenant, is_primary=True)
        with schema_context(DEMO_SCHEMA):
            self._cargar(password, o["dias"])
        connection.set_schema_to_public()
        self._resumen(tenant, password, "Corralón demo creado")

    # ------------------------------------------------------------------
    def _cargar(self, password, dias):
        from core import demo_catalogo as C
        from core.models import Empleado
        from construccion.models import SolicitudObra
        from productos.models import Categoria, Producto, Proveedor, Subcategoria
        from sales.models import (Chofer, Cliente, DetallePresupuesto, DetalleVenta, Envio, MedioPago, Presupuesto,
                                  Vehiculo, Venta)

        rnd = random.Random(2026)
        hoy = timezone.localdate()
        User = get_user_model()
        admin = User.objects.create_superuser("demo", DEMO_EMAIL, password, first_name="Cuenta", last_name="Demo")
        Empleado.objects.create(usuario=admin, rol="ADMIN", legajo="001")
        vendedores = [admin]
        for i, (user, nom, ape, rol) in enumerate(C.EMPLEADOS, start=2):
            u = User.objects.create_user(user, f"{user}@demo.corexit.tech", password, first_name=nom, last_name=ape,
                                         is_staff=True)
            Empleado.objects.create(usuario=u, rol=rol, legajo=f"{i:03d}")
            if rol == "VENDEDOR":
                vendedores.append(u)

        medios = {}
        for nombre, interno in [("Efectivo", True), ("Transferencia", True), ("Cuenta corriente", True),
                                ("Mercado Pago", False), ("Tarjeta de débito", False), ("Tarjeta de crédito", False)]:
            medios[nombre], _ = MedioPago.objects.get_or_create(nombre=nombre, defaults={"permite_comprobante_interno": interno})

        proveedores = [Proveedor.objects.create(nombre=n, cuit=c, telefono=t, direccion=d,
                                                correo=f"ventas{i}@proveedor-demo.com")
                       for i, (n, c, t, d) in enumerate(C.PROVEEDORES)]
        productos, n = [], 0
        for cat, subs in C.CATALOGO.items():
            categoria = Categoria.objects.create(nombre=cat)
            for sub, items in subs.items():
                subcat = Subcategoria.objects.create(categoria=categoria, nombre=sub)
                for nombre, precio, unidad, stock, obra in items:
                    n += 1
                    precio = D(precio)
                    p = Producto.objects.create(
                        sku=f"NX{n:04d}", codigo_barras=f"7799990{n:05d}", nombre=nombre, precio=precio,
                        costo=(precio * D(rnd.choice(["0.62", "0.68", "0.72"]))).quantize(D("0.01")),
                        alicuota=D("21.00"), categoria=categoria, subcategoria=subcat, unidad_medida=unidad,
                        stock_actual=D(stock), stock_critico=D(max(1, stock // 8)),
                        **{k: D(str(v)) if k != "rol_construccion" else v for k, v in obra.items()})
                    p.proveedores.add(proveedores[C.PROVEEDOR_DE[sub]])
                    productos.append(p)

        clientes = [Cliente.objects.create(nombre=nom, apellido=ape, condicion_fiscal=cf, cuit=cuit, direcciones=dire,
                                           mail=f"cliente{i}@ejemplo.com", telefono=f"11 4{rnd.randint(100, 999)}-{rnd.randint(1000, 9999)}")
                    for i, (nom, ape, cf, cuit, dire) in enumerate(C.CLIENTES)]
        vehiculos = [Vehiculo.objects.create(patente=p, modelo=m, capacidad_carga_kg=D(c)) for p, m, c in C.VEHICULOS]
        choferes = [Chofer.objects.create(nombre=nom, apellido=ape, dni=dni, licencia_conducir=lic,
                                          telefono="11 5000-0000") for nom, ape, dni, lic in C.CHOFERES]

        # Presupuestos (de obra o de mostrador); cerca del 70 % se convierte en venta.
        grupos = {}
        for p in productos:
            grupos.setdefault(p.subcategoria.nombre, []).append(p)
        obra_gruesa = grupos["Ladrillos y bloques"] + grupos["Cementos y cales"] + grupos["Áridos"] + grupos["Hierros y mallas"]
        for d in range(dias, -1, -1):
            dia = hoy - timedelta(days=d)
            if dia.weekday() == 6:
                continue
            for _ in range(rnd.randint(3, 9) if dia.weekday() < 5 else rnd.randint(2, 5)):
                cliente = rnd.choice(clientes)
                vendedor = rnd.choice(vendedores)
                momento = _when(dia, rnd.choice([8, 9, 10, 11, 12, 15, 16, 17]), rnd.randint(0, 59))
                base = obra_gruesa if rnd.random() < 0.6 else productos
                elegidos = rnd.sample(base, rnd.randint(2, 7))
                pres = Presupuesto.objects.create(cliente=cliente, presupuestante=vendedor,
                                                  fecha_entrega=dia + timedelta(days=rnd.randint(1, 7)))
                neto, costo, iva = D("0"), D("0"), {}
                lineas = []
                for p in elegidos:
                    if p.unidad_medida in ("M3",):
                        cant = D(rnd.choice(["1", "2", "3", "4", "6"]))
                    elif p.rol_construccion == "LADRILLO":
                        cant = D(rnd.choice([200, 300, 500, 800, 1000, 1500]))
                    elif p.precio > 100000:
                        cant = D(1)
                    else:
                        cant = D(rnd.choice([1, 2, 4, 5, 10, 20, 30]))
                    cant = min(cant, max(D(1), p.stock_actual))
                    DetallePresupuesto.objects.create(presupuesto=pres, producto=p, cantidad=cant,
                                                      precio_unitario_historico=p.precio)
                    sub = cant * p.precio
                    neto += sub
                    costo += cant * p.costo
                    clave = str(p.alicuota)
                    iva[clave] = iva.get(clave, 0) + float(sub * p.alicuota / D(100))
                    lineas.append((p, cant))
                total = (neto + D(str(round(sum(iva.values()), 2)))).quantize(D("0.01"))
                Presupuesto.objects.filter(pk=pres.pk).update(
                    fecha_creacion=momento, costo_total=costo, ganancia_total=neto - costo,
                    iva_total_discriminado=iva, total=total)

                if rnd.random() > 0.7 or (d == 0 and rnd.random() < 0.5):
                    continue  # presupuesto abierto
                cuenta_corriente = cliente.condicion_fiscal in ("RI", "MT") and rnd.random() < 0.35
                medio = medios["Cuenta corriente"] if cuenta_corriente else medios[rnd.choice(["Efectivo", "Transferencia"])]
                envio = rnd.random() < 0.55
                costo_envio = D(rnd.choice([15000, 25000, 35000])) if envio else D(0)
                venta = Venta.objects.create(
                    presupuesto=pres, vendedor=vendedor, cliente=cliente, costo_total=costo, ganancia_total=neto - costo,
                    iva_total_discriminado=iva, tipo_factura="X", receptor=f"{cliente.nombre} {cliente.apellido or ''}".strip(),
                    costo_envio=costo_envio, medio_pago=medio, punto_venta="0001", totales=total + costo_envio,
                    estado_pago="IMPAGA" if cuenta_corriente and d < 40 and rnd.random() < 0.6 else "SALDADA")
                Venta.objects.filter(pk=venta.pk).update(fecha=momento + timedelta(minutes=rnd.randint(10, 240)))
                for p, cant in lineas:
                    DetalleVenta.objects.create(venta=venta, producto=p, cantidad=cant, precio_unitario_historico=p.precio)
                    p.stock_actual -= cant
                    Producto.objects.filter(pk=p.pk).update(stock_actual=p.stock_actual)
                if envio:
                    programada = dia + timedelta(days=rnd.randint(0, 3))
                    estado = "E" if programada < hoy else rnd.choice(["P", "A", "C"])
                    Envio.objects.create(venta=venta, fecha_programada=programada, estado=estado,
                                         vehiculo=rnd.choice(vehiculos), chofer=rnd.choice(choferes),
                                         direccion_entrega=(cliente.direcciones or "A coordinar").replace("Obra: ", ""))

            # Reposición semanal: lo que bajó del crítico vuelve a su nivel.
            if dia.weekday() == 0:
                for p in productos:
                    if p.stock_actual <= p.stock_critico * 2:
                        p.stock_actual += p.stock_critico * 8
                        Producto.objects.filter(pk=p.pk).update(stock_actual=p.stock_actual)

        # Unos pocos productos quedan en stock crítico para que se vea la alerta.
        for p in rnd.sample(productos, 6):
            Producto.objects.filter(pk=p.pk).update(stock_actual=max(D(0), p.stock_critico - 1))

        for i, (nombre, tel, msj) in enumerate(C.SOLICITUDES):
            s = SolicitudObra.objects.create(nombre=nombre, telefono=tel, mensaje=msj,
                                             estado=["NUEVA", "NUEVA", "CONTACTADA", "PRESUPUESTADA"][i],
                                             proyecto={"demo": True}, materiales=[])
            SolicitudObra.objects.filter(pk=s.pk).update(creada=timezone.now() - timedelta(days=i * 2, hours=3))

    def _resumen(self, tenant, password, titulo):
        dominio = tenant.domains.filter(is_primary=True).first()
        with schema_context(DEMO_SCHEMA):
            from productos.models import Producto
            from sales.models import Presupuesto, Venta
            usuarios = ", ".join(get_user_model().objects.values_list("username", flat=True))
            conteo = (f"Productos: {Producto.objects.count()} · Presupuestos: {Presupuesto.objects.count()} · "
                      f"Ventas: {Venta.objects.count()}")
        self.stdout.write(self.style.SUCCESS(f"{titulo}: {tenant.nombre} → {dominio.domain if dominio else '(sin dominio)'}"))
        self.stdout.write(f"  {conteo}")
        self.stdout.write(f"  Usuarios: {usuarios}")
        self.stdout.write(self.style.WARNING(f"  Contraseña (se muestra una sola vez): {password}"))
