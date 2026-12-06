import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import os
import statistics
import threading
import time
import urllib.error
import urllib.request
import uuid
from red_mala import ProxyRedMala

def post_json(url, body_dict, headers, timeout=15, opener=None):
    data = json.dumps(body_dict).encode("utf-8") if body_dict is not None else b""
    req = urllib.request.Request(url, data=data, headers=headers, method="POST")
    fn = opener.open if opener else urllib.request.urlopen
    t0 = time.perf_counter()
    try:
        with fn(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8")
            ms = (time.perf_counter() - t0) * 1000.0
            return resp.status, json.loads(raw) if raw else {}, ms
    except urllib.error.HTTPError as e:
        ms = (time.perf_counter() - t0) * 1000.0
        raw = e.read().decode("utf-8", errors="ignore")
        try:
            parsed = json.loads(raw) if raw else {}
        except Exception:
            parsed = {"error": raw}
        return e.code, parsed, ms
    except Exception as e:
        ms = (time.perf_counter() - t0) * 1000.0
        return 0, {"error": str(e)}, ms

def crear_jugador(project_id, env, opener=None):
    url = "https://player-auth.services.api.unity.com/v1/authentication/anonymous"
    status, data, ms = post_json(url, None, {"ProjectId": project_id, "UnityEnvironment": env}, timeout=12, opener=opener)
    if status != 200 or "idToken" not in data:
        raise RuntimeError(f"Auth fallo HTTP {status}")
    return data["idToken"], ms

def crear_jugadores_lotes(n, project_id, env):
    tokens = []
    while len(tokens) < n:
        lote = min(4, n - len(tokens))
        with ThreadPoolExecutor(max_workers=lote) as pool:
            futs = [pool.submit(crear_jugador, project_id, env) for _ in range(lote)]
            for f in futs:
                tokens.append(f.result()[0])
        if len(tokens) < n:
            time.sleep(0.35)
    return tokens

def llamar_cc(project_id, env, token, fn, payload, timeout=15, opener=None):
    url = f"https://cloud-code.services.api.unity.com/v1/projects/{project_id}/modules/Tienda/{fn}"
    hdr = {
        "Authorization": f"Bearer {token}",
        "UnityEnvironment": env,
        "Content-Type": "application/json"
    }
    return post_json(url, {"params": payload}, hdr, timeout=timeout, opener=opener)

def disparar_con_barrera(tareas, concurrencia):
    barrera = threading.Barrier(min(concurrencia, len(tareas)))
    def envuelta(tarea):
        barrera.wait(timeout=60)
        return tarea()
    with ThreadPoolExecutor(max_workers=concurrencia) as pool:
        return list(pool.map(envuelta, tareas))

def resumir_latencias(etiqueta, resultados, duracion_total_s):
    latencias = [r[2] for r in resultados]
    fallos = sum(1 for r in resultados if r[0] >= 400 or r[0] == 0)
    lat_ord = sorted(latencias)
    p95_idx = min(len(lat_ord) - 1, int(len(lat_ord) * 0.95))
    rps = len(resultados) / max(duracion_total_s, 0.001)
    print(f"{etiqueta:<22} | n={len(resultados):<3} | medio={statistics.mean(latencias):6.1f} ms | mediana={statistics.median(latencias):6.1f} ms | p95={lat_ord[p95_idx]:6.1f} ms | peor={max(latencias):6.1f} ms | fallos={fallos} | {rps:5.1f} req/s")

def escenario_red_mala(project_id, env):
    proxy = ProxyRedMala(port=8899, latencia_ms=2000, perdida=0.30)
    proxy.start()
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({
        "http": "http://127.0.0.1:8899",
        "https": "http://127.0.0.1:8899"
    }))
    try:
        t_sesion = time.perf_counter()
        # 1. Inicio de sesión con reintentos (max 12)
        t0 = time.perf_counter()
        token = None
        intentos_auth = 0
        for _ in range(12):
            intentos_auth += 1
            try:
                token, _ = crear_jugador(project_id, env, opener=opener)
                break
            except Exception:
                time.sleep(0.2)
        t_auth = time.perf_counter() - t0

        # 2. Estado inicial con reintentos (max 12)
        t0 = time.perf_counter()
        intentos_estado = 0
        for _ in range(12):
            intentos_estado += 1
            st, _, _ = llamar_cc(project_id, env, token, "LeerEstado", {}, timeout=10, opener=opener)
            if st == 200:
                break
        t_estado = time.perf_counter() - t0

        # 3. Compra con mismo idOperacion (max 12 intentos)
        id_compra = str(uuid.uuid4())
        t0 = time.perf_counter()
        intentos_compra = 0
        for _ in range(12):
            intentos_compra += 1
            st, _, _ = llamar_cc(project_id, env, token, "ComprarHeroe", {"idCompra": "COMPRA_GUERRERO", "idOperacion": id_compra}, timeout=10, opener=opener)
            if st == 200:
                break
        t_compra = time.perf_counter() - t0

        # 4. Combate con mismo idOperacion (max 12 intentos)
        id_combate = str(uuid.uuid4())
        t0 = time.perf_counter()
        intentos_combate = 0
        for _ in range(12):
            intentos_combate += 1
            st, _, _ = llamar_cc(project_id, env, token, "ResolverCombate", {"equipo": ["guerrero"], "idRival": "Guardia_Practice", "idOperacion": id_combate}, timeout=10, opener=opener)
            if st == 200:
                break
        t_combate = time.perf_counter() - t0

        total_s = time.perf_counter() - t_sesion
        print(f"Sesión bajo red mala (2000 ms, 30% perdida): total={total_s:.2f} s | auth={t_auth:.2f}s ({intentos_auth} int) | estado={t_estado:.2f}s ({intentos_estado} int) | compra={t_compra:.2f}s ({intentos_compra} int) | combate={t_combate:.2f}s ({intentos_combate} int)")
    finally:
        proxy.stop()

