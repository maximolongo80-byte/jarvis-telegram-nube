import os
import time
import threading
import urllib.parse
import schedule
import telebot
from flask import Flask
from google import genai

# ==========================================
# 1. CONFIGURACIÓN Y VARIABLES DE ENTORNO
# ==========================================
TELEGRAM_TOKEN = os.environ.get("TELEGRAM_TOKEN")
CLAVE_API = os.environ.get("CLAVE_API")
TELEGRAM_CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID")

# Inicializamos el bot de Telegram y el cliente de Gemini
bot = telebot.TeleBot(TELEGRAM_TOKEN)
client = genai.Client(api_key=CLAVE_API)

# Personalidad de J.A.R.V.I.S.
INSTRUCCIONES_JARVIS = (
    "Sos J.A.R.V.I.S., un asistente virtual inteligente, leal, claro y con un toque "
    "de humor sutil estilo Tony Stark. Hablás en español argentino de forma natural, "
    "directa y útil. Tus respuestas en Telegram deben ser concisas y fáciles de leer en el celular."
)

# ==========================================
# 2. MINI SERVIDOR WEB (PARA QUE RENDER NO LO DUERMA)
# ==========================================
app = Flask(__name__)

@app.route("/")
def inicio():
    return "J.A.R.V.I.S. esta en linea y operativo al 100%.", 200

def correr_servidor_web():
    port = int(os.environ.get("PORT", 10000))
    app.run(host="0.0.0.0", port=port)

# ==========================================
# 3. MENSAJES AUTOMÁTICOS PROGRAMADOS
# ==========================================
def reporte_automatico():
    if not TELEGRAM_CHAT_ID:
        return
    try:
        prompt = (
            "Genera un saludo breve y con estilo J.A.R.V.I.S. para avisar que todos "
            "los sistemas en la nube siguen activos, estables y listos para ayudar."
        )
        respuesta = client.models.generate_content(
            model="gemini-2.5-flash",
            contents=f"{INSTRUCCIONES_JARVIS}\n\nTarea: {prompt}"
        )
        bot.send_message(TELEGRAM_CHAT_ID, f"🤖 *Reporte de sistema:*\n{respuesta.text}", parse_mode="Markdown")
    except Exception as e:
        print(f"Error enviando reporte automatico: {e}")

def correr_reloj():
    # En Render la hora del servidor es UTC (3 horas adelante de Argentina).
    # 13:00 UTC equivale a las 10:00 AM de Argentina.
    schedule.every().day.at("13:00").do(reporte_automatico)
    while True:
        schedule.run_pending()
        time.sleep(30)

# ==========================================
# 4. COMANDOS Y RESPUESTAS DE TELEGRAM
# ==========================================
@bot.message_handler(commands=["start", "ayuda"])
def bienvenida(mensaje):
    texto = (
        "⚡ *Sistemas J.A.R.V.I.S. en línea.*\n\n"
        "Podés hablarme de lo que quieras o pedirme cosas como:\n"
        "• `youtube [nombre del video o canción]` para mandarte el enlace directo.\n"
        "• Cualquier pregunta o idea para charlar."
    )
    bot.reply_to(mensaje, texto, parse_mode="Markdown")

@bot.message_handler(func=lambda message: True)
def responder_mensaje(mensaje):
    texto_usuario = mensaje.text.strip()
    texto_minuscula = texto_usuario.lower()

    # Si pedís abrir o buscar algo en YouTube
    if texto_minuscula.startswith("youtube") or "poneme en youtube" in texto_minuscula or "abrime youtube" in texto_minuscula:
        busqueda = (
            texto_minuscula
            .replace("abrime youtube", "")
            .replace("poneme en youtube", "")
            .replace("youtube", "")
            .strip()
        )
        if busqueda:
            query = urllib.parse.quote_plus(busqueda)
            url = f"https://www.youtube.com/results?search_query={query}"
            bot.reply_to(mensaje, f"🎬 Acá tenés el acceso directo en YouTube para *{busqueda}*:\n{url}", parse_mode="Markdown")
        else:
            bot.reply_to(mensaje, "🎬 Abrí YouTube directo desde acá:\nhttps://www.youtube.com")
        return

    # Respuesta normal usando Gemini
    try:
        bot.send_chat_action(mensaje.chat.id, "typing")
        respuesta = client.models.generate_content(
            model="gemini-2.5-flash",
            contents=f"{INSTRUCCIONES_JARVIS}\n\nUsuario dice: {texto_usuario}"
        )
        bot.reply_to(mensaje, respuesta.text)
    except Exception as e:
        bot.reply_to(mensaje, f"⚠️ Tuve un fallo procesando la solicitud: {e}")

# ==========================================
# 5. ARRANQUE DE TODOS LOS HILOS
# ==========================================
if __name__ == "__main__":
    print("Iniciando J.A.R.V.I.S. en la nube...")

    # Hilo 1: Servidor web para mantener vivo Render
    hilo_web = threading.Thread(target=correr_servidor_web, daemon=True)
    hilo_web.start()

    # Hilo 2: Reloj para mensajes automáticos diarios
    hilo_reloj = threading.Thread(target=correr_reloj, daemon=True)
    hilo_reloj.start()

    # Aviso inicial cada vez que se reinicia o despliega en Render
    if TELEGRAM_CHAT_ID:
        try:
            bot.send_message(TELEGRAM_CHAT_ID, "🟢 *J.A.R.V.I.S. reiniciado y conectado en la nube.*", parse_mode="Markdown")
        except Exception as e:
            print(f"No se pudo enviar aviso inicial: {e}")

    # Hilo principal: Escuchar mensajes de Telegram sin parar
    bot.infinity_polling(timeout=60, long_polling_timeout=60)