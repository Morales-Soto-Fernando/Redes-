#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Topo6.py
Generador de topologias para Cisco Packet Tracer.

Dos modos (pensados como opciones del menu del programa principal):
  1) Conozco todo        -> capturas las IP de las LAN y de los enlaces.
  2) Solo tengo segmentos -> el programa hace subneteo / VLSM / mascara unica
                             con SBLS.py (formato de la clase) y usa esas redes.

Despues, en ambos modos: gateway, enrutamiento y un .txt con el calculo,
el plan de cableado, el direccionamiento y los comandos Cisco IOS.

REQUISITO: SBLS.py debe estar en la misma carpeta que este archivo.

Para usarlo desde otro programa:
    import Topo6
    Topo6.opcion_conozco_todo()
    Topo6.opcion_solo_segmentos()
"""

import ipaddress
import sys
from collections import deque
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path

try:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
except NameError:
    pass
import SBLS as sb   # calculos de subneteo / VLSM de la clase (sin cambios)

# ============================================================================
# CATALOGO DE EQUIPOS
# ============================================================================
ROUTERS = {
    '1': {'modelo': '1841', 'eth': ['FastEthernet0/0', 'FastEthernet0/1'], 'slots': [0, 1]},
    '2': {'modelo': '1941', 'eth': ['GigabitEthernet0/0', 'GigabitEthernet0/1'], 'slots': [0, 1]},
    '3': {'modelo': '2901', 'eth': ['GigabitEthernet0/0', 'GigabitEthernet0/1'], 'slots': [0, 1, 2, 3]},
    '4': {'modelo': '2911', 'eth': ['GigabitEthernet0/0', 'GigabitEthernet0/1',
                                    'GigabitEthernet0/2'], 'slots': [0, 1, 2, 3]},
}
SWITCH = '2960-24TT'
MAX_EQUIPOS_SWITCH = 23          # Fa0/1 va al router; Fa0/2 a Fa0/24 para equipos
CLOCKS_VALIDOS = [1200, 2400, 4800, 9600, 19200, 38400, 56000, 64000, 72000,
                  125000, 128000, 148000, 250000, 500000, 800000, 1000000,
                  1300000, 2000000, 4000000]
ARCHIVO_SALIDA = 'topologia_configuracion.txt'
METODOS = [('1', 'Subneteo: "al segmento se le piden N redes"'),
           ('2', 'VLSM: host de cada red (mascara distinta por red)'),
           ('3', 'Mascara unica: host de cada red, misma mascara para todas')]


# ============================================================================
# ENTRADA DE DATOS
# ============================================================================
def titulo(texto):
    print('\n' + '=' * 70)
    print(f'  {texto}')
    print('=' * 70)


def pedir(msg, defecto=None):
    r = input(msg).strip()
    return r if r else defecto


def si_no(msg, defecto=True):
    sufijo = ' [S/n]: ' if defecto else ' [s/N]: '
    while True:
        r = (pedir(msg + sufijo, 'S' if defecto else 'N') or '').upper()
        if r in ('S', 'SI', 'Y'):
            return True
        if r in ('N', 'NO'):
            return False
        print('  Responde S o N.')


def entero(msg, minimo=0, defecto=None, maximo=None):
    etiqueta = f' [{defecto}]' if defecto is not None else ''
    while True:
        r = pedir(f'{msg}{etiqueta}: ', None if defecto is None else str(defecto))
        try:
            v = int(r)
            if v >= minimo and (maximo is None or v <= maximo):
                return v
        except (TypeError, ValueError):
            pass
        rango = f'entre {minimo} y {maximo}' if maximo is not None else f'mayor o igual a {minimo}'
        print(f'  Escribe un numero entero {rango}.')


def opcion(enunciado, opciones, defecto='1'):
    print('\n' + enunciado)
    for k, t in opciones:
        print(f'  {k}) {t}')
    validas = {k for k, _ in opciones}
    while True:
        v = pedir(f'Opcion [{defecto}]: ', defecto)
        if v in validas:
            return v
        print('  Opcion no valida.')


def leer_iface(msg):
    """Lee algo como 192.168.10.0/24 o 175.10.10.0/255.255.0.0 (conserva la parte de host)."""
    while True:
        r = pedir(msg)
        try:
            return ipaddress.IPv4Interface(r)
        except Exception:
            print('  Direccion invalida. Ejemplo: 192.168.10.0/24')


def leer_ip_en_red(msg, net, distinta=None):
    while True:
        try:
            ip = ipaddress.IPv4Address(pedir(msg))
        except Exception:
            print('  IP invalida.')
            continue
        if ip not in net or ip in (net.network_address, net.broadcast_address):
            print(f'  La IP debe ser util dentro de {net}.')
        elif distinta is not None and ip == distinta:
            print('  No puede repetirse la IP del otro extremo.')
        else:
            return ip


def leer_segmento(msg):
    """Acepta 190.168.5.0/16, 190.168.5.0/255.255.0.0 o la IP y luego el prefijo (como SBLS)."""
    while True:
        d = pedir(msg)
        if not d:
            print('  Escribe un segmento.')
            continue
        try:
            pre = None if '/' in d else pedir('    Prefijo o mascara (ej. 24, /24 o 255.255.255.0): ')
            return sb.parse_red(d, pre)
        except ValueError as e:
            print(f'  {e}')


def red_clasica(net):
    """Red con clase (la que pide 'network' en RIP)."""
    o = int(str(net.network_address).split('.')[0])
    pre = 8 if o < 128 else 16 if o < 192 else 24
    return ipaddress.IPv4Network(f'{net.network_address}/{pre}', strict=False)


# ============================================================================
# ROUTERS Y ENLACES
# ============================================================================
def paso_routers(cfg):
    titulo('PASO 1: ROUTERS Y ENLACES ENTRE ELLOS')
    k = opcion('Modelo de router:',
               [(k, f"Cisco {v['modelo']}  (puertos LAN: {', '.join(v['eth'])})")
                for k, v in ROUTERS.items()])
    modelo = ROUTERS[k]
    n = entero('\nCuantos routers lleva la topologia', 2, 3, 20)

    forma = opcion('Como estan conectados los routers?',
                   [('1', 'En cadena (Router0 - Router1 - Router2 ...)'),
                    ('2', 'En estrella (todos contra un router central)')])
    central = 0
    if forma == '2':
        central = entero(f'Numero del router central (0 a {n-1})', 0, 0, n - 1)
        pares = [(central, i) for i in range(n) if i != central]
    else:
        pares = [(i, i + 1) for i in range(n - 1)]
    grado = {r: sum(r in p for p in pares) for r in range(n)}

    print('\nConexiones entre routers (se hacen en automatico):')
    for i, (a, b) in enumerate(pares, 1):
        print(f'  Enlace {i}: Router{a} <-> Router{b}')

    while True:
        serial = opcion('Tipo de enlace entre routers:',
                        [('1', 'Serial (modulo HWIC-2T + cable Serial DCE)'),
                         ('2', 'Ethernet (cable cruzado)')]) == '1'
        if serial:
            break
        falta = [r for r in range(n) if grado[r] + 1 > len(modelo['eth'])]
        if not falta:
            break
        print(f"\n  AVISO: el Cisco {modelo['modelo']} tiene {len(modelo['eth'])} puertos Ethernet y "
              f"{', '.join(f'Router{r}' for r in falta)} necesita {max(grado[r] for r in falta) + 1} "
              '(1 LAN + enlaces). Usa enlace serial.')

    slot, clock = None, None
    if serial:
        modulos = {r: -(-grado[r] // 2) for r in range(n)}
        slots = modelo['slots']
        if max(modulos.values()) > len(slots):
            raise ValueError(f"El router central necesita {max(modulos.values())} HWIC-2T y el "
                             f"{modelo['modelo']} solo tiene {len(slots)} ranuras.")
        print('\nSe usara el modulo HWIC-2T (2 puertos seriales cada uno):')
        for r in range(n):
            print(f'  Router{r}: {modulos[r]} HWIC-2T  ({grado[r]} enlace(s) serial)')
        print('  Ranura 0 = la de la DERECHA (Serial0/0/x) | Ranura 1 = la de la IZQUIERDA (Serial0/1/x)')
        while True:
            slot = entero(f'Ranura donde instalaras el HWIC-2T ({min(slots)}-{max(slots)})',
                          min(slots), slots[0], max(slots))
            if max(modulos.values()) <= len([s for s in slots if s >= slot]):
                break
            print(f'  No caben {max(modulos.values())} modulos desde la ranura {slot}. Elige una menor.')
        while True:
            clock = entero('Frecuencia de reloj (clock rate) del lado DCE', 1200, 2000000)
            if clock in CLOCKS_VALIDOS:
                break
            print('  Valores validos en Packet Tracer:', ', '.join(map(str, CLOCKS_VALIDOS)))

    cfg.update(modelo=modelo, n=n, forma=forma, central=central, pares=pares, grado=grado,
               serial=serial, slot=slot, clock=clock, ocupadas=[], calculos=[],
               enlaces=[{'a': a, 'b': b} for a, b in pares])


def confirmar_ips_enlace(a, b, net, primera=None, otras=()):
    """Propone las IP de los extremos (.1 y .2) y deja corregirlas (incluso cambiar la red)."""
    ip = int(net.network_address) + 1 if primera is None else primera
    if ip + 1 >= int(net.broadcast_address):
        ip = int(net.network_address) + 1
    ip_a, ip_b = ipaddress.IPv4Address(ip), ipaddress.IPv4Address(ip + 1)
    print(f'    Router{a} = {ip_a}   Router{b} = {ip_b}   mascara {net.netmask}')
    if not si_no('    Son correctas?', True):
        while True:
            r = pedir(f'    Red del enlace (Enter = conservar {net}): ')
            if not r:
                break
            try:
                nueva = ipaddress.IPv4Interface(r).network
            except ValueError:
                print('  Red invalida. Ejemplo: 10.0.0.0/30')
                continue
            choque = next((o for o in otras if o != net and nueva.overlaps(o)), None)
            if nueva.prefixlen > 30:
                print('  El enlace necesita /30 o menor.')
            elif choque:
                print(f'  {nueva} se cruza con {choque}.')
            else:
                net = nueva
                break
        ip_a = leer_ip_en_red(f'    IP de Router{a}: ', net)
        ip_b = leer_ip_en_red(f'    IP de Router{b}: ', net, distinta=ip_a)
    return {'net': net, 'ip_a': str(ip_a), 'ip_b': str(ip_b)}


def paso_wan_manual(cfg):
    tipo_txt = 'seriales' if cfg['serial'] else 'Ethernet'
    print(f'\nEscribe la red de cada enlace {tipo_txt} tal como aparece en el diagrama:')
    ocupadas = cfg['ocupadas']
    for e in cfg['enlaces']:
        while True:
            iface = leer_iface(f"  Enlace Router{e['a']} <-> Router{e['b']} (ej. 175.10.10.0/16): ")
            net = iface.network
            if net.prefixlen > 30:
                print('  El enlace necesita al menos 2 IP utiles (/30 o menor).')
                continue
            choque = next((o for o in ocupadas if net.overlaps(o)), None)
            if choque:
                print(f'  {net} se cruza con {choque}.')
                continue
            break
        # 175.10.10.0/16 -> Router a = 175.10.10.1, Router b = 175.10.10.2
        ip = int(iface.ip)
        if iface.ip == net.network_address or ip % 256 == 0:
            ip += 1
        e.update(confirmar_ips_enlace(e['a'], e['b'], net, ip, ocupadas))
        ocupadas.append(e['net'])


# ============================================================================
# SWITCHES Y EQUIPOS
# ============================================================================
def paso_switches(cfg):
    titulo('PASO 2: SWITCHES Y EQUIPOS FINALES')
    n, modelo = cfg['n'], cfg['modelo']
    cap = {r: len(modelo['eth']) - (0 if cfg['serial'] else cfg['grado'][r]) for r in range(n)}
    print(f'Modelo de switch: Cisco {SWITCH}. Cada switch es una LAN distinta.')
    num_sw = entero('Cuantos switches hay', 1, n, sum(cap.values()))

    # Switch i -> Router i; si hay mas switches que routers, se reparten
    # entre los routers que aun tengan puertos Ethernet libres.
    carga = {r: 0 for r in range(n)}
    lans = []
    for i in range(num_sw):
        if i < n:
            r = i
        else:
            r = min((x for x in range(n) if carga[x] < cap[x]), key=lambda x: (carga[x], x))
        carga[r] += 1
        lans.append({'i': i, 'switch': f'Switch{i}', 'router': r, 'pcs': 0, 'laps': 0})
    print('\nAsignacion automatica:')
    for l in lans:
        print(f"  LAN {l['i']+1}: {l['switch']} -> Router{l['router']}")

    if si_no('\nConectaras PCs/laptops a los switches?', True):
        if num_sw > 1 and si_no('Todos los switches llevan la misma cantidad de equipos?', True):
            pcs = entero('  PCs por switch', 0, 1, MAX_EQUIPOS_SWITCH)
            resto = MAX_EQUIPOS_SWITCH - pcs
            laps = entero('  Laptops por switch', 0, min(1, resto), resto)
            for l in lans:
                l['pcs'], l['laps'] = pcs, laps
        else:
            for l in lans:
                print(f"  {l['switch']} (Router{l['router']}):")
                l['pcs'] = entero('    PCs', 0, 1, MAX_EQUIPOS_SWITCH)
                resto = MAX_EQUIPOS_SWITCH - l['pcs']
                l['laps'] = entero('    Laptops', 0, min(1, resto), resto)
    cfg['lans'] = lans


def validar_lan(net, lan, otras):
    if net.prefixlen > 30:
        raise ValueError(f'{net}: una LAN necesita /30 o menor.')
    equipos = lan['pcs'] + lan['laps']
    if net.num_addresses - 3 < equipos:
        raise ValueError(f"{net}: no caben {equipos} equipos + gateway en LAN {lan['i']+1}.")
    choque = next((o for o in otras if net.overlaps(o)), None)
    if choque:
        raise ValueError(f'{net} se cruza con {choque}.')


def desc_lan(l):
    return f"LAN {l['i']+1} ({l['switch']} - Router{l['router']})"


def desc_enlace(j, e):
    return f"Enlace {j+1} (Router{e['a']} - Router{e['b']})"


# ============================================================================
# MODO 1: LAN CAPTURADAS A MANO
# ============================================================================
def paso_lans_manual(cfg):
    titulo('PASO 3: DIRECCIONES DE LAS LAN')
    ocupadas = cfg['ocupadas']
    for l in cfg['lans']:
        while True:
            net = leer_iface(f'  {desc_lan(l)} (ej. 192.168.10.0/24): ').network
            try:
                validar_lan(net, l, ocupadas)
                break
            except ValueError as e:
                print(f'  {e}')
        l['net'] = net
        ocupadas.append(net)


# ============================================================================
# MODO 2: SEGMENTOS -> SUBNETEO / VLSM / MASCARA UNICA (con SBLS)
# ============================================================================
def calcular(direccion, pre, metodo, items):
    """items: lista de (descripcion, host requeridos).
    Usa SBLS para el procedimiento y la tabla; devuelve (texto, [redes en el orden de items])."""
    pool_red = direccion & sb.mask_int(pre)
    pool_fin = pool_red + 2 ** (32 - pre) - 1
    hosts = [h for _, h in items]
    if metodo == '1':
        total = entero(f'  Cuantas redes se piden en total? (minimo {len(items)})', len(items), len(items))
        res = sb.resolver_subredes(direccion, pre, total)
        nuevo = pre + sb.ceil_log2(total)
        filas = []
        if nuevo <= 30:
            tam = 2 ** (32 - nuevo)
            inicio = sb.alinear(direccion, tam)
            filas = [sb.fila(k + 1, None, inicio + k * tam, nuevo, pool_fin) for k in range(len(items))]
        prefijo_et = 'N.o '
    elif metodo == '2':
        res = sb.resolver_vlsm(direccion, pre, hosts)
        filas = sb.asignar_vlsm(hosts, direccion, pool_fin)
        prefijo_et = 'R'
    else:
        res = sb.resolver_unica(direccion, pre, hosts)
        filas = sb.asignar_unica(hosts, direccion, pool_fin, 32 - sb.min_host_bits(max(hosts)))
        prefijo_et = 'R'

    # Equivalencia entre las etiquetas de la tabla y la topologia (no altera la tabla de clase).
    res.bloques.insert(0, ('paso', 'Redes de la topologia',
                           [f'{prefijo_et}{i+1} = {d}' + (f'  ({h} host)' if metodo != '1' else '')
                            for i, (d, h) in enumerate(items)]))
    buf = StringIO()
    with redirect_stdout(buf):
        sb.imprimir(res)
    texto = buf.getvalue()
    print(texto)

    if not filas:
        raise ValueError('El segmento no alcanza para ese numero de redes.')
    if any(f['outside'] for f in filas):
        raise ValueError('Las redes no caben en el segmento (revisa la variante sugerida arriba).')
    redes = [None] * len(items)
    for k, f in enumerate(filas):
        idx = int(str(f['etiqueta']).lstrip('R')) - 1 if metodo != '1' else k
        redes[idx] = ipaddress.IPv4Network((f['seg'], f['pre']))
    return texto, redes


def pedir_hosts_lan(lans, metodo):
    if metodo == '1':
        return [(desc_lan(l), None) for l in lans]
    print('\nHost requeridos de cada LAN (Enter = equipos conectados + 1 del gateway):')
    return [(desc_lan(l), entero(f'  {desc_lan(l)}', 1, l['pcs'] + l['laps'] + 1)) for l in lans]


def reservar_libre(base, prefijo, ocupadas):
    """Primera subred /prefijo de 'base' que no se cruza con nada de 'ocupadas'."""
    if prefijo < base.prefixlen:
        return None
    for net in base.subnets(new_prefix=prefijo):
        if not any(net.overlaps(o) for o in ocupadas):
            ocupadas.append(net)
            return net
    return None


def calcular_lans(lans, nombre_segmento):
    metodo = opcion('Metodo de calculo para las LAN:', METODOS)
    items = pedir_hosts_lan(lans, metodo)
    d, p = leer_segmento(f'\n{nombre_segmento} (ej. 192.168.1.0/24): ')
    texto, redes = calcular(d, p, metodo, items)
    return texto, redes, ipaddress.IPv4Network((d & sb.mask_int(p), p))


def calcular_enlaces(enlaces, nombre_segmento):
    items = [(desc_enlace(j, e), 2) for j, e in enumerate(enlaces)]
    mw = opcion('Metodo de calculo para los enlaces:',
                [('1', 'Subneteo: tantas redes como enlaces'),
                 ('2', 'VLSM: 2 host por enlace (/30)')], '2')
    d, p = leer_segmento(f'\n{nombre_segmento} (ej. 10.0.0.0/24): ')
    return calcular(d, p, '1' if mw == '1' else '2', items)


def enlaces_del_espacio_libre(enlaces, redes_lan, base):
    """Opcion 4: toma /30 libres del segmento de las LAN; si no alcanza, pide otro segmento."""
    ocupadas = list(redes_lan)
    redes = []
    for _ in enlaces:
        net = reservar_libre(base, 30, ocupadas)
        if net is None:
            break
        redes.append(net)
    if len(redes) == len(enlaces):
        lineas = [f'Enlaces tomados del espacio libre despues de las LAN ({base}):']
        lineas += [f'   {desc_enlace(j, e)}: {net}  mascara {net.netmask}'
                   for j, (e, net) in enumerate(zip(enlaces, redes))]
        texto = '\n'.join(lineas) + '\n'
        print('\n' + texto)
        return texto, redes
    print('\nEl segmento de las LAN no tiene espacio libre para todos los enlaces.')
    return calcular_enlaces(enlaces, 'Segmento para los enlaces')


def paso_segmentos(cfg):
    titulo('PASO 3: SEGMENTOS Y CALCULO')
    lans, enlaces = cfg['lans'], cfg['enlaces']
    tipo = opcion('Que segmentos te dieron?',
                  [('1', 'Solo un segmento general (de ahi salen LAN y enlaces, todo automatico)'),
                   ('2', 'Segmento general + segmento de los enlaces (las LAN salen del general)'),
                   ('3', 'Segmento general + segmento de las LAN (los enlaces salen del general)'),
                   ('4', 'Solo el segmento de las LAN (los enlaces se proponen en automatico)')])
    while True:
        try:
            calculos = []
            if tipo == '1':
                metodo = opcion('Metodo de calculo:', METODOS)
                items_lan = pedir_hosts_lan(lans, metodo)
                items_wan = [(desc_enlace(j, e), 2) for j, e in enumerate(enlaces)]
                d, p = leer_segmento('\nSegmento general (ej. 192.168.1.0/24): ')
                if metodo != '1':
                    print('  (Cada enlace entre routers se calcula como una red de 2 host.)')
                texto, redes = calcular(d, p, metodo, items_lan + items_wan)
                calculos.append(texto)
                redes_lan, redes_wan = redes[:len(lans)], redes[len(lans):]
            elif tipo == '2':
                texto, redes_lan, _ = calcular_lans(lans, 'Segmento general (para las LAN)')
                calculos.append(texto)
                texto, redes_wan = calcular_enlaces(enlaces, 'Segmento de los enlaces')
                calculos.append(texto)
            elif tipo == '3':
                texto, redes_lan, _ = calcular_lans(lans, 'Segmento de las LAN')
                calculos.append(texto)
                texto, redes_wan = calcular_enlaces(enlaces, 'Segmento general (para los enlaces)')
                calculos.append(texto)
            else:
                texto, redes_lan, base = calcular_lans(lans, 'Segmento de las LAN')
                calculos.append(texto)
                texto, redes_wan = enlaces_del_espacio_libre(enlaces, redes_lan, base)
                calculos.append(texto)
            todas = []
            for l, net in zip(lans, redes_lan):
                validar_lan(net, l, todas)
                todas.append(net)
            for net in redes_wan:
                choque = next((o for o in todas if net.overlaps(o)), None)
                if choque:
                    raise ValueError(f'El enlace {net} se cruza con {choque}.')
                todas.append(net)
            break
        except ValueError as e:
            print(f'\n  ERROR: {e}\n  Vuelve a capturar los segmentos.\n')

    for l, net in zip(lans, redes_lan):
        l['net'] = net
    cfg['ocupadas'].extend(redes_lan)
    cfg['calculos'] = calculos

    print('\nIP de los enlaces entre routers (Enter = aceptar):')
    for j, (e, net) in enumerate(zip(enlaces, redes_wan)):
        print(f'  {desc_enlace(j, e)}: {net}')
        otras = cfg['ocupadas'] + redes_wan[j + 1:]
        e.update(confirmar_ips_enlace(e['a'], e['b'], net, None, otras))
        cfg['ocupadas'].append(e['net'])


# ============================================================================
# GATEWAY Y ENRUTAMIENTO
# ============================================================================
def paso_gateway(cfg, defecto='1'):
    gw_primera = opcion('IP del gateway (interfaz del router hacia la LAN):',
                        [('1', 'Primera IP util'),
                         ('2', 'Ultima IP util (convencion de la clase: broadcast - 1)')], defecto) == '1'
    for l in cfg['lans']:
        l['gw'] = str(l['net'][1] if gw_primera else l['net'][-2])


def paso_ruteo(cfg):
    titulo('PASO 4: ENRUTAMIENTO')
    params = {}
    if opcion('Tipo de enrutamiento:', [('1', 'Estatico'), ('2', 'Dinamico')]) == '1':
        proto = 'static'
    else:
        p = opcion('Protocolo dinamico:', [('1', 'RIP version 2'), ('2', 'OSPF'), ('3', 'EIGRP')])
        proto = {'1': 'rip', '2': 'ospf', '3': 'eigrp'}[p]
        if proto == 'ospf':
            params['pid'] = entero('OSPF - numero de proceso', 1, 1, 65535)
            params['area'] = entero('OSPF - area', 0, 0)
        elif proto == 'eigrp':
            params['as'] = entero('EIGRP - numero de sistema autonomo (AS)', 1, 100, 65535)
    cfg['proto'], cfg['params'] = proto, params


# ============================================================================
# ARMADO AUTOMATICO DE LA TOPOLOGIA
# ============================================================================
def armar(cfg):
    n, modelo = cfg['n'], cfg['modelo']
    eth_libres = {r: list(modelo['eth']) for r in range(n)}
    for l in cfg['lans']:
        l['iface'] = eth_libres[l['router']].pop(0)

    if cfg['serial']:
        libres = {r: [f'Serial0/{s}/{p}' for s in modelo['slots'] if s >= cfg['slot'] for p in (0, 1)]
                  for r in range(n)}
    else:
        libres = eth_libres
    for e in cfg['enlaces']:
        e['if_a'] = libres[e['a']].pop(0)   # el router 'a' queda como DCE
        e['if_b'] = libres[e['b']].pop(0)

    pc, lap = 0, 0
    for l in cfg['lans']:
        hosts = (str(h) for h in l['net'].hosts() if str(h) != l['gw'])
        l['equipos'] = []
        puerto = 2
        for tipo, cant in (('PC', l['pcs']), ('Laptop', l['laps'])):
            for _ in range(cant):
                if tipo == 'PC':
                    nombre, pc = f'PC{pc}', pc + 1
                else:
                    nombre, lap = f'Laptop{lap}', lap + 1
                l['equipos'].append({'nombre': nombre, 'ip': next(hosts),
                                     'puerto_sw': f'FastEthernet0/{puerto}'})
                puerto += 1


def rutas_bfs(n, enlaces, origen):
    """Para cada router: (saltos, IP del siguiente salto desde 'origen')."""
    ady = {r: [] for r in range(n)}
    for e in enlaces:
        ady[e['a']].append((e['b'], e['ip_b']))
        ady[e['b']].append((e['a'], e['ip_a']))
    info = {origen: (0, None)}
    cola = deque([origen])
    while cola:
        r = cola.popleft()
        d, nh = info[r]
        for v, ip in ady[r]:
            if v not in info:
                info[v] = (d + 1, ip if r == origen else nh)
                cola.append(v)
    return info


# ============================================================================
# REPORTE / COMANDOS
# ============================================================================
def config_router(r, cfg):
    lans = [l for l in cfg['lans'] if l['router'] == r]
    enl = [e for e in cfg['enlaces'] if r in (e['a'], e['b'])]
    L = [f'! ==================== Router{r} ====================',
         'enable', 'configure terminal', f'hostname R{r}', 'no ip domain-lookup', '!']
    for l in lans:
        L += [f"interface {l['iface']}",
              f" description LAN{l['i']+1} hacia {l['switch']}",
              f" ip address {l['gw']} {l['net'].netmask}",
              ' no shutdown', 'exit', '!']
    for e in enl:
        es_a = (r == e['a'])
        iface, ip, vecino = (e['if_a'], e['ip_a'], e['b']) if es_a else (e['if_b'], e['ip_b'], e['a'])
        L += [f'interface {iface}', f' description Enlace hacia R{vecino}',
              f" ip address {ip} {e['net'].netmask}"]
        if cfg['serial'] and es_a:
            L.append(f" clock rate {cfg['clock']}")
        L += [' no shutdown', 'exit', '!']

    proto, p = cfg['proto'], cfg['params']
    locales = [l['net'] for l in lans] + [e['net'] for e in enl]
    if proto == 'static':
        info = rutas_bfs(cfg['n'], cfg['enlaces'], r)
        destinos = [(l['net'], [l['router']]) for l in cfg['lans']]
        destinos += [(e['net'], [e['a'], e['b']]) for e in cfg['enlaces']]
        rutas = []
        for net, duenos in destinos:
            if net in locales:
                continue
            alcanzables = [d for d in duenos if d in info]
            if not alcanzables:
                raise ValueError(f'R{r} no tiene camino hacia {net}.')
            dueno = min(alcanzables, key=lambda d: info[d][0])
            rutas.append((net, info[dueno][1]))
        for net, salto in sorted(rutas, key=lambda x: x[0]):
            L.append(f'ip route {net.network_address} {net.netmask} {salto}')
    elif proto == 'rip':
        L += ['router rip', ' version 2', ' no auto-summary']
        L += [f' network {c.network_address}' for c in sorted({red_clasica(x) for x in locales})]
        L.append('exit')
    elif proto == 'ospf':
        L.append(f"router ospf {p['pid']}")
        L += [f" network {x.network_address} {x.hostmask} area {p['area']}" for x in locales]
        L.append('exit')
    elif proto == 'eigrp':
        L += [f"router eigrp {p['as']}", ' no auto-summary']
        L += [f' network {x.network_address} {x.hostmask}' for x in locales]
        L.append('exit')
    L += ['end', 'write memory', '']
    return L


def generar_reporte(cfg):
    m, n = cfg['modelo'], cfg['n']
    nombres_proto = {'static': 'Estatico', 'rip': 'RIP v2', 'ospf': 'OSPF', 'eigrp': 'EIGRP'}
    L = []
    sep = '=' * 78

    L += [sep, 'REPORTE DE TOPOLOGIA - CISCO PACKET TRACER', sep,
          f"Routers   : {n} x Cisco {m['modelo']} (Router0 ... Router{n-1})",
          f"Forma     : {'Cadena' if cfg['forma'] == '1' else 'Estrella (central Router%d)' % cfg['central']}",
          f"Enlaces   : {'Serial (HWIC-2T), clock rate %d' % cfg['clock'] if cfg['serial'] else 'Ethernet'}",
          f"Switches  : {len(cfg['lans'])} x Cisco {SWITCH}",
          f"Equipos   : {sum(l['pcs'] for l in cfg['lans'])} PCs, {sum(l['laps'] for l in cfg['lans'])} laptops",
          f"Ruteo     : {nombres_proto[cfg['proto']]}", '']

    if cfg['calculos']:
        L += ['-' * 78, '0. CALCULO DE DIRECCIONAMIENTO (procedimiento y tabla)', '-' * 78]
        for t in cfg['calculos']:
            L.append(t.rstrip())
        L.append('')

    if cfg['serial']:
        L += ['-' * 78, '1. MODULOS (con el router APAGADO en la pestana Physical)', '-' * 78,
              'Ranura 0 = la de la DERECHA | Ranura 1 = la de la IZQUIERDA']
        for r in range(n):
            mods = -(-cfg['grado'][r] // 2)
            ranuras = [s for s in m['slots'] if s >= cfg['slot']][:mods]
            L.append(f"Router{r}: {mods} x HWIC-2T en ranura(s) {', '.join(map(str, ranuras))}  -> encender")
        L.append('')

    L += ['-' * 78, '2. PLAN DE CABLEADO', '-' * 78]
    for e in cfg['enlaces']:
        if cfg['serial']:
            L.append(f"Router{e['a']} {e['if_a']} <-> Router{e['b']} {e['if_b']}  | Serial DCE "
                     f"(clic primero en Router{e['a']}: queda como DCE)")
        else:
            L.append(f"Router{e['a']} {e['if_a']} <-> Router{e['b']} {e['if_b']}  | Copper Cross-Over")
    for l in cfg['lans']:
        L.append(f"Router{l['router']} {l['iface']} <-> {l['switch']} FastEthernet0/1  | Copper Straight-Through")
    for l in cfg['lans']:
        for q in l['equipos']:
            L.append(f"{q['nombre']} FastEthernet0 <-> {l['switch']} {q['puerto_sw']}  | Copper Straight-Through")
    L.append('')

    L += ['-' * 78, '3. TABLA DE DIRECCIONAMIENTO', '-' * 78,
          f"{'Equipo':<10}{'Interfaz':<21}{'IP':<17}{'Mascara':<17}Gateway"]
    for r in range(n):
        for l in cfg['lans']:
            if l['router'] == r:
                L.append(f"{'Router%d' % r:<10}{l['iface']:<21}{l['gw']:<17}{str(l['net'].netmask):<17}N/A")
        for e in cfg['enlaces']:
            if r == e['a']:
                L.append(f"{'Router%d' % r:<10}{e['if_a']:<21}{e['ip_a']:<17}{str(e['net'].netmask):<17}N/A")
            elif r == e['b']:
                L.append(f"{'Router%d' % r:<10}{e['if_b']:<21}{e['ip_b']:<17}{str(e['net'].netmask):<17}N/A")
    for l in cfg['lans']:
        for q in l['equipos']:
            L.append(f"{q['nombre']:<10}{'FastEthernet0':<21}{q['ip']:<17}{str(l['net'].netmask):<17}{l['gw']}")
    L.append('')

    L += ['-' * 78, '4. REDES', '-' * 78]
    for l in cfg['lans']:
        L.append(f"{desc_lan(l)}: {l['net']}  gateway {l['gw']}  broadcast {l['net'].broadcast_address}")
    for j, e in enumerate(cfg['enlaces']):
        L.append(f"{desc_enlace(j, e)}: {e['net']}")
    L.append('')

    L += ['-' * 78, '5. CONFIGURACION DE PCs/LAPTOPS (Desktop > IP Configuration > Static)', '-' * 78]
    hay = False
    for l in cfg['lans']:
        for q in l['equipos']:
            hay = True
            L.append(f"{q['nombre']:<10} IP {q['ip']:<16} Mascara {str(l['net'].netmask):<16} Gateway {l['gw']}")
    if not hay:
        L.append('No se conectaron PCs ni laptops.')
    L.append('')

    L += [sep, '6. COMANDOS CISCO IOS (copiar y pegar en la CLI de cada router)', sep, '']
    for r in range(n):
        L += config_router(r, cfg)

    L += ['-' * 78, '7. VERIFICACION', '-' * 78,
          'show ip interface brief', 'show ip route']
    if cfg['serial']:
        L.append(f"show controllers {cfg['enlaces'][0]['if_a']}   (confirma que el lado DCE tenga el reloj)")
    L += {'rip': ['show ip protocols'], 'ospf': ['show ip ospf neighbor'],
          'eigrp': ['show ip eigrp neighbors'], 'static': []}[cfg['proto']]
    L.append('Desde una PC: ping a una PC de otra LAN.')
    if cfg['serial']:
        L += ['', 'NOTA: si al cablear quedo el DCE del otro lado, mueve el "clock rate" a ese router.']
    return '\n'.join(L) + '\n'


def terminar(cfg):
    paso_ruteo(cfg)
    armar(cfg)
    texto = generar_reporte(cfg)
    print('\n' + texto)
    try:
        carpeta = Path(__file__).resolve().parent
    except NameError:
        carpeta = Path.cwd()
    salida = carpeta / ARCHIVO_SALIDA
    salida.write_text(texto, encoding='utf-8')
    print(f'Archivo generado: {salida}')
    return salida


# ============================================================================
# OPCIONES DEL MENU
# ============================================================================
def opcion_conozco_todo():
    """Modo 1: se conocen las IP de las LAN y de los enlaces."""
    titulo('TOPOLOGIA - CONOZCO TODO (LAN y enlaces con sus direcciones)')
    print('Pulsa Enter para aceptar el valor entre corchetes.')
    cfg = {}
    paso_routers(cfg)
    paso_wan_manual(cfg)
    paso_switches(cfg)
    paso_lans_manual(cfg)
    paso_gateway(cfg, '1')
    return terminar(cfg)


def opcion_solo_segmentos():
    """Modo 2: solo se conocen segmentos; se hace subneteo / VLSM / mascara unica."""
    titulo('TOPOLOGIA - SOLO TENGO SEGMENTOS (subneteo / VLSM)')
    print('Pulsa Enter para aceptar el valor entre corchetes.')
    cfg = {}
    paso_routers(cfg)
    paso_switches(cfg)
    paso_segmentos(cfg)
    paso_gateway(cfg, '2')
    return terminar(cfg)


def main():
    titulo('GENERADOR DE TOPOLOGIAS CISCO PACKET TRACER')
    modo = opcion('Que datos te dieron?',
                  [('1', 'Conozco todo: IP de las LAN y de los enlaces'),
                   ('2', 'Solo tengo segmentos: hay que hacer subneteo / VLSM')])
    if modo == '1':
        opcion_conozco_todo()
    else:
        opcion_solo_segmentos()


if __name__ == '__main__':
    try:
        main()
    except (KeyboardInterrupt, EOFError):
        print('\nPrograma finalizado.')
    except ValueError as e:
        print(f'\nNo se pudo generar la topologia: {e}')