def escenario_repetir(project_id, env, n):
    # Serie
    tok_serie = crear_jugadores_lotes(1, project_id, env)[0]
    llamar_cc(project_id, env, tok_serie, "LeerEstado", {})
    op_compra = str(uuid.uuid4())
    res_c_serie = [llamar_cc(project_id, env, tok_serie, "ComprarHeroe", {"idCompra": "COMPRA_GUERRERO", "idOperacion": op_compra}) for _ in range(n)]
    op_comb = str(uuid.uuid4())
    res_b_serie = [llamar_cc(project_id, env, tok_serie, "ResolverCombate", {"equipo": ["guerrero"], "idRival": "Guardia_Practice", "idOperacion": op_comb}) for _ in range(n)]
    _, est_serie, _ = llamar_cc(project_id, env, tok_serie, "LeerEstado", {})

    # Paralelo (mismo idOperacion x N a la vez)
    tok_par = crear_jugadores_lotes(1, project_id, env)[0]
    llamar_cc(project_id, env, tok_par, "LeerEstado", {})
    op_compra_p = str(uuid.uuid4())
    res_c_par = disparar_con_barrera([lambda: llamar_cc(project_id, env, tok_par, "ComprarHeroe", {"idCompra": "COMPRA_GUERRERO", "idOperacion": op_compra_p}) for _ in range(n)], n)
    op_comb_p = str(uuid.uuid4())
    res_b_par = disparar_con_barrera([lambda: llamar_cc(project_id, env, tok_par, "ResolverCombate", {"equipo": ["guerrero"], "idRival": "Guardia_Practice", "idOperacion": op_comb_p}) for _ in range(n)], n)
    _, est_par, _ = llamar_cc(project_id, env, tok_par, "LeerEstado", {})

    print(f"[REPETIR SERIE x{n}] Compra msgs={[r[1].get('output',{}).get('Mensaje') for r in res_c_serie]}")
    print(f"[REPETIR SERIE x{n}] Combate msgs={[r[1].get('output',{}).get('Mensaje') for r in res_b_serie]}")
    print(f"[REPETIR SERIE x{n}] Estado final={est_serie.get('output',{})}")
    print(f"[REPETIR PARALELO x{n}] Compra msgs={[r[1].get('output',{}).get('Mensaje') for r in res_c_par]}")
    print(f"[REPETIR PARALELO x{n}] Combate msgs={[r[1].get('output',{}).get('Mensaje') for r in res_b_par]}")
    print(f"[REPETIR PARALELO x{n}] Estado final={est_par.get('output',{})}")

