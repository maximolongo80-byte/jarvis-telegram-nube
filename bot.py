import os
import re
import time
import threading
import urllib.parse
from datetime import datetime, timedelta, timezone
import schedule
import telebot
from flask import Flask
from google import genai
from gtts import gTTS

# ==========================================
# 1. CONFIGURACIÓN Y VARIABLES DE ENTORNO
# ==========================================
TELEGRAM_TOKEN = os.environ.get("TELEGRAM_TOKEN")
CLAVE_API = os.environ.get("CLAVE_API")
TELEGRAM_CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID")

if not TELEGRAM_TOKEN or not CLAVE_API:
    raise ValueError("Faltan TELEGRAM_TOKEN o CLAVE_API en las variables de entorno.")

# Zona horaria de Argentina (UTC-3)
ZONA_ARG = timezone(timedelta(hours=-3))

bot = telebot.TeleBot(TELEGRAM_TOKEN)
client = genai.Client(api_key=CLAVE_API)

# Lista de alarmas activas en memoria
# Cada alarma es un dict: {"id": int, "chat_id": int, "hora": "HH:MM", "motivo": str, "fecha_objetivo": datetime}
alarmas_activas = []
contador_alarmas = 1
lock_alarmas = threading.Lock()

def enviar_voz(chat_id, texto):
    if not texto or not texto.strip():
        return
    archivo = f"jarvis_voz_{int(time.time() * 1000)}.mp3"
    tts = gTTS(text=texto[:800], lang="es")
    tts.save(archivo)
    try:
        with open(archivo, "rb") as audio:
            bot.send_audio(chat_id, audio, title="J.A.R.V.I.S. Alarma")
    finally:
        if os.path.exists(archivo):
            os.remove(archivo)

# Personalidad de J.A.R.V.I.S. (con un toque del estilo del video)
INSTRUCCIONES_JARVIS = (
    "Sos J.A.R.V.I.S., un asistente virtual inteligente, leal, claro y con un toque "
    "de humor seco y elegante estilo Tony Stark. Hablás en español argentino de forma natural, "
    "directa y útil. Tus respuestas en Telegram deben ser concisas, bien ordenadas y "
    "fáciles de leer en el celular."
)

# Memoria corta por chat
historial_chats = {}
MAX_MENSAJES_HISTORIAL = 10

def guardar_en_historial(chat_id, rol, texto):
    if chat_id not in historial_chats:
        historial_chats[chat_id] = []
    historial_chats[chat_id].append(f"{rol}: {texto}")
    if len(historial_chats[chat_id]) > MAX_MENSAJES_HISTORIAL:
        historial_chats[chat_id] = historial_chats[chat_id][-MAX_MENSAJES_HISTORIAL:]

def construir_prompt_con_historial(chat_id, mensaje_actual):
    mensajes_previos = historial_chats.get(chat_id, [])
    contexto = "\n".join(mensajes_previos) if mensajes_previos else "Sin mensajes previos."
    return (
        f"{INSTRUCCIONES_JARVIS}\n\n"
        f"Historial reciente de la conversación:\n{contexto}\n\n"
        f"Mensaje actual del usuario: {mensaje_actual}"
    )

# ==========================================
# 2. SISTEMA DE ALARMAS (HORA ARGENTINA)
# ==========================================
def programar_alarma(chat_id, hora_str, motivo):
    global contador_alarmas
    ahora = datetime.now(ZONA_ARG)
    partes = hora_str.split(":")
    h = int(partes[0])
    m = int(partes[1])

    objetivo = ahora.replace(hour=h, minute=m, second=0, microsecond=0)
    if objetivo <= ahora:
        objetivo += timedelta(days=1)

    with lock_alarmas:
        alarma_id = contador_alarmas
        contador_alarmas += 1
        alarmas_activas.append({
            "id": alarma_id,
            "chat_id": chat_id,
            "hora": f"{h:02d}:{m:02d}",
            "motivo": motivo,
            "fecha_objetivo": objetivo
        })
    return alarma_id, objetivo

def disparar_alarma(alarma):
    chat_id = alarma["chat_id"]
    motivo = alarma["motivo"]
    hora = alarma["hora"]

    # Ráfaga de 3 avisos para que suene y vibre varias veces el celular
    try:
        bot.send_message(chat_id, f"🚨⏰ *¡ALARMA DE J.A.R.V.I.S. ({hora})!*\n📌 *{motivo}*", parse_mode="Markdown")
        time.sleep(1.5)
        bot.send_message(chat_id, f"🔔 Señor, es hora de: *{motivo}*", parse_mode="Markdown")
        time.sleep(1.5)
        bot.send_message(chat_id, f"⏰ ¡Arriba! Alarma activa: *{motivo}*", parse_mode="Markdown")
    except Exception as e:
        print(f"Error enviando mensajes de alarma: {e}")

    # Audio con voz de J.A.R.V.I.S.
    try:
        texto_voz = f"Atención señor. Son las {hora}. Es hora de {motivo}. Repito, es hora de {motivo}."
        enviar_voz(chat_id, texto_voz)
    except Exception as e:
        print(f"Error enviando audio de alarma: {e}")

