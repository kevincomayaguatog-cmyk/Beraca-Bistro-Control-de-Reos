import streamlit as st
import pandas as pd
from datetime import datetime, timedelta
import json, os
import gspread
from google.oauth2.service_account import Credentials

# ═══════════════════════════════════════════════════════
#  CONFIGURACIÓN
# ═══════════════════════════════════════════════════════
st.set_page_config(page_title="Beraca Bistro", page_icon="🍽️", layout="wide")

PRECIOS = {
    # Comidas
    "Almuerzo":                    2.50,
    "Cena":                        2.50,
    "Desayuno":                    2.50,
    # Productos con talla
    "Kit Ropa":                   16.00,
    "Kit Limpieza":                8.00,
    "Kit Completo (Ropa+Limp.)":  24.00,
    "Solo Ropa (Camisa+Short+Boxer)": 11.00,
    "Camisa":                      3.50,
    "Short":                       3.50,
    # Sin talla
    "Boxer":                       3.50,
    "Papel Higienico":             1.50,
    "Fardo Agua":                  2.00,
    "Sapos":                       4.00,
}

TALLA_ROPA     = {"Kit Ropa", "Kit Completo (Ropa+Limp.)", "Solo Ropa (Camisa+Short+Boxer)", "Camisa", "Short"}
SIN_EXPIRACION = {"Sapos", "Boxer", "Camisa", "Short"}

FRECUENCIAS = {
    "Kit Limpieza":                   7,
    "Kit Ropa":                      20,
    "Kit Completo (Ropa+Limp.)":     20,
    "Solo Ropa (Camisa+Short+Boxer)":20,
    "Fardo Agua":                     3,
    "Papel Higienico":                3,
}

CAMPO_FECHA = {
    "Kit Limpieza":                   "ult_kit_limpieza",
    "Kit Ropa":                       "ult_kit_ropa",
    "Kit Completo (Ropa+Limp.)":      "ult_kit_ropa",
    "Solo Ropa (Camisa+Short+Boxer)": "ult_kit_ropa",
    "Fardo Agua":                     "ult_fardo_agua",
    "Papel Higienico":                "ult_papel_higienico",
}

SHEET_ID      = "1EAP0jwE79EnyJsSgkVhQfDIId6j2HbDe8JFcxCZ1tnw"
ORDEN_TIEMPOS = ["Desayuno", "Almuerzo", "Cena"]

# Nombres de las hojas dentro del Google Sheet
HOJAS = {
    "reos":      "reos",
    "historico": "historico",
    "contador":  "contador",
    "recibos":   "recibos",
}

# ═══════════════════════════════════════════════════════
#  CONEXIÓN A GOOGLE SHEETS
# ═══════════════════════════════════════════════════════
SCOPES = [
    "https://www.googleapis.com/auth/spreadsheets",
    "https://www.googleapis.com/auth/drive",
]

@st.cache_resource
def conectar_gsheets():
    """Retorna el objeto gspread client autenticado."""
    creds_dict = dict(st.secrets["gcp_service_account"])
    creds = Credentials.from_service_account_info(creds_dict, scopes=SCOPES)
    return gspread.authorize(creds)

@st.cache_resource
def obtener_sheet():
    """Retorna el spreadsheet y crea las hojas necesarias si no existen."""
    gc     = conectar_gsheets()
    sh     = gc.open_by_key(SHEET_ID)
    nombres_existentes = [ws.title for ws in sh.worksheets()]
    for nombre in HOJAS.values():
        if nombre not in nombres_existentes:
            sh.add_worksheet(title=nombre, rows=2, cols=2)
            # Inicializar con valor vacío según tipo
            ws = sh.worksheet(nombre)
            if nombre == "contador":
                ws.update("A1", [["data", json.dumps({"reos": 0, "recibos": 0})]])
            else:
                ws.update("A1", [["data", "[]"]])
    return sh

DEFAULTS = {"reos": {}, "contador": {}, "historico": [], "recibos": []}

def _leer_hoja(nombre):
    """Lee el JSON almacenado en la celda B1 de la hoja indicada."""
    try:
        sh  = obtener_sheet()
        ws  = sh.worksheet(HOJAS[nombre])
        val = ws.acell("B1").value
        if not val or val.strip() in ("", "null"):
            return DEFAULTS[nombre].copy()
        parsed = json.loads(val)
        # Validar tipo esperado
        if nombre in ("reos", "contador") and not isinstance(parsed, dict):
            return DEFAULTS[nombre].copy()
        if nombre in ("historico", "recibos") and not isinstance(parsed, list):
            return DEFAULTS[nombre].copy()
        return parsed
    except Exception as e:
        st.warning(f"No se pudo leer '{nombre}' — usando datos vacíos. ({e})")
        return DEFAULTS[nombre].copy()

def _escribir_hoja(nombre, data):
    """Serializa data como JSON y lo guarda en B1 de la hoja."""
    try:
        sh = obtener_sheet()
        ws = sh.worksheet(HOJAS[nombre])
        ws.update("B1", [[json.dumps(data, ensure_ascii=False, default=str)]])
    except Exception as e:
        st.error(f"Error guardando '{nombre}' en Google Sheets: {e}")

def _save():
    """Guarda todos los datos del session_state en Google Sheets."""
    for key in ("reos", "historico", "contador", "recibos"):
        _escribir_hoja(key, st.session_state[key])

# ═══════════════════════════════════════════════════════
#  SESSION STATE — carga inicial desde Google Sheets
# ═══════════════════════════════════════════════════════
if "datos_cargados" not in st.session_state:
    with st.spinner("Conectando con Google Sheets…"):
        _r = _leer_hoja("reos")
        _h = _leer_hoja("historico")
        _rb = _leer_hoja("recibos")
        _c = _leer_hoja("contador")

        # Garantizar tipos correctos aunque Sheets devuelva algo inesperado
        st.session_state.reos      = _r  if isinstance(_r,  dict) else {}
        st.session_state.historico = _h  if isinstance(_h,  list) else []
        st.session_state.recibos   = _rb if isinstance(_rb, list) else []
        st.session_state.contador  = _c  if isinstance(_c,  dict) else {}

        st.session_state.contador.setdefault("reos", 0)
        st.session_state.contador.setdefault("recibos", 0)
        st.session_state.datos_cargados = True

if "recibo_html" not in st.session_state:
    st.session_state.recibo_html = None
if "recibo_num" not in st.session_state:
    st.session_state.recibo_num = None

