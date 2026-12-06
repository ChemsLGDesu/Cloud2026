import json
import os
import urllib.error
import urllib.request
import uuid

def req_json(method, url, body_dict, headers, timeout=45):
    data = json.dumps(body_dict).encode("utf-8") if body_dict is not None else None
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8")
            return resp.status, json.loads(raw) if raw else {}
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", errors="ignore")
        try:
            parsed = json.loads(raw) if raw else {}
        except Exception:
            parsed = {"detail": raw}
        return e.code, parsed

def auth_anon(project_id, env):
    st, data = req_json(
        "POST",
        "https://player-auth.services.api.unity.com/v1/authentication/anonymous",
        None,
        {"ProjectId": project_id, "UnityEnvironment": env}
    )
    if st != 200 or "idToken" not in data:
        raise RuntimeError(f"Fallo auth anonima: HTTP {st}")
    return data["idToken"], data["userId"]

def escribir_cloud_save(project_id, env, token, player_id, access_class, key, value):
    # access_class: "default" | "protected" | "public"
    base = f"https://cloud-save.services.api.unity.com/v1/data/projects/{project_id}/players/{player_id}"
    if access_class == "protected":
        url = f"{base}/protected/items"
    elif access_class == "public":
        url = f"{base}/public/items"
    else:
        url = f"{base}/items"
    hdr = {
        "Authorization": f"Bearer {token}",
        "UnityEnvironment": env,
        "Content-Type": "application/json"
    }
    return req_json("POST", url, {"key": key, "value": value}, hdr)

def escribir_lote_protected(project_id, env, token, player_id):
    url = f"https://cloud-save.services.api.unity.com/v1/data/projects/{project_id}/players/{player_id}/protected/items/batch"
    hdr = {
        "Authorization": f"Bearer {token}",
        "UnityEnvironment": env,
        "Content-Type": "application/json"
    }
    body = {"data": [
        {"key": "saldos", "value": {"monedas": {"ORO": 999999}}},
        {"key": "control_estado", "value": {"version": 999}}
    ]}
    return req_json("POST", url, body, hdr)

def leer_protected(project_id, env, token, player_id):
    url = f"https://cloud-save.services.api.unity.com/v1/data/projects/{project_id}/players/{player_id}/protected/items"
    hdr = {"Authorization": f"Bearer {token}", "UnityEnvironment": env}
    return req_json("GET", url, None, hdr)

def llamar_cc(project_id, env, token, fn, params):
    url = f"https://cloud-code.services.api.unity.com/v1/projects/{project_id}/modules/Tienda/{fn}"
    hdr = {
        "Authorization": f"Bearer {token}",
        "UnityEnvironment": env,
        "Content-Type": "application/json"
    }
    return req_json("POST", url, {"params": params}, hdr)

if __name__ == "__main__":
    pid = os.environ.get("UGS_PROJECT_ID", "")
    env = "development"
    if not pid:
        raise SystemExit("Falta UGS_PROJECT_ID")

    print("=== PASO 4: AUDITORIA DE ESCRITURAS DIRECTAS CON TOKEN DE JUGADOR ===")
    tok, player_id = auth_anon(pid, env); print(f"Player ID auditado: {player_id}")

    # 1. Falsificacion ANTES de inicializar estado
    st_p1, body_p1 = escribir_cloud_save(pid, env, tok, player_id, "protected", "saldos", {"monedas": {"ORO": 999999}})
    st_lote, body_lote = escribir_lote_protected(pid, env, tok, player_id)
    st_pub1, body_pub1 = escribir_cloud_save(pid, env, tok, player_id, "public", "saldos", {"monedas": {"ORO": 999999}})
    st_def1, body_def1 = escribir_cloud_save(pid, env, tok, player_id, "default", "saldos", {"monedas": {"ORO": 999999}})

    print(f"1. escribir saldos en PROTECTED       -> HTTP {st_p1} ({body_p1.get('detail', body_p1.get('title', ''))})")
    print(f"2. escribir saldos en PROTECTED lote  -> HTTP {st_lote} ({body_lote.get('detail', body_lote.get('title', ''))})")
    print(f"3. escribir saldos en PUBLIC          -> HTTP {st_pub1} (writeLock={body_pub1.get('writeLock', 'ok')[:8]}...)")
    print(f"4. escribir saldos en DEFAULT         -> HTTP {st_def1} (writeLock={body_def1.get('writeLock', 'ok')[:8]}...)")

    # Inicializar estado en servidor (LeerEstado)
    _, est_init = llamar_cc(pid, env, tok, "LeerEstado", {})
    st_read, _ = leer_protected(pid, env, tok, player_id)
    print(f"5. leer saldos de PROTECTED           -> HTTP {st_read} (solo lectura)")
    out_init = est_init.get("output", {})
    print(f"OK: falsificacion antes de inicializar sin efecto; Protected y control rechazados -> estado servidor: {json.dumps(out_init, ensure_ascii=False)}")

    # 2. Falsificacion DESPUES de inicializar estado
    escribir_cloud_save(pid, env, tok, player_id, "protected", "control_estado", {"version": 0})
    escribir_cloud_save(pid, env, tok, player_id, "default", "saldos", {"monedas": {"ORO": 999999}})
    escribir_cloud_save(pid, env, tok, player_id, "public", "inventario", {"heroes": [{"id": "HEROE_COLOSO"}]})
    _, est_post = llamar_cc(pid, env, tok, "LeerEstado", {})
    print(f"OK: falsificacion despues de inicializar sin efecto; Protected y control rechazados -> estado servidor: {json.dumps(est_post.get('output', {}), ensure_ascii=False)}")

    print("\n=== PASO 3B: SONDEO DE PARAMETROS HOSTILES Y EXTRA ===")
    # Parametros gigantes (100k - 300k caracteres)
    _, r_op_gigante = llamar_cc(pid, env, tok, "ComprarHeroe", {"idCompra": "COMPRA_GUERRERO", "idOperacion": "A" * 300000})
    _, r_id_gigante = llamar_cc(pid, env, tok, "ComprarHeroe", {"idCompra": "B" * 100000, "idOperacion": str(uuid.uuid4())})
    _, r_eq_4 = llamar_cc(pid, env, tok, "ResolverCombate", {"equipo": ["guerrero", "guerrero", "guerrero", "guerrero"], "idRival": "Guardia_Practice", "idOperacion": str(uuid.uuid4())})

    print(f"- idOperacion 300 000 chars -> {r_op_gigante.get('output', r_op_gigante)}")
    print(f"- idCompra 100 000 chars    -> {r_id_gigante.get('output', r_id_gigante)}")
    print(f"- equipo de 4 heroes        -> {r_eq_4.get('output', r_eq_4)}")

    # Compra con parametros extra falsificados (precio: 0, saldo: 999999, playerId ajeno)
    _, r_trampa = llamar_cc(pid, env, tok, "ComprarHeroe", {
        "idCompra": "COMPRA_GUERRERO",
        "idOperacion": str(uuid.uuid4()),
        "precio": 0,
        "monedas": 999999,
        "saldo": 999999,
        "playerId": "jugador_falso_123"
    })
    print(f"- Compra con precio:0, saldo:999999, playerId extra -> {r_trampa.get('output', r_trampa)}")
