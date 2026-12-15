import os
import time
import threading
import urllib.parse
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

# Inicializamos el bot de Telegram y el cliente de Gemini
bot = telebot.TeleBot(TELEGRAM_TOKEN)
client = genai.Client(api_key=CLAVE_API)

def enviar_voz(chat_id, texto):
    if not texto or not texto.strip():
        return
    archivo = "jarvis_voz.mp3"
    tts = gTTS(text=texto[:800], lang="es")
    tts.save(archivo)
    try:
        with open(archivo, "rb") as audio:
            bot.send_audio(chat_id, audio)
    finally:
        if os.path.exists(archivo):
            os.remove(archivo)

# Personalidad de J.A.R.V.I.S.
INSTRUCCIONES_JARVIS = (
    "Sos J.A.R.V.I.S., un asistente virtual inteligente, leal, claro y con un toque "
    "de humor sutil estilo Tony Stark. Hablás en español argentino de forma natural, "
    "directa y útil. Tus respuestas en Telegram deben ser concisas, bien ordenadas y "
    "fáciles de leer en el celular."
)

# Memoria corta por chat para mantener contexto reciente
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
# 2. MINI SERVIDOR WEB (PARA QUE RENDER NO LO DUERMA)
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
        "modelo_ia": "gemini-3.5-flash-lite"
    }, 200

def correr_servidor_web():
    port = int(os.environ.get("PORT", 10000))
    app.run(host="0.0.0.0", port=port, debug=False, use_reloader=False)

# ==========================================
# 3. MENSAJES AUTOMÁTICOS PROGRAMADOS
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
    # En Render la hora del servidor suele ser UTC (3 horas adelante de Argentina).
    # 13:00 UTC equivale aproximadamente a las 10:00 AM de Argentina.
    schedule.every().day.at("13:00").do(reporte_automatico)
    while True:
        schedule.run_pending()
        time.sleep(30)

# ==========================================
# 4. FUNCIONES AUXILIARES DE YOUTUBE Y TEXTO
# ==========================================
def es_pedido_youtube(texto_minuscula):
    gatillos = [
        "youtube",
        "abrime youtube",
        "abre youtube",
        "poneme en youtube",
        "pone en youtube",
        "poneme un video",
        "pone un video",
        "buscame en youtube",
        "busca en youtube"
    ]
    return any(texto_minuscula.startswith(g) or f" {g}" in texto_minuscula for g in gatillos)

def extraer_busqueda_youtube(texto_minuscula):
    limpiar = [
        "buscame en youtube",
        "busca en youtube",
        "poneme en youtube",
        "pone en youtube",
        "poneme un video de",
        "pone un video de",
        "poneme un video",
        "pone un video",
        "abrime youtube",
        "abre youtube",
        "youtube"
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

# ==========================================
# 5. COMANDOS Y RESPUESTAS DE TELEGRAM
# ==========================================
@bot.message_handler(commands=["start", "ayuda"])
def bienvenida(mensaje):
    texto = (
        "⚡ *Sistemas J.A.R.V.I.S. en línea y actualizados.*\n\n"
        "Podés hablarme de lo que quieras o usar estos comandos:\n"
        "• `/estado` — Verifica que el bot y los servicios estén activos.\n"
        "• `/audio [mensaje]` — Te responde con texto y mensaje de voz.\n"
        "• `/limpiar` — Borra la memoria reciente de nuestra charla.\n"
        "• `youtube [canción o video]` — Te mando el enlace directo de búsqueda.\n"
        "• Cualquier duda, tarea, idea o charla normal."
    )
    bot.reply_to(mensaje, texto, parse_mode="Markdown")

@bot.message_handler(commands=["estado"])
def comando_estado(mensaje):
    texto = (
        "🟢 *Estado del sistema:* Operativo\n"
        "☁️ *Servidor:* Render Web Service activo\n"
        "🧠 *Modelo IA:* `gemini-3.5-flash-lite`\n"
        "⏰ *Reporte diario:* Programado automáticamente"
    )
    bot.reply_to(mensaje, texto, parse_mode="Markdown")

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

    # Respuesta inteligente con Gemini (y audio si se pide)
    consultar_gemini_y_responder(mensaje, texto_usuario, forzar_audio=False)

# ==========================================
# 6. ARRANQUE DE TODOS LOS HILOS
# ==========================================
if __name__ == "__main__":
    print("Iniciando J.A.R.V.I.S. en la nube...")

    # Hilo 1: Servidor web para mantener vivo Render con UptimeRobot
    hilo_web = threading.Thread(target=correr_servidor_web, daemon=True)
    hilo_web.start()

    # Hilo 2: Reloj para mensajes automáticos diarios
    hilo_reloj = threading.Thread(target=correr_reloj, daemon=True)
    hilo_reloj.start()

    # Aviso inicial cada vez que se reinicia o despliega en Render
    if TELEGRAM_CHAT_ID:
        try:
            bot.send_message(
                TELEGRAM_CHAT_ID,
                "🟢 *J.A.R.V.I.S. actualizado y conectado en la nube (`gemini-3.5-flash-lite`).*",
                parse_mode="Markdown"
            )
        except Exception as e:
            print(f"No se pudo enviar aviso inicial: {e}")

    # Hilo principal: Escuchar mensajes de Telegram sin parar
    while True:
        try:
            bot.infinity_polling(timeout=60, long_polling_timeout=60, skip_pending=True)
        except Exception as e:
            print(f"Error en polling de Telegram, reintentando en 5s: {e}")
            time.sleep(5)