def revisar_alarmas():
    ahora = datetime.now(ZONA_ARG)
    a_disparar = []
    with lock_alarmas:
        pendientes = []
        for al in alarmas_activas:
            if ahora >= al["fecha_objetivo"]:
                a_disparar.append(al)
            else:
                pendientes.append(al)
        alarmas_activas[:] = pendientes

    for al in a_disparar:
        threading.Thread(target=disparar_alarma, args=(al,), daemon=True).start()

def detectar_alarma_natural(texto):
    # Busca patrones como "alarma a las 18:30 para estudiar" o "alarma 7:15 despertar"
    patron = re.search(
        r"(?:alarma|despertame|avisame|recordame).*?(\b(?:[01]?\d|2[0-3]):[0-5]\d\b)(?:\s*(?:para|de|por|que)?\s*(.*))?$",
        texto,
        re.IGNORECASE
    )
    if patron:
        hora = patron.group(1)
        motivo = (patron.group(2) or "").strip()
        if not motivo:
            motivo = "Aviso programado"
        return hora, motivo
    return None, None

# ==========================================
# 3. MINI SERVIDOR WEB (RENDER + UPTIMEROBOT)
# ==========================================
app = Flask(__name__)

@app.route("/")
def inicio():
    return "J.A.R.V.I.S. esta en linea y operativo al 100%.", 200

@app.route("/estado")
def estado():
    return {
        "estado": "activo",
        "asistente": "J.A.R.V.I.S.",
        "modelo_ia": "gemini-3.5-flash-lite",
        "alarmas_pendientes": len(alarmas_activas)
    }, 200

def correr_servidor_web():
    port = int(os.environ.get("PORT", 10000))
    app.run(host="0.0.0.0", port=port, debug=False, use_reloader=False)

# ==========================================
# 4. MENSAJES AUTOMÁTICOS Y RELOJ
# ==========================================
def reporte_automatico():
    if not TELEGRAM_CHAT_ID:
        return
    try:
        prompt = (
            "Genera un saludo breve, motivador y con estilo J.A.R.V.I.S. para avisar "
            "que todos los sistemas en la nube siguen activos, estables y listos para ayudar."
        )
        respuesta = client.models.generate_content(
            model="gemini-3.5-flash-lite",
            contents=f"{INSTRUCCIONES_JARVIS}\n\nTarea: {prompt}"
        )
        texto_reporte = (respuesta.text or "Sistemas operativos en la nube.").strip()
        bot.send_message(
            TELEGRAM_CHAT_ID,
            f"🤖 *Reporte automático de J.A.R.V.I.S.:*\n{texto_reporte}",
            parse_mode="Markdown"
        )
        enviar_voz(TELEGRAM_CHAT_ID, texto_reporte)
    except Exception as e:
        print(f"Error enviando reporte automatico: {e}")

def correr_reloj():
    # 13:00 UTC equivale a las 10:00 AM de Argentina
    schedule.every().day.at("13:00").do(reporte_automatico)
    while True:
        schedule.run_pending()
        revisar_alarmas()
        time.sleep(5)

# ==========================================
# 5. FUNCIONES AUXILIARES DE YOUTUBE Y GEMINI
# ==========================================
def es_pedido_youtube(texto_minuscula):
    gatillos = [
        "youtube", "abrime youtube", "abre youtube",
        "poneme en youtube", "pone en youtube",
        "poneme un video", "pone un video",
        "buscame en youtube", "busca en youtube"
    ]
    return any(texto_minuscula.startswith(g) or f" {g}" in texto_minuscula for g in gatillos)

def extraer_busqueda_youtube(texto_minuscula):
    limpiar = [
        "buscame en youtube", "busca en youtube",
        "poneme en youtube", "pone en youtube",
        "poneme un video de", "pone un video de",
        "poneme un video", "pone un video",
        "abrime youtube", "abre youtube", "youtube"
    ]
    resultado = texto_minuscula
    for frase in limpiar:
        resultado = resultado.replace(frase, " ")
    return " ".join(resultado.split()).strip()

def enviar_respuesta_larga(chat_id, texto, reply_to_id=None):
    limite = 3800
    partes = [texto[i:i + limite] for i in range(0, len(texto), limite)] or ["Listo."]
    for idx, parte in enumerate(partes):
        if idx == 0 and reply_to_id:
            bot.send_message(chat_id, parte, reply_to_message_id=reply_to_id)
        else:
            bot.send_message(chat_id, parte)

