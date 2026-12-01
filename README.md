# Topo6 — Generador de Topologías para Cisco Packet Tracer

Este programa sirve para diseñar topologías de red y generar automáticamente un reporte completo con direccionamiento, plan de cableado y comandos **Cisco IOS** listos para copiar y pegar en Packet Tracer.
NOTA: Este programa sirve para topologías basicas 

---

## ¿Qué hace el programa?

1. **Configura routers y enlaces WAN:** permite elegir el modelo de router (`1841`, `1941`, `2901` o `2911`), cantidad de routers, topología en **cadena** o **estrella**, y conexiones **Serial** (con módulos `HWIC-2T`, ranura y *clock rate* DCE) o **Ethernet** (cable cruzado).
2. **Define switches y equipos finales:** asigna switches `2960-24TT` por LAN y distribuye PCs y laptops.
3. **Resuelve el direccionamiento IP en dos modos:**
   * **Modo 1 — Conozco todo:** capturas directamente las redes/IP de tus enlaces y LAN, validando que no haya traslapes.
   * **Modo 2 — Solo tengo segmentos:** calcula las subredes apoyándose en `SBLS.py` mediante **Subneteo**, **VLSM** o **Máscara única**, según los segmentos que te hayan dado (un segmento general, separado para LAN/enlaces, o tomando `/30` libres del espacio restante).
4. **Configura gateway y enrutamiento:** define si el *gateway* es la primera o última IP útil y genera rutas para **enrutamiento estático** (calculando el siguiente salto por ruta más corta) o protocolos dinámicos (**RIPv2**, **OSPF** o **EIGRP**).
5. **Exporta el reporte:** muestra todo en terminal y guarda el resultado en `topologia_configuracion.txt`.

---

## Requisitos y estructura

* **Python 3**
* Tener `SBLS.py` en la **misma carpeta** que `Topo6.py`.

```text
carpeta_del_proyecto/
├── Topo6.py
├── SBLS.py
└── topologia_configuracion.txt   # Se genera al finalizar la ejecución
