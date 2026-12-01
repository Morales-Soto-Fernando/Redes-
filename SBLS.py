#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
subneteo.py — Calculadora de subneteo y VLSM con procedimiento y tabla.

Tres tipos de ejercicio:
  1) Subredes       : "al segmento X se le piden N redes"  (longitud fija)
  2) Hosts (VLSM)   : "dividir X en redes de a, b, c host"  (máscara distinta por red)
  3) Hosts (única)  : lo mismo, pero una sola máscara para todas las redes

Uso interactivo:   python3 subneteo.py
Uso directo:
  python3 subneteo.py subredes 15.0.0.0/8 520
  python3 subneteo.py vlsm     150.75.0.0/16 850 120 120 250 75 20
  python3 subneteo.py unica    190.168.5.0/255.255.0.0 25 64 17 75 30
Opciones:  --mostrar N   (primeras y últimas N subredes, por omisión 10)
           --prefijo     (mostrar también /prefijo en la columna Segmento)
           --docx ARCHIVO.docx    --csv ARCHIVO.csv

Convención de la clase:  1ª IP útil = segmento + 1,  Gateway = broadcast − 1,
Última IP útil = gateway − 1.  Los host disponibles (2^m − 2) incluyen al gateway.
"""
import argparse
import csv
import ipaddress
import sys

ORD = {1: "primer", 2: "segundo", 3: "tercer", 4: "cuarto"}
HEADERS = ["Segmento", "Máscara", "1ª IP útil", "Última IP útil", "Gateway", "Broadcast"]


# ----------------------------------------------------------------------------
# utilidades
# ----------------------------------------------------------------------------
def fmt(n):
    return f"{n:,}"


def ceil_log2(x):
    return (x - 1).bit_length() if x > 1 else 0


def ip(n):
    return str(ipaddress.IPv4Address(n))


def bin_ip(n):
    s = format(n, "032b")
    return ".".join(s[i:i + 8] for i in range(0, 32, 8))


def mask_int(pre):
    return (0xFFFFFFFF << (32 - pre)) & 0xFFFFFFFF if pre > 0 else 0


def mask_dec(pre):
    return ip(mask_int(pre))


def mask_bin(pre):
    return bin_ip(mask_int(pre))


def salto_info(pre):
    """(n.º de octeto donde cae el último bit de red, salto, valor de la máscara en ese octeto)"""
    octi = (pre - 1) // 8 if pre > 0 else 0
    val = (mask_int(pre) >> (8 * (3 - octi))) & 0xFF
    return octi + 1, 256 - val, val


def min_host_bits(h):
    """Menor m (≥ 2) con 2^m − 2 ≥ h."""
    m = 2
    while 2 ** m - 2 < h:
        m += 1
    return m


def parse_red(texto, prefijo=None):
    """'190.168.5.0/16', '190.168.5.0/255.255.0.0' o ('190.168.5.0', '16'|'/16'|'255.255.0.0')
    -> (dirección como int, prefijo)"""
    texto = texto.strip()
    if "/" in texto and prefijo is None:
        texto, prefijo = texto.split("/", 1)
    if prefijo is None:
        raise ValueError("Falta el prefijo o la máscara.")
    prefijo = str(prefijo).strip().lstrip("/")
    try:
        direccion = int(ipaddress.IPv4Address(texto.strip()))
    except ipaddress.AddressValueError:
        raise ValueError(f"'{texto.strip()}' no es una dirección IPv4 válida (ej. 190.168.5.0).")
    if prefijo.isdigit():
        pre = int(prefijo)
        if not 0 <= pre <= 30:
            raise ValueError("El prefijo debe estar entre 0 y 30 (se necesitan al menos 2 bits de host).")
    else:
        try:
            pre = ipaddress.IPv4Network("0.0.0.0/" + prefijo).prefixlen
        except (ValueError, ipaddress.NetmaskValueError):
            raise ValueError(f"'{prefijo}' no es un prefijo ni una máscara válida (ej. 16, /16 o 255.255.0.0).")
        if not 0 <= pre <= 30:
            raise ValueError("La máscara debe dejar al menos 2 bits de host.")
    return direccion, pre


def and_lineas(direccion, pre):
    """Muestra el AND bit a bit entre la IP y la máscara (dirección de red real)."""
    m = mask_int(pre)
    red = direccion & m
    return [
        f"IP      {ip(direccion):<16} = {bin_ip(direccion)}",
        f"Máscara {mask_dec(pre):<16} = {bin_ip(m)}",
        f"AND     {ip(red):<16} = {bin_ip(red)}   <- dirección de red",
    ]


def fila(etiqueta, hosts, seg, pre, pool_fin):
    """Datos de una red: segmento, 1ª, última, gateway y broadcast según la convención de la clase."""
    tam = 2 ** (32 - pre)
    bc = seg + tam - 1
    return dict(etiqueta=etiqueta, hosts=hosts, seg=seg, pre=pre, mask=mask_dec(pre),
                first=ip(seg + 1), last=ip(bc - 2), gw=ip(bc - 1), bc=ip(bc),
                bc_int=bc, siguiente=ip(bc + 1), outside=bc > pool_fin, tam=tam)


def alinear(valor, tam):
    return (valor + tam - 1) // tam * tam


class Resultado:
    def __init__(self, titulo):
        self.titulo = titulo
        self.datos = []      # líneas de "Datos"
        self.avisos = []
        self.bloques = []    # en orden: ("paso", título, [líneas]) o ("tabla", dict)

    def paso(self, titulo, lineas):
        self.bloques.append(("paso", titulo, lineas))

    def tabla(self, titulo, headers, rows, outside=()):
        self.bloques.append(("tabla", dict(titulo=titulo, headers=headers, rows=rows, outside=set(outside))))

    @property
    def tablas(self):
        return [b[1] for b in self.bloques if b[0] == "tabla"]


def filas_a_tabla(filas, con_hosts, con_prefijo, primera="Red"):
    headers = [primera] + (["Host req."] if con_hosts else []) + HEADERS
    rows, fuera = [], []
    for i, f in enumerate(filas):
        if f is None:                              # separador "..."
            rows.append(["..."] * len(headers))
            continue
        seg = ip(f["seg"]) + (f"/{f['pre']}" if con_prefijo else "")
        rows.append([str(f["etiqueta"])] + ([fmt(f["hosts"])] if con_hosts else [])
                    + [seg, f["mask"], f["first"], f["last"], f["gw"], f["bc"]])
        if f["outside"]:
            fuera.append(i)
    return headers, rows, fuera


def sugerir_segmento(res, inicio, pre, total_necesario, generar, con_hosts, con_prefijo):
    """Cuando no caben: máscara de segmento que sí alcanza, su AND y la asignación repetida desde esa red."""
    hb = ceil_log2(total_necesario)
    hb = max(hb, 2)
    nueva = 32 - hb
    if nueva >= pre:                  # no hay nada que ampliar
        return
    red = inicio & mask_int(nueva)
    lineas = [
        f"Se necesitan al menos {fmt(total_necesario)} direcciones; la potencia de 2 que las cubre es "
        f"2^{hb} = {fmt(2 ** hb)}, es decir {hb} bits de host (ceros al final de la máscara).",
        f"Máscara del segmento ampliado: {mask_dec(nueva)} = {mask_bin(nueva)}",
        f"Frente a la máscara dada ({mask_dec(pre)}) se apagan {pre - nueva} bit(s) de red, "
        f"por lo que el segmento se hace {2 ** (pre - nueva)} veces más grande.",
        "Dirección de red real (AND entre la dirección dada y la máscara ampliada):",
    ] + ["   " + l for l in and_lineas(inicio, nueva)] + [
        f"Broadcast del segmento ampliado: {ip(red + 2 ** hb - 1)}",
        f"Rango: {ip(red)} a {ip(red + 2 ** hb - 1)} ({fmt(2 ** hb)} direcciones).",
    ]
    res.paso("Variante: segmento ampliado para que sí quepan", lineas)
    filas, _ = generar(red, red + 2 ** hb - 1)
    h, r, f = filas_a_tabla(filas, con_hosts, con_prefijo)
    res.tabla(f"Variante con máscara de segmento {mask_dec(nueva)} (red {ip(red)})", h, r, f)


# ----------------------------------------------------------------------------
# 1) SUBREDES (longitud fija)
# ----------------------------------------------------------------------------
def resolver_subredes(direccion, pre, n_redes, mostrar=10, con_prefijo=False):
    res = Resultado(f"Subneteo: {ip(direccion)} (máscara actual {mask_dec(pre)}), {n_redes} redes")
    pool_red = direccion & mask_int(pre)
    pool_fin = pool_red + 2 ** (32 - pre) - 1
    n = ceil_log2(n_redes)
    nuevo = pre + n
    if nuevo > 30:
        res.avisos.append(f"No alcanza: con {n} bits prestados el prefijo sería /{nuevo} y no quedarían "
                          f"2 bits de host. Revisa el segmento o el número de redes.")
        return res
    tam = 2 ** (32 - nuevo)
    octeto, salto, val = salto_info(nuevo)

    res.datos = [
        f"Segmento: {ip(direccion)}   Máscara actual: {mask_dec(pre)} = {mask_bin(pre)}",
        f"Host disponibles con la máscara actual: 2^{32 - pre} − 2 = {fmt(2 ** (32 - pre) - 2)}",
        f"Redes requeridas: {fmt(n_redes)}",
    ]
    if direccion != pool_red:
        res.avisos.append(f"{ip(direccion)} no es dirección de red con la máscara {mask_dec(pre)} "
                          f"(la dirección de red real es {ip(pool_red)}). Se toma {ip(direccion)} como punto "
                          f"de partida, alineado al tamaño de la subred.")
        res.paso("Dirección de red real (AND)", and_lineas(direccion, pre))
    prueba = "" if n == 0 else f"2^{n - 1} = {fmt(2 ** (n - 1))} (no alcanza); "
    res.paso("Paso 1. Bits que se piden prestados", [
        f"Se busca n con 2^n ≥ {fmt(n_redes)}:  {prueba}2^{n} = {fmt(2 ** n)} (cumple)  →  n = {n}",
        f"Subredes que se generan: {fmt(2 ** n)}   (sobran {fmt(2 ** n - n_redes)} sin usar)",
    ])
    res.paso("Paso 2. Máscara nueva, host y salto", [
        f"Máscara nueva: {mask_dec(nuevo)} = {mask_bin(nuevo)}   (se encienden {n} bits más que la actual)",
        f"Bits de host que quedan: m = {32 - nuevo}  →  host por subred = 2^{32 - nuevo} − 2 = {fmt(tam - 2)}",
        f"Salto de red: 256 − {val} = {salto}  (se aplica en el {ORD[octeto]} octeto)",
        f"Segmento k = base + (k − 1) × salto",
    ])

    inicio = alinear(direccion, tam)
    k_ultimo = n_redes - 1
    if n_redes <= 2 * mostrar:
        idx = list(range(n_redes))
    else:
        idx = list(range(mostrar)) + [None] + list(range(n_redes - mostrar, n_redes))
    filas = []
    for k in idx:
        if k is None:
            filas.append(None)
            continue
        filas.append(fila(k + 1, None, inicio + k * tam, nuevo, pool_fin))
    h, r, f = filas_a_tabla(filas, False, con_prefijo, "N.º")

    if n_redes > 1 and direccion == pool_red:
        bits_k = format(k_ultimo, f"0{n}b") if n else ""
        base_bits = format(pool_red, "032b")[:pre]
        todo = base_bits + bits_k + "0" * (32 - nuevo)
        todo = ".".join(todo[i:i + 8] for i in range(0, 32, 8))
        res.paso(f"Paso 3. Ubicar la última subred (la número {fmt(n_redes)}) en binario", [
            f"k − 1 = {k_ultimo} escrito con {n} bits = {bits_k}",
            f"Se colocan esos bits justo después de los {pre} bits de red y los bits de host van en 0:",
            f"   {todo}  =  {ip(inicio + k_ultimo * tam)}",
        ])
    if inicio + n_redes * tam - 1 > pool_fin:
        res.avisos.append("Las subredes se salen del segmento dado (la dirección de partida está desplazada).")
    res.tabla("Tabla de direccionamiento" +
              ("" if n_redes <= 2 * mostrar else f" (primeras {mostrar} y últimas {mostrar} de {fmt(n_redes)})"),
              h, r, f)
    return res


# ----------------------------------------------------------------------------
# 2) HOSTS con VLSM
# ----------------------------------------------------------------------------
def asignar_vlsm(hosts, inicio, pool_fin):
    items = sorted([(h, i + 1) for i, h in enumerate(hosts)], key=lambda t: (-t[0], t[1]))
    cur, filas = inicio, []
    for h, idx in items:
        m = min_host_bits(h)
        tam = 2 ** m
        cur = alinear(cur, tam)
        filas.append(fila(f"R{idx}", h, cur, 32 - m, pool_fin))
        cur += tam
    return filas


def resolver_vlsm(direccion, pre, hosts, con_prefijo=False):
    res = Resultado(f"VLSM: {ip(direccion)} (máscara actual {mask_dec(pre)}), host: {', '.join(map(str, hosts))}")
    pool_red = direccion & mask_int(pre)
    pool_fin = pool_red + 2 ** (32 - pre) - 1
    res.datos = [f"Segmento: {ip(direccion)}   Máscara actual: {mask_dec(pre)} = {mask_bin(pre)}",
                 f"Host requeridos (orden del enunciado): {', '.join(map(str, hosts))}"]
    if direccion != pool_red:
        res.avisos.append(f"{ip(direccion)} no es dirección de red con la máscara {mask_dec(pre)} "
                          f"(la dirección de red real es {ip(pool_red)}). Se toma {ip(direccion)} como punto "
                          f"de partida de la asignación.")
        res.paso("Dirección de red real (AND)", and_lineas(direccion, pre))

    filas = asignar_vlsm(hosts, direccion, pool_fin)
    res.paso("Paso 1. Ordenar de mayor a menor número de host",
             ["  >  ".join(f"{f['etiqueta']} ({fmt(f['hosts'])})" for f in filas),
              "(si dos redes piden lo mismo se respeta el orden del enunciado)"])
    lin = []
    for f in filas:
        m = 32 - f["pre"]
        octeto, salto, val = salto_info(f["pre"])
        prev = f"2^{m - 1} − 2 = {fmt(2 ** (m - 1) - 2)} (no alcanza); " if m > 2 else ""
        lin.append(f"{f['etiqueta']} ({fmt(f['hosts'])} host): {prev}2^{m} − 2 = {fmt(2 ** m - 2)} (cumple) → m = {m}")
        lin.append(f"      máscara {f['mask']} = {mask_bin(f['pre'])}   salto 256 − {val} = {salto} "
                   f"({ORD[octeto]} octeto)")
    res.paso("Paso 2. Bits de host, máscara y salto de cada red", lin)

    total = sum(f["tam"] for f in filas)
    cabe = all(not f["outside"] for f in filas)
    suma = " + ".join(fmt(f["tam"]) for f in filas)
    l3 = [f"Bloques: {suma} = {fmt(total)} direcciones.",
          f"El segmento tiene 2^{32 - pre} = {fmt(2 ** (32 - pre))} direcciones."]
    l3.append("Sí caben todas las redes." if cabe else
              f"{fmt(total)} > {fmt(2 ** (32 - pre))}: NO caben; las filas marcadas con FUERA quedan "
              f"fuera del segmento dado.")
    res.paso("Paso 3. Verificar que todo cabe en el segmento", l3)
    res.paso("Paso 4. Asignación consecutiva",
             ["Segmento siguiente = broadcast anterior + 1.  1ª IP útil = segmento + 1; Broadcast = siguiente − 1;",
              "Gateway = broadcast − 1; Última IP útil = gateway − 1."])
    h, r, f = filas_a_tabla(filas, True, con_prefijo)
    res.tabla("Tabla de direccionamiento", h, r, f)
    res.paso("Resultado", [f"Direcciones asignadas: {fmt(total)}.  Siguiente segmento libre: {filas[-1]['siguiente']}"])
    if not cabe:
        sugerir_segmento(res, direccion, pre, total,
                         lambda red, fin: (asignar_vlsm(hosts, red, fin), None), True, con_prefijo)
    return res


# ----------------------------------------------------------------------------
# 3) HOSTS con una sola máscara
# ----------------------------------------------------------------------------
def asignar_unica(hosts, inicio, pool_fin, pre_nuevo):
    tam = 2 ** (32 - pre_nuevo)
    cur = alinear(inicio, tam)
    filas = []
    for i, h in enumerate(hosts):
        filas.append(fila(f"R{i + 1}", h, cur, pre_nuevo, pool_fin))
        cur += tam
    return filas


def resolver_unica(direccion, pre, hosts, con_prefijo=False):
    res = Resultado(f"Máscara única: {ip(direccion)} (máscara actual {mask_dec(pre)}), host: "
                    f"{', '.join(map(str, hosts))}")
    pool_red = direccion & mask_int(pre)
    pool_fin = pool_red + 2 ** (32 - pre) - 1
    grande = max(hosts)
    m = min_host_bits(grande)
    nuevo = 32 - m
    tam = 2 ** m
    octeto, salto, val = salto_info(nuevo)
    n = nuevo - pre
    redes = len(hosts)
    res.datos = [f"Segmento: {ip(direccion)}   Máscara actual: {mask_dec(pre)} = {mask_bin(pre)}",
                 f"Host requeridos: {', '.join(map(str, hosts))}   ({redes} redes, una sola máscara para todas)"]
    if direccion != pool_red:
        res.avisos.append(f"{ip(direccion)} no es dirección de red con la máscara {mask_dec(pre)} "
                          f"(la dirección de red real es {ip(pool_red)}). Se toma {ip(direccion)} como punto "
                          f"de partida de la asignación.")
        res.paso("Dirección de red real (AND)", and_lineas(direccion, pre))
    res.paso("Paso 1. La red más grande decide la máscara", [
        f"Red más grande: {fmt(grande)} host.  2^{m - 1} − 2 = {fmt(2 ** (m - 1) - 2)} (no alcanza); "
        f"2^{m} − 2 = {fmt(tam - 2)} (cumple)  →  m = {m} bits de host",
        f"Máscara: {mask_dec(nuevo)} = {mask_bin(nuevo)}",
        f"Host por red: {fmt(tam - 2)}.   Salto: 256 − {val} = {salto} ({ORD[octeto]} octeto)",
    ])
    if n < 0:
        res.avisos.append(f"La máscara {mask_dec(nuevo)} que necesita la red más grande es más corta que la del "
                          f"segmento ({mask_dec(pre)}): esa red no cabe en el segmento dado.")
    disponibles = 2 ** n if n >= 0 else 0
    cabe_n = disponibles >= redes
    res.paso("Paso 2. ¿Alcanzan las subredes?", [
        f"Máscara actual : {mask_bin(pre)}",
        f"Máscara nueva  : {mask_bin(nuevo)}",
        f"Bits que cambian de 0 a 1: n = {max(n, 0)}  →  2^{max(n, 0)} = {fmt(disponibles)} subredes "
        f"(se piden {redes})  →  " + ("SÍ alcanza." if cabe_n else "NO alcanza."),
    ])
    if not cabe_n:
        res.avisos.append(f"Con la máscara {mask_dec(nuevo)} el segmento solo da {fmt(disponibles)} subredes y se "
                          f"piden {redes}. Si en cambio eliges una máscara que dé {redes} subredes, la red de "
                          f"{fmt(grande)} host ya no cabe: ninguna máscara única cumple ambas cosas.")
    filas = asignar_unica(hosts, direccion, pool_fin, nuevo)
    res.paso("Paso 3. Segmentos con el salto",
             ["Segmento k = base + (k − 1) × salto.  1ª IP útil = segmento + 1; Broadcast = siguiente − 1;",
              "Gateway = broadcast − 1; Última IP útil = gateway − 1."])
    h, r, f = filas_a_tabla(filas, True, con_prefijo)
    res.tabla("Tabla de direccionamiento", h, r, f)
    disp_total = (tam - 2) * redes
    req_total = sum(hosts)
    res.paso("Paso 4. Aprovechamiento de los host", [
        "  ".join(f"{x['etiqueta']}: sobran {fmt(tam - 2 - x['hosts'])}" for x in filas),
        f"Host disponibles {fmt(disp_total)} − requeridos {fmt(req_total)} = {fmt(disp_total - req_total)} sin usar "
        f"({round((disp_total - req_total) / disp_total * 100)} %).   Direcciones usadas: {fmt(tam * redes)}.",
    ])
    if any(x["outside"] for x in filas):
        sugerir_segmento(res, direccion, pre, tam * redes,
                         lambda red, fin: (asignar_unica(hosts, red, fin, nuevo), None), True, con_prefijo)
    return res


# ----------------------------------------------------------------------------
# salida en pantalla
# ----------------------------------------------------------------------------
def tabla_texto(headers, rows, fuera):
    anchos = [max(len(str(c)) for c in col) for col in zip(headers, *rows)]
    linea = "+" + "+".join("-" * (a + 2) for a in anchos) + "+"
    def f(cs):
        return "| " + " | ".join(str(c).center(a) for c, a in zip(cs, anchos)) + " |"
    out = [linea, f(headers), linea]
    for i, r in enumerate(rows):
        out.append(f(r) + ("  <- FUERA del segmento" if i in fuera else ""))
    out.append(linea)
    return "\n".join(out)


def imprimir(res):
    print("\n" + "=" * 78)
    print(res.titulo)
    print("=" * 78)
    for d in res.datos:
        print(d)
    for a in res.avisos:
        print(f"\n  ⚠  {a}")
    for b in res.bloques:
        if b[0] == "paso":
            print(f"\n{b[1]}")
            for l in b[2]:
                print("   " + l)
        else:
            t = b[1]
            print(f"\n{t['titulo']}")
            print(tabla_texto(t["headers"], t["rows"], t["outside"]))
    print()


# ----------------------------------------------------------------------------
# exportar
# ----------------------------------------------------------------------------
def exportar_csv(resultados, ruta):
    with open(ruta, "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.writer(fh)
        for res in resultados:
            w.writerow([res.titulo])
            for t in res.tablas:
                w.writerow([t["titulo"]])
                w.writerow(t["headers"])
                w.writerows(t["rows"])
                w.writerow([])


def exportar_docx(resultados, ruta):
    try:
        from docx import Document
        from docx.enum.section import WD_ORIENT
        from docx.oxml import OxmlElement
        from docx.oxml.ns import qn
        from docx.shared import Pt, Inches, RGBColor
        from docx.enum.text import WD_ALIGN_PARAGRAPH
    except ImportError:
        print("Para exportar a Word instala python-docx:  pip install python-docx")
        return False

    def sombrear(celda, color):
        tcPr = celda._tc.get_or_add_tcPr()
        shd = OxmlElement("w:shd")
        shd.set(qn("w:val"), "clear"); shd.set(qn("w:color"), "auto"); shd.set(qn("w:fill"), color)
        tcPr.append(shd)

    doc = Document()
    sec = doc.sections[0]
    sec.orientation = WD_ORIENT.LANDSCAPE
    sec.page_width, sec.page_height = sec.page_height, sec.page_width
    for lado in ("left_margin", "right_margin", "top_margin", "bottom_margin"):
        setattr(sec, lado, Inches(0.75))
    doc.styles["Normal"].font.name = "Arial"
    doc.styles["Normal"].font.size = Pt(10.5)

    for i, res in enumerate(resultados):
        if i:
            doc.add_page_break()
        doc.add_heading(res.titulo, level=1)
        for d in res.datos:
            doc.add_paragraph(d)
        for a in res.avisos:
            p = doc.add_paragraph()
            r = p.add_run("Nota: " + a)
            r.font.color.rgb = RGBColor(0xC5, 0x5A, 0x11)
        for bl in res.bloques:
            if bl[0] == "paso":
                doc.add_heading(bl[1], level=2)
                for l in bl[2]:
                    p = doc.add_paragraph()
                    p.paragraph_format.space_after = Pt(2)
                    r = p.add_run(l)
                    if l.startswith("   ") or l.lstrip().startswith(("IP ", "Máscara ", "AND ", "Máscara actual :", "Máscara nueva  :")):
                        r.font.name = "Courier New"; r.font.size = Pt(9)
            else:
                t = bl[1]
                doc.add_heading(t["titulo"], level=2)
                tabla = doc.add_table(rows=1, cols=len(t["headers"]))
                tabla.style = "Table Grid"
                for c, h in zip(tabla.rows[0].cells, t["headers"]):
                    c.text = ""
                    r = c.paragraphs[0].add_run(h)
                    r.bold = True; r.font.color.rgb = RGBColor(255, 255, 255); r.font.size = Pt(9.5)
                    c.paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.CENTER
                    sombrear(c, "1F3864")
                for ri, fila_ in enumerate(t["rows"]):
                    cells = tabla.add_row().cells
                    for c, v in zip(cells, fila_):
                        c.text = ""
                        r = c.paragraphs[0].add_run(str(v)); r.font.size = Pt(9.5)
                        c.paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.CENTER
                        if ri in t["outside"]:
                            sombrear(c, "FCE4D6")
    doc.save(ruta)
    return True


# ----------------------------------------------------------------------------
# entrada de datos
# ----------------------------------------------------------------------------
def numeros(texto):
    return [int(x) for x in texto.replace(",", " ").split()]


def pedir(texto, por_omision=None):
    s = input(texto).strip()
    return s if s else por_omision


def modo_interactivo():
    print(__doc__.split("Uso interactivo")[0])
    resultados = []
    while True:
        print("Tipo de ejercicio:")
        print("  1) Subredes: se piden N redes")
        print("  2) Hosts con VLSM: una máscara distinta por red")
        print("  3) Hosts con máscara única: la misma máscara para todas las redes")
        op = pedir("Opción [1/2/3]: ")
        if op not in ("1", "2", "3"):
            print("Opción no válida.\n")
            continue
        try:
            d = pedir("Dirección con la que empieza (ej. 190.168.5.0 o 190.168.5.0/16): ")
            pre = None
            if "/" not in d:
                pre = pedir("Prefijo o máscara (ej. 16, /16 o 255.255.0.0): ")
            direccion, prefijo = parse_red(d, pre)
            if op == "1":
                n = int(pedir("¿Cuántas subredes se requieren?: "))
                mostrar = int(pedir("¿Cuántas primeras y últimas mostrar? [10]: ", "10"))
                res = resolver_subredes(direccion, prefijo, n, mostrar)
            else:
                hosts = numeros(pedir("Host de cada red, en el orden del enunciado (ej. 850 120 120 250 75 20): "))
                if not hosts or min(hosts) < 1:
                    raise ValueError("Escribe al menos un número de host mayor que 0.")
                res = (resolver_vlsm if op == "2" else resolver_unica)(direccion, prefijo, hosts)
        except (ValueError, ipaddress.AddressValueError, ipaddress.NetmaskValueError) as e:
            print(f"\nDato no válido: {e}\n")
            continue
        imprimir(res)
        resultados.append(res)
        if (pedir("¿Otro ejercicio? [s/N]: ", "n") or "n").lower().startswith("s"):
            continue
        break
    ruta = pedir("¿Exportar a Word? Escribe un nombre (ej. ejercicio.docx) o Enter para omitir: ")
    if ruta:
        if not ruta.lower().endswith(".docx"):
            ruta += ".docx"
        if exportar_docx(resultados, ruta):
            print(f"Guardado: {ruta}")
    ruta = pedir("¿Exportar a CSV (para Excel)? Nombre o Enter para omitir: ")
    if ruta:
        if not ruta.lower().endswith(".csv"):
            ruta += ".csv"
        exportar_csv(resultados, ruta)
        print(f"Guardado: {ruta}")


def main():
    if len(sys.argv) == 1:
        modo_interactivo()
        return
    ap = argparse.ArgumentParser(description="Subneteo y VLSM con procedimiento y tabla.")
    ap.add_argument("tipo", choices=["subredes", "vlsm", "unica"])
    ap.add_argument("red", help="ej. 15.0.0.0/8, 190.168.5.0/16 o 190.168.5.0/255.255.0.0")
    ap.add_argument("cantidad", type=int, nargs="+",
                    help="subredes: el número de redes; vlsm/unica: host de cada red")
    ap.add_argument("--mostrar", type=int, default=10)
    ap.add_argument("--prefijo", action="store_true")
    ap.add_argument("--docx")
    ap.add_argument("--csv")
    a = ap.parse_args()
    try:
        direccion, pre = parse_red(a.red)
        if a.tipo == "subredes":
            res = resolver_subredes(direccion, pre, a.cantidad[0], a.mostrar, a.prefijo)
        elif a.tipo == "vlsm":
            res = resolver_vlsm(direccion, pre, a.cantidad, a.prefijo)
        else:
            res = resolver_unica(direccion, pre, a.cantidad, a.prefijo)
    except (ValueError, ipaddress.AddressValueError, ipaddress.NetmaskValueError) as e:
        sys.exit(f"Dato no válido: {e}")
    imprimir(res)
    if a.docx and exportar_docx([res], a.docx):
        print(f"Guardado: {a.docx}")
    if a.csv:
        exportar_csv([res], a.csv)
        print(f"Guardado: {a.csv}")


if __name__ == "__main__":
    try:
        main()
    except (EOFError, KeyboardInterrupt):
        print("\nSaliste del programa.")