# ═══════════════════════════════════════════════════════
#  HELPERS
# ═══════════════════════════════════════════════════════
def hoy():
    return datetime.now().date()

def ahora_str():
    return datetime.now().strftime("%d/%m/%Y %H:%M:%S")

def fmt_fecha(d):
    if not d:
        return "—"
    try:
        return datetime.fromisoformat(str(d)).strftime("%d/%m/%Y")
    except Exception:
        return str(d)

def dias_para_vencer(campo_valor, frecuencia):
    if not campo_valor:
        return None
    try:
        base = datetime.fromisoformat(str(campo_valor)).date()
        return (base + timedelta(days=frecuencia) - hoy()).days
    except Exception:
        return None

def badge(dias):
    if dias is None:        return "⚪ Sin registro"
    if dias < 0:            return f"🔴 Vencido {abs(dias)}d"
    if dias == 0:           return "🟠 Vence HOY"
    if dias <= 2:           return f"🟡 {dias}d"
    return                         f"🟢 {dias}d"

def nuevo_id_reo():
    st.session_state.contador["reos"] += 1
    return f"BB-{st.session_state.contador['reos']:04d}"

def nuevo_num_recibo():
    st.session_state.contador["recibos"] += 1
    return f"REC-{st.session_state.contador['recibos']:05d}"

def comidas_pendientes(reo):
    return [c for c in reo.get("comidas", []) if not c.get("entregada") and not c.get("reembolsada")]

def monto_reembolso(reo):
    return len(comidas_pendientes(reo)) * 2.50

def resumen_comidas(pendientes):
    res = {}
    for c in pendientes:
        res.setdefault(c["fecha"], []).append(c["tiempo"])
    lineas = []
    for f in sorted(res):
        d = datetime.fromisoformat(f).strftime("%d/%m")
        lineas.append(f"{d}: {', '.join(res[f])}")
    return " | ".join(lineas) if lineas else "—"

def buscar(q, reos_dict):
    if not q or not q.strip():
        return list(reos_dict.items())
    q = q.strip().lower()
    return [(rid, r) for rid, r in reos_dict.items()
            if q in r.get("nombre","").lower()
            or q in str(r.get("celda","")).lower()
            or q in rid.lower()]

def reo_template(nombre, celda, razon=""):
    return {
        "nombre": nombre, "celda": celda, "razon": razon,
        "fecha_ingreso": str(hoy()),
        "comidas": [],
        "pagos": [],
        "reembolsos": [],
        "reembolso_pendiente": False,
        "ult_kit_limpieza":    None,
        "ult_kit_ropa":        None,
        "ult_fardo_agua":      None,
        "ult_papel_higienico": None,
        "sapos_historial":     [],
        "extras_historial":    [],
    }

# ═══════════════════════════════════════════════════════
#  GENERADOR DE RECIBO HTML
# ═══════════════════════════════════════════════════════
def generar_recibo_html(rec):
    num        = rec["numero"]
    fecha_hora = rec["fecha_hora"]
    nombre     = rec["reo_nombre"]
    rid        = rec["reo_id"]
    celda      = rec["celda"]
    familiar   = rec.get("familiar") or "—"
    comidas    = rec.get("comidas", [])
    extras     = rec.get("extras", [])
    total      = rec.get("total", 0.0)
    notas      = rec.get("notas", "")

    # filas comidas
    res_c = {}
    for c in comidas:
        res_c.setdefault(c["fecha"], []).append(c["tiempo"])
    filas_c = ""
    sub_c   = 0.0
    for f in sorted(res_c):
        d   = datetime.fromisoformat(f).strftime("%d/%m/%Y")
        ts  = res_c[f]
        amt = len(ts) * 2.50
        sub_c += amt
        filas_c += f"<tr><td>{d}</td><td>{', '.join(ts)}</td><td style='text-align:right'>${amt:.2f}</td></tr>"

    # filas extras
    filas_e = ""
    for ex in extras:
        prox = f"<br><small style='color:#888'>Renovar: {ex['renovacion']}</small>" if ex.get("renovacion") else ""
        filas_e += f"<tr><td>{ex['producto']}{prox}</td><td style='text-align:right'>${ex['precio']:.2f}</td></tr>"

    sec_comidas = f"""
    <h3>Tiempos de comida</h3>
    <table><thead><tr><th>Fecha</th><th>Tiempos</th><th>Subtotal</th></tr></thead>
    <tbody>{filas_c}</tbody></table>
    """ if filas_c else ""

    sec_extras = f"""
    <h3>Productos y extras</h3>
    <table><thead><tr><th>Producto</th><th>Precio</th></tr></thead>
    <tbody>{filas_e}</tbody></table>
    """ if filas_e else ""

    notas_html = f'<p class="notas">📝 {notas}</p>' if notas else ""

    return f"""<!DOCTYPE html>
<html lang="es">
<head>
<meta charset="UTF-8">
<title>Comprobante {num} — Beraca Bistro</title>
<style>
*{{box-sizing:border-box;margin:0;padding:0}}
body{{font-family:Arial,sans-serif;font-size:13px;color:#1a1a1a;
     max-width:640px;margin:30px auto;padding:24px;background:#fff}}
.header{{text-align:center;border-bottom:2px solid #c8a96e;padding-bottom:12px;margin-bottom:16px}}
.header h1{{font-size:20px;color:#7a4f1e;letter-spacing:1px}}
.header .sub{{font-size:11px;color:#999;margin-top:2px}}
.num{{font-size:13px;font-weight:bold;margin-top:6px;color:#444}}
.grid{{display:grid;grid-template-columns:1fr 1fr;gap:6px 20px;margin-bottom:16px}}
.grid .lbl{{font-size:11px;color:#999}}
.grid .val{{font-weight:600}}
h3{{font-size:11px;text-transform:uppercase;letter-spacing:.06em;
    color:#888;border-bottom:1px solid #eee;padding-bottom:4px;margin:14px 0 8px}}
table{{width:100%;border-collapse:collapse;font-size:12px}}
th{{background:#f5ede0;padding:6px 8px;text-align:left;font-size:11px;color:#7a4f1e}}
td{{padding:5px 8px;border-bottom:1px solid #f0ece6}}
.total{{font-weight:bold;font-size:14px;background:#fdf6ee}}
.total td{{padding:8px;border-top:2px solid #c8a96e}}
.firmas{{display:flex;gap:40px;margin-top:32px}}
.firma{{flex:1;text-align:center}}
.firma .linea{{border-top:1px solid #555;padding-top:6px;font-size:11px;color:#555}}
.notas{{background:#fffdf9;border:1px dashed #ddd;padding:8px 12px;
        border-radius:4px;font-size:12px;color:#666;margin-top:10px}}
.pie{{text-align:center;margin-top:24px;font-size:10px;color:#bbb;
      border-top:1px solid #eee;padding-top:10px}}
.btn-print{{display:block;margin:20px auto 0;background:#c8a96e;color:white;
            border:none;padding:10px 32px;border-radius:6px;font-size:14px;cursor:pointer}}
@media print{{.btn-print{{display:none}}}}
</style>
</head>
<body>
<div class="header">
  <h1>🍽️ BERACA BISTRO</h1>
  <div class="sub">Servicio de alimentación y productos básicos</div>
  <div class="num">COMPROBANTE No. {num}</div>
</div>

<div class="grid">
  <div><div class="lbl">Fecha y hora de emisión</div><div class="val">{fecha_hora}</div></div>
  <div><div class="lbl">No. Comprobante</div><div class="val">{num}</div></div>
  <div><div class="lbl">Reo / Beneficiario</div><div class="val">{nombre}</div></div>
  <div><div class="lbl">ID</div><div class="val">{rid}</div></div>
  <div><div class="lbl">Celda</div><div class="val">{celda}</div></div>
  <div><div class="lbl">Familiar / Pagador</div><div class="val">{familiar}</div></div>
</div>

{sec_comidas}
{sec_extras}

<table style="margin-top:10px">
  <tr class="total"><td colspan="2">TOTAL PAGADO</td><td style="text-align:right">${total:.2f}</td></tr>
</table>

{notas_html}

<div class="firmas">
  <div class="firma"><div class="linea">Firma del encargado</div></div>
  <div class="firma"><div class="linea">Familiar / Representante: {familiar}</div></div>
</div>

<div class="pie">Comprobante válido como constancia de pago · Beraca Bistro · Emitido: {fecha_hora}</div>
<button class="btn-print" onclick="window.print()">🖨️ Imprimir / Guardar como PDF</button>
</body>
</html>"""