def escenario_carga(project_id, env, n, tipo):
    tokens = crear_jugadores_lotes(n, project_id, env)
    # Inicializar estado en lotes de 10
    with ThreadPoolExecutor(max_workers=10) as pool:
        list(pool.map(lambda t: llamar_cc(project_id, env, t, "LeerEstado", {}), tokens))
    if tipo == "combate":
        with ThreadPoolExecutor(max_workers=10) as pool:
            list(pool.map(lambda t: llamar_cc(project_id, env, t, "ComprarHeroe", {"idCompra": "COMPRA_GUERRERO", "idOperacion": str(uuid.uuid4())}), tokens))
        tareas = [lambda t=tok: llamar_cc(project_id, env, t, "ResolverCombate", {"equipo": ["guerrero"], "idRival": "Guardia_Practice", "idOperacion": str(uuid.uuid4())}) for tok in tokens]
    else:
        tareas = [lambda t=tok: llamar_cc(project_id, env, t, "ComprarHeroe", {"idCompra": "COMPRA_GUERRERO", "idOperacion": str(uuid.uuid4())}) for tok in tokens]
    t0 = time.perf_counter()
    res = disparar_con_barrera(tareas, n)
    dur = time.perf_counter() - t0
    resumir_latencias(f"{n} {tipo}s", res, dur)

def escenario_carrera(project_id, env, jugadores=20):
    tokens = crear_jugadores_lotes(jugadores, project_id, env)
    un_exito = 0
    dobles = 0
    for tok in tokens:
        llamar_cc(project_id, env, tok, "LeerEstado", {})
        t1 = lambda: llamar_cc(project_id, env, tok, "ComprarHeroe", {"idCompra": "COMPRA_GUERRERO", "idOperacion": str(uuid.uuid4())})
        t2 = lambda: llamar_cc(project_id, env, tok, "ComprarHeroe", {"idCompra": "COMPRA_GUERRERO", "idOperacion": str(uuid.uuid4())})
        r1, r2 = disparar_con_barrera([t1, t2], 2)
        o1 = r1[1].get("output", {})
        o2 = r2[1].get("output", {})
        exitos = int(bool(o1.get("Exito"))) + int(bool(o2.get("Exito")))
        if exitos == 1:
            un_exito += 1
        elif exitos >= 2:
            dobles += 1
    print(f"[CARRERA {jugadores} jugadores] un_exito={un_exito}/{jugadores} | dobles={dobles}/{jugadores}")

if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--escenario", choices=["red_mala", "repetir", "combate", "compra", "carrera"], required=True)
    p.add_argument("--peticiones", type=int, default=50)
    p.add_argument("--env", default="development")
    args = p.parse_args()
    pid = os.environ.get("UGS_PROJECT_ID", "")
    if not pid:
        raise SystemExit("Falta UGS_PROJECT_ID en variables de entorno.")

    if args.escenario == "red_mala":
        escenario_red_mala(pid, args.env)
    elif args.escenario == "repetir":
        escenario_repetir(pid, args.env, args.peticiones)
    elif args.escenario in ("combate", "compra"):
        escenario_carga(pid, args.env, args.peticiones, args.escenario)
    elif args.escenario == "carrera":
        escenario_carrera(pid, args.env, jugadores=20)