def consultar_gemini_y_responder(mensaje, texto_consulta, forzar_audio=False):
    chat_id = mensaje.chat.id
    texto_minuscula = texto_consulta.lower()

    pide_audio = forzar_audio or any(
        frase in texto_minuscula
        for frase in ["mandame un audio", "manda un audio", "en audio", "por audio", "nota de voz"]
    )

    try:
        bot.send_chat_action(chat_id, "typing")
        prompt_completo = construir_prompt_con_historial(chat_id, texto_consulta)
        respuesta = client.models.generate_content(
            model="gemini-3.5-flash-lite",
            contents=prompt_completo
        )
        texto_respuesta = (respuesta.text or "No pude generar una respuesta en este momento.").strip()

        guardar_en_historial(chat_id, "Usuario", texto_consulta)
        guardar_en_historial(chat_id, "J.A.R.V.I.S.", texto_respuesta)

        enviar_respuesta_larga(chat_id, texto_respuesta, reply_to_id=mensaje.message_id)

        if pide_audio:
            try:
                bot.send_chat_action(chat_id, "upload_audio")
                enviar_voz(chat_id, texto_respuesta)
            except Exception as e:
                bot.send_message(chat_id, f"⚠️ No pude generar el audio: {e}")
    except Exception as e:
        bot.reply_to(mensaje, f"⚠️ Tuve un fallo procesando la solicitud: {e}")

# ==========================================
# 6. COMANDOS Y RESPUESTAS DE TELEGRAM
# ==========================================
@bot.message_handler(commands=["start", "ayuda"])
def bienvenida(mensaje):
    texto = (
        "⚡ *Sistemas J.A.R.V.I.S. en línea y actualizados.*\n\n"
        "Comandos disponibles:\n"
        "• `/alarma HH:MM motivo` — Programa una alarma con ráfaga y voz.\n"
        "• `/alarmas` — Muestra tus alarmas pendientes.\n"
        "• `/cancelar_alarma ID` — Borra una alarma por su número.\n"
        "• `/audio [mensaje]` — Responde con texto y nota de voz.\n"
        "• `/estado` — Verifica el estado del servidor.\n"
        "• `/limpiar` — Borra la memoria reciente del chat."
    )
    bot.reply_to(mensaje, texto, parse_mode="Markdown")

@bot.message_handler(commands=["estado"])
def comando_estado(mensaje):
    ahora_arg = datetime.now(ZONA_ARG).strftime("%H:%M")
    texto = (
        f"🟢 *Estado del sistema:* Operativo\n"
        f"🕒 *Hora Argentina:* `{ahora_arg}`\n"
        f"⏰ *Alarmas activas:* `{len(alarmas_activas)}`\n"
        f"🧠 *Modelo IA:* `gemini-3.5-flash-lite`"
    )
    bot.reply_to(mensaje, texto, parse_mode="Markdown")

@bot.message_handler(commands=["alarma"])
def comando_alarma(mensaje):
    partes = (mensaje.text or "").split(maxsplit=2)
    if len(partes) < 2 or not re.match(r"^(?:[01]?\d|2[0-3]):[0-5]\d$", partes[1]):
        bot.reply_to(
            mensaje,
            "⏰ Usalo así: `/alarma 18:30 estudiar historia`\n(Formato 24 horas, hora de Argentina).",
            parse_mode="Markdown"
        )
        return
    hora = partes[1]
    motivo = partes[2].strip() if len(partes) > 2 else "Aviso programado"
    alarma_id, objetivo = programar_alarma(mensaje.chat.id, hora, motivo)
    dia_txt = "hoy" if objetivo.date() == datetime.now(ZONA_ARG).date() else "mañana"
    bot.reply_to(
        mensaje,
        f"✅ *Alarma #{alarma_id} programada*\n🕒 Hora: *{objetivo.strftime('%H:%M')}* ({dia_txt})\n📌 Motivo: *{motivo}*",
        parse_mode="Markdown"
    )

@bot.message_handler(commands=["alarmas"])
def comando_listar_alarmas(mensaje):
    chat_id = mensaje.chat.id
    with lock_alarmas:
        mias = [a for a in alarmas_activas if a["chat_id"] == chat_id]
    if not mias:
        bot.reply_to(mensaje, "🔕 No tenés ninguna alarma programada en este momento.")
        return
    lineas = ["⏰ *Tus alarmas activas:*"]
    for a in mias:
        lineas.append(f"• `#{a['id']}` — *{a['hora']}* ({a['motivo']})")
    bot.reply_to(mensaje, "\n".join(lineas), parse_mode="Markdown")