# ═══════════════════════════════════════════════════════
#  ESTILOS
# ═══════════════════════════════════════════════════════
st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=DM+Serif+Display&family=DM+Sans:wght@400;500;600&display=swap');
html,body,[class*="css"]{font-family:'DM Sans',sans-serif}
h1,h2,h3{font-family:'DM Serif Display',serif}
.card{background:white;border-left:4px solid #c8a96e;border-radius:8px;
      padding:13px 16px;margin-bottom:9px;box-shadow:0 1px 3px rgba(0,0,0,.06)}
.card .nm{font-weight:600;font-size:15px}
.card .dt{font-size:12px;color:#777;margin-top:2px}
.card .rz{font-size:12px;color:#a0522d;font-style:italic;margin-top:3px}
.idbadge{background:#f0e6d3;color:#7a4f1e;border-radius:20px;
          padding:2px 9px;font-size:12px;font-weight:600}
.kpi{background:white;border-radius:12px;padding:15px 18px;
     box-shadow:0 1px 4px rgba(0,0,0,.08);margin-bottom:10px}
.kpi .lb{font-size:11px;color:#888;text-transform:uppercase;letter-spacing:.05em}
.kpi .vl{font-size:26px;font-weight:600;color:#1a1a1a}
.rbox{background:#f0fff4;border-left:4px solid #38a169;border-radius:7px;padding:12px 16px;margin:6px 0}
.alr{border-radius:6px;padding:9px 13px;margin:4px 0}
.alr-r{background:#fff0f0;border-left:4px solid #e53e3e}
.alr-o{background:#fffaf0;border-left:4px solid #dd6b20}
.alr-y{background:#fffff0;border-left:4px solid #d69e2e}
</style>
""", unsafe_allow_html=True)

# ═══════════════════════════════════════════════════════
#  CABECERA
# ═══════════════════════════════════════════════════════
st.markdown("<h1 style='margin-bottom:0'>🍽️ Beraca Bistro</h1>", unsafe_allow_html=True)
st.markdown(f"<p style='color:#888;margin-top:3px'>Sistema de gestión · {hoy().strftime('%d/%m/%Y')}</p>",
            unsafe_allow_html=True)
st.divider()

reos = st.session_state.reos

# ─── KPIs ────────────────────────────────────────────
total_reos  = len(reos)
alertas_n   = sum(
    1 for r in reos.values()
    for prod, freq in FRECUENCIAS.items()
    if (d := dias_para_vencer(r.get(CAMPO_FECHA[prod]), freq)) is not None and d <= 2
)
ingresos_h  = sum(
    p.get("monto", 0) for r in reos.values()
    for p in r.get("pagos", [])
    if str(p.get("fecha",""))[:10] == str(hoy())
)
remb_pend   = sum(1 for r in reos.values() if r.get("reembolso_pendiente"))

k1, k2, k3, k4 = st.columns(4)
for col, lb, vl, clr in [
    (k1, "Reos activos",       total_reos, "#1a1a1a"),
    (k2, "⚠️ Alertas",         alertas_n,  "#e53e3e" if alertas_n else "#48bb78"),
    (k3, "Ingresos hoy",       f"${ingresos_h:.2f}", "#1a1a1a"),
    (k4, "💰 Reembolsos pend.", remb_pend,  "#e53e3e" if remb_pend else "#48bb78"),
]:
    col.markdown(f'<div class="kpi"><div class="lb">{lb}</div>'
                 f'<div class="vl" style="color:{clr}">{vl}</div></div>',
                 unsafe_allow_html=True)
st.divider()

# ─── SIDEBAR búsqueda rápida ─────────────────────────
st.sidebar.markdown("## 🔍 Búsqueda rápida")
q_side = st.sidebar.text_input("Nombre, apellido o celda", key="q_sidebar")
if q_side:
    hits = buscar(q_side, reos)
    st.sidebar.markdown(f"**{len(hits)} resultado(s):**")
    for rid, r in hits:
        pend = len(comidas_pendientes(r))
        st.sidebar.markdown(f"**{r['nombre']}**  \n`{rid}` · Celda {r['celda']} · 🍽️ {pend}")
    if not hits:
        st.sidebar.warning("Sin resultados.")

st.sidebar.divider()
prox_id = f"BB-{st.session_state.contador['reos']+1:04d}"
st.sidebar.info(f"Próximo ID: **{prox_id}**")

# ═══════════════════════════════════════════════════════
#  TABS
# ═══════════════════════════════════════════════════════
(TAB_REOS, TAB_PAGOS, TAB_VENTAS, TAB_ALERTAS,
 TAB_REPORTE, TAB_REMB, TAB_RECIBOS, TAB_HIST) = st.tabs([
    "👥 Reos", "💳 Comidas", "🛒 Extras",
    "🔔 Alertas", "📊 Reporte", "💰 Reembolsos",
    "🧾 Comprobantes", "📁 Histórico"
])

# ══════════════════════════════════════════════════════
#  TAB 1 — REOS
# ══════════════════════════════════════════════════════
with TAB_REOS:
    c_lista, c_form = st.columns([1.3, 1])

    # ── Lista ──
    with c_lista:
        st.subheader("Reos activos")
        q_reos = st.text_input("🔍 Filtrar", key="q_reos_tab", placeholder="Nombre, apellido, celda…")
        hits   = buscar(q_reos, reos)
        if not reos:
            st.info("Sin reos registrados.")
        elif not hits:
            st.warning("Sin resultados.")
        else:
            for rid, r in hits:
                pend  = len(comidas_pendientes(r))
                remb  = ' &nbsp;<b style="color:#e53e3e">· Reembolso pend.</b>' if r.get("reembolso_pendiente") else ""
                razon = f'<div class="rz">📌 {r["razon"]}</div>' if r.get("razon") else ""
                st.markdown(
                    f'<div class="card">'
                    f'<span class="idbadge">{rid}</span>&nbsp;&nbsp;<span class="nm">{r["nombre"]}</span>'
                    f'<div class="dt">Celda <b>{r["celda"]}</b> · 🍽️ {pend} comidas pendientes{remb}</div>'
                    f'{razon}</div>', unsafe_allow_html=True)

    # ── Formulario nuevo reo ──
    with c_form:
        st.subheader("➕ Nuevo reo")
        with st.form("f_nuevo_reo", clear_on_submit=True):
            _nxt = f"BB-{st.session_state.contador['reos']+1:04d}"
            st.info(f"ID a asignar: **{_nxt}**")
            _nom   = st.text_input("Nombre completo *", key="nr_nombre")
            _cel   = st.text_input("Celda *",           key="nr_celda")
            _razon = st.text_input("Razón de captura (opcional)", key="nr_razon",
                                   placeholder="Ej: Robo agravado")
            if st.form_submit_button("✅ Registrar"):
                if _nom.strip() and _cel.strip():
                    nid = nuevo_id_reo()
                    reos[nid] = reo_template(_nom.strip(), _cel.strip(), _razon.strip())
                    _save()
                    st.success(f"✅ {_nom} registrado como **{nid}**.")
                    st.rerun()
                else:
                    st.warning("Nombre y celda son obligatorios.")

        st.divider()
        st.subheader("✏️ Editar reo")
        if reos:
            _opc_edit = {f"{r['nombre']} [{rid}]": rid for rid, r in reos.items()}
            _sel_edit = st.selectbox("Seleccionar reo a editar", list(_opc_edit), key="sel_edit_reo")
            _rid_edit = _opc_edit[_sel_edit]
            _reo_edit = reos[_rid_edit]
            with st.form("f_editar_reo", clear_on_submit=False):
                _e_nom   = st.text_input("Nombre completo", value=_reo_edit["nombre"], key="edit_nombre")
                _e_cel   = st.text_input("Celda",           value=_reo_edit["celda"],  key="edit_celda")
                _e_razon = st.text_input("Razón de captura", value=_reo_edit.get("razon",""), key="edit_razon")
                if st.form_submit_button("💾 Guardar cambios"):
                    if _e_nom.strip() and _e_cel.strip():
                        reos[_rid_edit]["nombre"] = _e_nom.strip()
                        reos[_rid_edit]["celda"]  = _e_cel.strip()
                        reos[_rid_edit]["razon"]  = _e_razon.strip()
                        _save()
                        st.success("✅ Información actualizada.")
                        st.rerun()
                    else:
                        st.warning("Nombre y celda son obligatorios.")

        st.divider()
        st.subheader("🚪 Dar de baja")
        if reos:
            _opc_baja = {f"{r['nombre']} [{rid}]": rid for rid, r in reos.items()}
            _sel_baja = st.selectbox("Reo", list(_opc_baja), key="sel_baja_reo")
            _rid_baja = _opc_baja[_sel_baja]
            _reo_baja = reos[_rid_baja]

            _motivo = st.selectbox("Motivo", ["Liberado", "Traslado", "Otro"], key="sel_motivo_baja")
            _destino = ""
            if _motivo == "Traslado":
                _destino = st.text_input("Centro penal de destino *", key="inp_destino_baja")
            _obs_baja = st.text_input("Observaciones", key="inp_obs_baja")

            _pend_baja  = comidas_pendientes(_reo_baja)
            _monto_baja = monto_reembolso(_reo_baja)
            if _pend_baja:
                st.markdown(
                    f'<div class="rbox">💰 <b>{len(_pend_baja)} comidas sin consumir</b>'
                    f' — Reembolso: <b>${_monto_baja:.2f}</b></div>',
                    unsafe_allow_html=True)
                _marcar_remb = st.checkbox("Marcar reembolso como pendiente", value=True,
                                           key="chk_remb_baja")
            else:
                _marcar_remb = False

            if st.button("🗑️ Archivar y dar de baja", key="btn_dar_baja"):
                if _motivo == "Traslado" and not _destino.strip():
                    st.error("Indica el centro penal de destino.")
                else:
                    st.session_state.historico.append({
                        **_reo_baja,
                        "id": _rid_baja,
                        "motivo_baja":    _motivo,
                        "centro_destino": _destino.strip(),
                        "obs_baja":       _obs_baja.strip(),
                        "fecha_baja":     str(datetime.now()),
                        "comidas_reemb":  len(_pend_baja),
                        "monto_reemb":    _monto_baja,
                        "recibos_emitidos": len([r for r in st.session_state.recibos
                                                 if r.get("reo_id") == _rid_baja]),
                    })
                    del reos[_rid_baja]
                    _save()
                    st.success(f"✅ Archivado."
                               + (f" Traslado a {_destino}." if _destino else "")
                               + (f" Reembolso pendiente: ${_monto_baja:.2f}." if _marcar_remb and _monto_baja else ""))
                    st.rerun()

# ══════════════════════════════════════════════════════
#  TAB 2 — COMIDAS
# ══════════════════════════════════════════════════════
with TAB_PAGOS:
    st.subheader("💳 Registrar pago de comidas")
    if not reos:
        st.info("Sin reos registrados.")
    else:
        q_pag = st.text_input("🔍 Buscar reo", key="q_pagos", placeholder="Nombre, apellido, celda…")
        hits_p = buscar(q_pag, reos)
        opc_p  = {f"{r['nombre']} — Celda {r['celda']} [{rid}]": rid for rid, r in hits_p}

        if not opc_p:
            st.warning("Sin resultados.")
        else:
            sel_p   = st.selectbox("Reo", list(opc_p), key="sel_pago_reo")
            rid_p   = opc_p[sel_p]
            reo_p   = reos[rid_p]

            # comidas pendientes actuales
            pend_p  = comidas_pendientes(reo_p)
            st.write(f"**Comidas pendientes de entrega:** {len(pend_p)}")
            if pend_p:
                res_p = {}
                for c in pend_p:
                    res_p.setdefault(c["fecha"], []).append(c["tiempo"])
                for f in sorted(res_p):
                    d = datetime.fromisoformat(f).strftime("%d/%m/%Y")
                    st.markdown(f"- **{d}**: {', '.join(res_p[f])}")

            st.markdown("---")
            st.write("**Nuevo pago:**")
            ca, cb = st.columns(2)
            with ca:
                fi      = st.date_input("Desde", value=hoy(), min_value=hoy(), key="fi_pago")
                pt      = st.selectbox("Primer tiempo del día inicial",
                                       ["Almuerzo", "Cena", "Desayuno"], key="pt_pago")
            with cb:
                nd      = st.number_input("Días a pagar (máx. 15)", 1, 15, 1, key="nd_pago")
                st.caption("Mínimo: 1 tiempo desde el almuerzo.")

            st.write("**Selecciona tiempos por día:**")
            nuevas   = []
            total_p  = 0.0
            pt_idx   = ORDEN_TIEMPOS.index(pt)

            for i in range(int(nd)):
                dia  = fi + timedelta(days=i)
                cols = st.columns([2, 1, 1, 1])
                cols[0].write(f"📅 {dia.strftime('%a %d/%m')}")
                for j, t in enumerate(ORDEN_TIEMPOS):
                    disabled = (i == 0 and j < pt_idx)
                    chk = cols[j+1].checkbox(t, value=(not disabled),
                                             disabled=disabled,
                                             key=f"chk_c_{rid_p}_{i}_{t}")
                    if chk:
                        nuevas.append({"fecha": str(dia), "tiempo": t,
                                       "entregada": False, "reembolsada": False})
                        total_p += 2.50

            st.markdown(f"### 💰 Total: **${total_p:.2f}** ({len(nuevas)} tiempos)")

            if st.button("✅ Confirmar pago de comidas", key="btn_confirmar_comidas"):
                if nuevas:
                    reo_p["comidas"].extend(nuevas)
                    reo_p["pagos"].append({
                        "fecha":   str(datetime.now()),
                        "monto":   total_p,
                        "detalle": f"{len(nuevas)} comidas desde {fi}",
                    })
                    _save()
                    st.success(f"✅ {len(nuevas)} comidas registradas — ${total_p:.2f}")
                    st.rerun()
                else:
                    st.warning("Selecciona al menos un tiempo.")

            st.divider()
            st.subheader("✔️ Marcar comidas como entregadas")
            pend_e = comidas_pendientes(reo_p)
            if pend_e:
                for idx, c in enumerate(reo_p["comidas"]):
                    if not c.get("entregada") and not c.get("reembolsada"):
                        d = datetime.fromisoformat(c["fecha"]).strftime("%d/%m")
                        if st.button(f"Entregar — {d} {c['tiempo']}",
                                     key=f"btn_ent_{rid_p}_{idx}"):
                            reos[rid_p]["comidas"][idx]["entregada"] = True
                            _save()
                            st.rerun()
            else:
                st.info("Sin comidas pendientes de entrega.")

# ══════════════════════════════════════════════════════
#  TAB 3 — EXTRAS / VENTAS
# ══════════════════════════════════════════════════════
with TAB_VENTAS:
    st.subheader("🛒 Registrar venta de productos")
    if not reos:
        st.info("Sin reos registrados.")
    else:
        q_v   = st.text_input("🔍 Buscar reo", key="q_ventas", placeholder="Nombre, apellido, celda…")
        hits_v = buscar(q_v, reos)
        opc_v  = {f"{r['nombre']} — Celda {r['celda']} [{rid}]": rid for rid, r in hits_v}

        if not opc_v:
            st.warning("Sin resultados.")
        else:
            sel_v   = st.selectbox("Reo", list(opc_v), key="sel_venta_reo")
            rid_v   = opc_v[sel_v]
            reo_v   = reos[rid_v]

            # Solo productos (sin comidas)
            productos_venta = [p for p in PRECIOS if p not in ("Almuerzo","Cena","Desayuno")]
            prod_v   = st.selectbox("Producto", productos_venta, key="sel_prod_venta")
            precio_v = PRECIOS[prod_v]

            # Selector de talla si aplica
            talla_v = None
            talla_sapos_v = None
            if prod_v in TALLA_ROPA:
                talla_v = st.selectbox("Talla", ["S", "M", "L", "XL"], key="sel_talla_ropa")
            elif prod_v == "Sapos":
                talla_sapos_v = st.selectbox("Talla (número)", list(range(38, 44)), key="sel_talla_sapos")

            # Precio editable para Sapos
            if prod_v == "Sapos":
                st.markdown("**Precio:**")
                sapos_en_kit = st.checkbox(
                    "Incluidos en Kit Ropa / Kit Completo (sin cobro adicional)",
                    key="chk_sapos_en_kit"
                )
                if sapos_en_kit:
                    precio_v = 0.0
                    st.success("✅ Sapos incluidos en kit — precio: **$0.00**")
                else:
                    precio_v = st.number_input(
                        "Precio de Sapos ($)", min_value=0.0, value=4.0,
                        step=0.50, format="%.2f", key="num_precio_sapos"
                    )
                    st.info(f"Precio a cobrar: **${precio_v:.2f}**")
            else:
                st.info(f"Precio: **${precio_v:.2f}**")

            # Estado / historial actual
            if prod_v in CAMPO_FECHA:
                campo  = CAMPO_FECHA[prod_v]
                freq   = FRECUENCIAS[prod_v]
                ult    = reo_v.get(campo)
                dias_v = dias_para_vencer(ult, freq)
                if ult:
                    st.markdown(f"Última entrega: **{fmt_fecha(ult)}** — {badge(dias_v)}")
                else:
                    st.caption("Sin registro previo.")
            elif prod_v in SIN_EXPIRACION:
                hist_e = [e for e in reo_v.get("extras_historial", []) if e.get("producto") == prod_v]
                if hist_e:
                    ult_e = hist_e[-1]
                    talla_ult = f" — Talla {ult_e['talla']}" if ult_e.get("talla") else ""
                    st.caption(f"Última entrega: {fmt_fecha(ult_e.get('fecha'))}{talla_ult} ({len(hist_e)} vez/veces en total)")

            # Botón registrar
            label_btn = f"🛒 Registrar {prod_v}"
            if talla_v:
                label_btn += f" — Talla {talla_v}"
            if talla_sapos_v:
                label_btn += f" — Talla {talla_sapos_v}"

            if st.button(label_btn, key="btn_reg_venta"):
                detalle_venta = prod_v
                if talla_v:
                    detalle_venta += f" (Talla {talla_v})"
                if talla_sapos_v:
                    detalle_venta += f" (Talla {talla_sapos_v})"

                # Actualizar fecha de vencimiento si aplica
                if prod_v in CAMPO_FECHA:
                    reos[rid_v][CAMPO_FECHA[prod_v]] = str(datetime.now())

                # Guardar en extras_historial para trazabilidad
                reos[rid_v].setdefault("extras_historial", []).append({
                    "fecha":    str(datetime.now()),
                    "producto": prod_v,
                    "talla":    talla_v or (str(talla_sapos_v) if talla_sapos_v else None),
                    "precio":   precio_v,
                })

                reos[rid_v]["pagos"].append({
                    "fecha":   str(datetime.now()),
                    "monto":   precio_v,
                    "detalle": detalle_venta,
                })
                _save()
                st.success(f"✅ {detalle_venta} registrado para {reo_v['nombre']}.")
                st.rerun()

            # Historial de extras del reo seleccionado
            hist_extras = reo_v.get("extras_historial", [])
            if hist_extras:
                st.divider()
                st.write("**Historial de productos de este reo:**")
                filas_ext = []
                for e in reversed(hist_extras[-10:]):
                    filas_ext.append({
                        "Fecha":    fmt_fecha(e.get("fecha")),
                        "Producto": e.get("producto"),
                        "Talla":    e.get("talla") or "—",
                        "Precio":   f"${e.get('precio',0):.2f}",
                    })
                st.dataframe(pd.DataFrame(filas_ext), use_container_width=True, hide_index=True)

# ══════════════════════════════════════════════════════
#  TAB 4 — ALERTAS
# ══════════════════════════════════════════════════════
with TAB_ALERTAS:
    st.subheader("🔔 Alertas y vencimientos")
    hay = False
    for rid, r in reos.items():
        alertas_r = []
        for prod, freq in FRECUENCIAS.items():
            d = dias_para_vencer(r.get(CAMPO_FECHA[prod]), freq)
            if d is not None and d <= 3:
                alertas_r.append((prod, d))
        sc = len(comidas_pendientes(r)) == 0

        if alertas_r or sc:
            hay = True
            with st.expander(f"⚠️ {r['nombre']} — Celda {r['celda']} [{rid}]"):
                if sc:
                    st.markdown('<div class="alr alr-r">🍽️ <b>Sin comidas pagadas</b> — necesita recarga.</div>',
                                unsafe_allow_html=True)
                for prod, d in alertas_r:
                    if d < 0:
                        cls, msg = "alr-r", f"🔴 <b>{prod}</b> — Vencido hace {abs(d)} días"
                    elif d == 0:
                        cls, msg = "alr-o", f"🟠 <b>{prod}</b> — Vence HOY"
                    else:
                        cls, msg = "alr-y", f"🟡 <b>{prod}</b> — Vence en {d} días"
                    st.markdown(f'<div class="alr {cls}">{msg}</div>', unsafe_allow_html=True)
    if not hay:
        st.success("✅ Todo al día — sin alertas.")

# ══════════════════════════════════════════════════════
#  TAB 5 — REPORTE
# ══════════════════════════════════════════════════════
with TAB_REPORTE:
    st.subheader("📊 Reporte general")
    if not reos:
        st.info("Sin datos.")
    else:
        q_rep = st.text_input("🔍 Filtrar", key="q_reporte", placeholder="Nombre, celda…")
        hits_r = buscar(q_rep, reos)
        filas  = []
        for rid, r in hits_r:
            pend = comidas_pendientes(r)
            prox = {}
            campos_vistos = set()
            for prod, campo in CAMPO_FECHA.items():
                if campo not in campos_vistos:
                    campos_vistos.add(campo)
                    if r.get(campo):
                        d = datetime.fromisoformat(str(r[campo])).date() + timedelta(days=FRECUENCIAS.get(prod,7))
                        prox[campo] = d.strftime("%d/%m/%Y")
                    else:
                        prox[campo] = "—"
            recibos_r = len([rc for rc in st.session_state.recibos if rc.get("reo_id") == rid])
            sapos_r   = [(e.get("talla","—"), fmt_fecha(e.get("fecha")))
                         for e in r.get("extras_historial",[]) if e.get("producto") == "Sapos"]
            filas.append({
                "ID": rid, "Nombre": r["nombre"], "Celda": r["celda"],
                "Razón": r.get("razon","—") or "—",
                "Comidas pend.": len(pend),
                "Tiempos": resumen_comidas(pend),
                "Prox. Kit Limp.": prox.get("ult_kit_limpieza","—"),
                "Prox. Kit Ropa":  prox.get("ult_kit_ropa","—"),
                "Ult. Agua":  fmt_fecha(r.get("ult_fardo_agua")),
                "Ult. Papel": fmt_fecha(r.get("ult_papel_higienico")),
                "Sapos entregados": len(sapos_r),
                "Reembolso pend.": "Sí" if r.get("reembolso_pendiente") else "No",
                "Comprobantes":   recibos_r,
            })
        df = pd.DataFrame(filas)
        st.dataframe(df, use_container_width=True)
        st.download_button("⬇️ Descargar CSV", df.to_csv(index=False).encode(),
                           f"reporte_beraca_{hoy()}.csv", "text/csv",
                           key="dl_reporte_csv")

# ══════════════════════════════════════════════════════
#  TAB 6 — REEMBOLSOS
# ══════════════════════════════════════════════════════
with TAB_REMB:
    st.subheader("💰 Gestión de Reembolsos")
    st.caption("Para reos que pagaron más comidas de las que consumieron antes de salir.")
    if not reos:
        st.info("Sin reos registrados.")
    else:
        q_rem  = st.text_input("🔍 Buscar reo", key="q_remb", placeholder="Nombre, celda…")
        hits_m = buscar(q_rem, reos)
        opc_m  = {f"{r['nombre']} — Celda {r['celda']} [{rid}]": rid for rid, r in hits_m}

        if not opc_m:
            st.warning("Sin resultados.")
        else:
            sel_m   = st.selectbox("Reo", list(opc_m), key="sel_remb_reo")
            rid_m   = opc_m[sel_m]
            reo_m   = reos[rid_m]

            pend_m  = comidas_pendientes(reo_m)
            monto_m = len(pend_m) * 2.50

            mc1, mc2 = st.columns(2)
            mc1.metric("Comidas no consumidas", len(pend_m))
            mc2.metric("Monto a reembolsar", f"${monto_m:.2f}")

            if pend_m:
                st.write("**Detalle:**")
                res_m = {}
                for c in pend_m:
                    res_m.setdefault(c["fecha"], []).append(c["tiempo"])
                for f in sorted(res_m):
                    d = datetime.fromisoformat(f).strftime("%d/%m/%Y")
                    st.markdown(f"- **{d}**: {', '.join(res_m[f])}")

                st.markdown("---")
                mot_m = st.selectbox("Motivo del reembolso",
                                     ["Reo liberado antes de lo esperado",
                                      "Reo trasladado", "Error en el pago", "Otro"],
                                     key="sel_mot_remb")
                obs_m = st.text_input("Observaciones", key="inp_obs_remb")

                b1, b2 = st.columns(2)
                with b1:
                    if st.button("✅ Reembolso pagado al familiar", key="btn_remb_total"):
                        for idx, c in enumerate(reos[rid_m]["comidas"]):
                            if not c.get("entregada") and not c.get("reembolsada"):
                                reos[rid_m]["comidas"][idx]["reembolsada"] = True
                        reos[rid_m]["reembolsos"].append({
                            "fecha": str(datetime.now()), "monto": monto_m,
                            "comidas": len(pend_m), "motivo": mot_m, "obs": obs_m,
                            "estado": "pagado",
                        })
                        reos[rid_m]["reembolso_pendiente"] = False
                        _save()
                        st.success(f"✅ Reembolso de ${monto_m:.2f} registrado.")
                        st.rerun()
                with b2:
                    if st.button("🕐 Marcar pendiente de entrega", key="btn_remb_pend"):
                        reos[rid_m]["reembolso_pendiente"] = True
                        reos[rid_m]["reembolsos"].append({
                            "fecha": str(datetime.now()), "monto": monto_m,
                            "comidas": len(pend_m), "motivo": mot_m, "obs": obs_m,
                            "estado": "pendiente",
                        })
                        _save()
                        st.warning(f"💰 ${monto_m:.2f} marcado como pendiente.")
                        st.rerun()
            else:
                st.info("Sin comidas pendientes — no aplica reembolso.")

            # historial reembolsos del reo
            hist_rm = reo_m.get("reembolsos", [])
            if hist_rm:
                st.divider()
                st.write("**Historial de reembolsos:**")
                for rm in reversed(hist_rm):
                    clr = "#e53e3e" if rm.get("estado") == "pendiente" else "#38a169"
                    st.markdown(
                        f"- {rm['fecha'][:10]} — **${rm['monto']:.2f}** ({rm['comidas']} comidas) — "
                        f"<span style='color:{clr};font-weight:600'>{rm.get('estado','pagado').upper()}</span>"
                        f" — {rm['motivo']}",
                        unsafe_allow_html=True)

    st.divider()
    st.subheader("📋 Todos los reembolsos pendientes")
    glob_pend = [(rid, r) for rid, r in reos.items() if r.get("reembolso_pendiente")]
    if not glob_pend:
        st.success("✅ Sin reembolsos pendientes.")
    else:
        for rid, r in glob_pend:
            pg = comidas_pendientes(r)
            mg = len(pg) * 2.50
            st.markdown(
                f'<div class="rbox">💰 <b>{r["nombre"]}</b> <code>{rid}</code> — Celda {r["celda"]}<br>'
                f'Comidas sin consumir: <b>{len(pg)}</b> · Monto: <b>${mg:.2f}</b></div>',
                unsafe_allow_html=True)

# ══════════════════════════════════════════════════════
#  TAB 7 — COMPROBANTES
# ══════════════════════════════════════════════════════
with TAB_RECIBOS:
    st.subheader("🧾 Generar Comprobante de Pago")
    st.caption("Recibo imprimible para el familiar que realizó el pago.")

    if not reos:
        st.info("Sin reos registrados.")
    else:
        col_cfg, col_prev = st.columns([1, 1.2])

        with col_cfg:
            q_rec   = st.text_input("🔍 Buscar reo", key="q_recibo", placeholder="Nombre, celda…")
            hits_rc = buscar(q_rec, reos)
            opc_rc  = {f"{r['nombre']} — Celda {r['celda']} [{rid}]": rid for rid, r in hits_rc}

            if not opc_rc:
                st.warning("Sin resultados.")
            else:
                sel_rc  = st.selectbox("Reo", list(opc_rc), key="sel_recibo_reo")
                rid_rc  = opc_rc[sel_rc]
                reo_rc  = reos[rid_rc]

                familiar_rc = st.text_input("Nombre del familiar / pagador",
                                            key="inp_familiar_rc",
                                            placeholder="Ej: María López")
                notas_rc    = st.text_input("Notas adicionales",
                                            key="inp_notas_rc",
                                            placeholder="Ej: Pago semana del 5 al 12")

                st.markdown("**¿Qué incluir?**")
                inc_com = st.checkbox("Comidas pagadas pendientes", value=True, key="chk_rc_com")
                inc_ext = st.checkbox("Productos / extras recientes", value=True, key="chk_rc_ext")

                # construir contenido
                comidas_rc = comidas_pendientes(reo_rc) if inc_com else []
                extras_rc  = []
                total_rc   = len(comidas_rc) * 2.50

                if inc_ext:
                    # Usar extras_historial que tiene los datos limpios con talla incluida
                    for ex in reo_rc.get("extras_historial", []):
                        prod_ex = ex.get("producto", "")
                        talla_ex = ex.get("talla")
                        nombre_ex = prod_ex + (f" (Talla {talla_ex})" if talla_ex else "")
                        renovacion = ""
                        if prod_ex in CAMPO_FECHA and reo_rc.get(CAMPO_FECHA[prod_ex]):
                            prox_d = (datetime.fromisoformat(str(reo_rc[CAMPO_FECHA[prod_ex]])).date()
                                      + timedelta(days=FRECUENCIAS[prod_ex]))
                            renovacion = prox_d.strftime("%d/%m/%Y")
                        extras_rc.append({
                            "producto":   nombre_ex,
                            "precio":     ex.get("precio", PRECIOS.get(prod_ex, 0)),
                            "renovacion": renovacion,
                            "fecha_pago": str(ex.get("fecha",""))[:10],
                        })
                        total_rc += ex.get("precio", 0)
                    extras_rc = extras_rc[-6:]  # últimos 6

                st.markdown(f"**Comidas:** {len(comidas_rc)} · **Extras:** {len(extras_rc)}")
                st.markdown(f"### 💰 Total: **${total_rc:.2f}**")

                if st.button("🧾 Generar comprobante", key="btn_gen_recibo"):
                    num_rc    = nuevo_num_recibo()
                    fh        = ahora_str()
                    rec_data  = {
                        "numero":     num_rc,
                        "fecha_hora": fh,
                        "reo_nombre": reo_rc["nombre"],
                        "reo_id":     rid_rc,
                        "celda":      reo_rc["celda"],
                        "familiar":   familiar_rc,
                        "notas":      notas_rc,
                        "comidas":    comidas_rc,
                        "extras":     extras_rc,
                        "total":      total_rc,
                        "n_comidas":  len(comidas_rc),
                        "n_extras":   len(extras_rc),
                    }
                    st.session_state.recibos.append(rec_data)
                    st.session_state.recibo_html = generar_recibo_html(rec_data)
                    st.session_state.recibo_num  = num_rc
                    _save()
                    st.success(f"✅ Comprobante **{num_rc}** generado.")
                    st.rerun()

        with col_prev:
            st.markdown("**Vista previa:**")
            if st.session_state.recibo_html:
                num_dl = st.session_state.recibo_num or "recibo"
                st.download_button(
                    "⬇️ Descargar HTML para imprimir",
                    data=st.session_state.recibo_html.encode("utf-8"),
                    file_name=f"comprobante_{num_dl}.html",
                    mime="text/html",
                    key="dl_recibo_html"
                )
                st.caption("Abre el archivo en tu navegador → Ctrl+P / Cmd+P para imprimir o guardar PDF.")
                st.components.v1.html(st.session_state.recibo_html, height=580, scrolling=True)
            else:
                st.info("Aquí aparecerá la vista previa una vez generado el comprobante.")

        st.divider()
        st.subheader("📋 Historial de comprobantes")
        rec_todos = st.session_state.recibos
        if not rec_todos:
            st.info("Aún no se han emitido comprobantes.")
        else:
            q_rh = st.text_input("🔍 Filtrar", key="q_rec_hist",
                                 placeholder="Nombre, ID, REC-…")
            filas_rc = []
            for rc in reversed(rec_todos):
                if q_rh:
                    q_ = q_rh.lower()
                    if not any(q_ in str(v).lower() for v in
                               [rc.get("reo_nombre",""), rc.get("reo_id",""),
                                rc.get("numero",""), rc.get("familiar","")]):
                        continue
                filas_rc.append({
                    "No.":      rc.get("numero"),
                    "Fecha":    rc.get("fecha_hora"),
                    "Reo":      rc.get("reo_nombre"),
                    "ID":       rc.get("reo_id"),
                    "Celda":    rc.get("celda"),
                    "Familiar": rc.get("familiar") or "—",
                    "Comidas":  rc.get("n_comidas", 0),
                    "Extras":   rc.get("n_extras", 0),
                    "Total":    f"${rc.get('total',0):.2f}",
                })
            if filas_rc:
                df_rc = pd.DataFrame(filas_rc)
                st.dataframe(df_rc, use_container_width=True)
                st.download_button("⬇️ Descargar CSV comprobantes",
                                   df_rc.to_csv(index=False).encode(),
                                   "comprobantes_beraca.csv", "text/csv",
                                   key="dl_rc_csv")
            else:
                st.warning("Sin resultados.")

# ══════════════════════════════════════════════════════
#  TAB 8 — HISTÓRICO
# ══════════════════════════════════════════════════════
with TAB_HIST:
    st.subheader("📁 Registro histórico de bajas")
    hist = st.session_state.historico
    if not hist:
        st.info("Sin registros históricos.")
    else:
        q_h   = st.text_input("🔍 Filtrar", key="q_hist",
                               placeholder="Nombre, ID, centro penal…")
        filas_h = []
        for h in reversed(hist):
            if q_h:
                q_ = q_h.lower()
                if not any(q_ in str(v).lower() for v in
                           [h.get("nombre",""), h.get("id",""),
                            h.get("centro_destino",""), h.get("celda","")]):
                    continue
            recibos_h = h.get("recibos_emitidos", 0)
            filas_h.append({
                "ID":              h.get("id"),
                "Nombre":          h.get("nombre"),
                "Celda":           h.get("celda"),
                "Razón":           h.get("razon","—") or "—",
                "Motivo baja":     h.get("motivo_baja"),
                "Centro destino":  h.get("centro_destino","—") or "—",
                "Obs.":            h.get("obs_baja","—") or "—",
                "Fecha ingreso":   h.get("fecha_ingreso","—"),
                "Fecha baja":      str(h.get("fecha_baja",""))[:10],
                "Comidas reimb.":  h.get("comidas_reemb", 0),
                "Monto reimb.":    f"${h.get('monto_reemb', 0):.2f}",
                "Comprobantes":    recibos_h,
            })
        if not filas_h:
            st.warning("Sin resultados.")
        else:
            df_h = pd.DataFrame(filas_h)
            st.dataframe(df_h, use_container_width=True)
            st.download_button("⬇️ Descargar histórico CSV",
                               df_h.to_csv(index=False).encode(),
                               "historico_beraca.csv", "text/csv",
                               key="dl_hist_csv")