@bot.message_handler(commands=["cancelar_alarma"])
def comando_cancelar_alarma(mensaje):
    partes = (mensaje.text or "").split(maxsplit=1)
    if len(partes) < 2 or not partes[1].strip().isdigit():
        bot.reply_to(mensaje, "Decime el número de alarma, por ejemplo: `/cancelar_alarma 1`", parse_mode="Markdown")
        return
    id_borrar = int(partes[1].strip())
    with lock_alarmas:
        antes = len(alarmas_activas)
        alarmas_activas[:] = [a for a in alarmas_activas if not (a["id"] == id_borrar and a["chat_id"] == mensaje.chat.id)]
        borrada = len(alarmas_activas) < antes
    if borrada:
        bot.reply_to(mensaje, f"🗑️ Alarma `#{id_borrar}` cancelada.", parse_mode="Markdown")
    else:
        bot.reply_to(mensaje, f"⚠️ No encontré ninguna alarma activa con el número `#{id_borrar}`.", parse_mode="Markdown")

@bot.message_handler(commands=["audio"])
def comando_audio(mensaje):
    partes = (mensaje.text or "").split(maxsplit=1)
    if len(partes) < 2 or not partes[1].strip():
        bot.reply_to(mensaje, "🎙️ Escribí algo después de `/audio`, por ejemplo: `/audio contame un dato curioso`", parse_mode="Markdown")
        return
    consultar_gemini_y_responder(mensaje, partes[1].strip(), forzar_audio=True)

@bot.message_handler(commands=["limpiar"])
def comando_limpiar(mensaje):
    historial_chats[mensaje.chat.id] = []
    bot.reply_to(mensaje, "🧹 Memoria reciente limpiada. Empezamos de cero.")

@bot.message_handler(func=lambda message: True)
def responder_mensaje(mensaje):
    if not mensaje.text:
        bot.reply_to(mensaje, "Por ahora solo puedo leer mensajes de texto.")
        return

    chat_id = mensaje.chat.id
    texto_usuario = mensaje.text.strip()
    texto_minuscula = texto_usuario.lower()

    # Detección de alarma en lenguaje natural
    hora_nat, motivo_nat = detectar_alarma_natural(texto_usuario)
    if hora_nat:
        alarma_id, objetivo = programar_alarma(chat_id, hora_nat, motivo_nat)
        dia_txt = "hoy" if objetivo.date() == datetime.now(ZONA_ARG).date() else "mañana"
        bot.reply_to(
            mensaje,
            f"✅ *Alarma #{alarma_id} activada*\n🕒 Hora: *{objetivo.strftime('%H:%M')}* ({dia_txt})\n📌 Motivo: *{motivo_nat}*",
            parse_mode="Markdown"
        )
        return

    # Acceso directo a YouTube
    if es_pedido_youtube(texto_minuscula):
        busqueda = extraer_busqueda_youtube(texto_minuscula)
        if busqueda:
            query = urllib.parse.quote_plus(busqueda)
            url = f"https://www.youtube.com/results?search_query={query}"
            respuesta_yt = f"🎬 Acá tenés el enlace de YouTube para *{busqueda}*:\n{url}"
        else:
            respuesta_yt = "🎬 Entrá a YouTube directo desde acá:\nhttps://www.youtube.com"

        guardar_en_historial(chat_id, "Usuario", texto_usuario)
        guardar_en_historial(chat_id, "J.A.R.V.I.S.", respuesta_yt)
        bot.reply_to(mensaje, respuesta_yt, parse_mode="Markdown")
        return

    # Respuesta inteligente con Gemini
    consultar_gemini_y_responder(mensaje, texto_usuario, forzar_audio=False)

# ==========================================
# 7. ARRANQUE DE TODOS LOS HILOS
# ==========================================
if __name__ == "__main__":
    print("Iniciando J.A.R.V.I.S. en la nube...")

    hilo_web = threading.Thread(target=correr_servidor_web, daemon=True)
    hilo_web.start()

    hilo_reloj = threading.Thread(target=correr_reloj, daemon=True)
    hilo_reloj.start()

    if TELEGRAM_CHAT_ID:
        try:
            bot.send_message(
                TELEGRAM_CHAT_ID,
                "🟢 *J.A.R.V.I.S. conectado con sistema de alarmas activo.*",
                parse_mode="Markdown"
            )
        except Exception as e:
            print(f"No se pudo enviar aviso inicial: {e}")

    while True:
        try:
            bot.infinity_polling(timeout=60, long_polling_timeout=60, skip_pending=True)
        except Exception as e:
            print(f"Error en polling de Telegram, reintentando en 5s: {e}")
            time.sleep(5)
