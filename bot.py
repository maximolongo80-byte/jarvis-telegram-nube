import datetime
import json
import os
import re
import time
import urllib.error
import urllib.request
from google import genai
from google.genai import types

CLAVE_API = os.environ.get("CLAVE_API", "").strip()
TELEGRAM_TOKEN = re.sub(r"\s+", "", os.environ.get("TELEGRAM_TOKEN", ""))
TELEGRAM_CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID", "8469526997").strip()

if not CLAVE_API or not TELEGRAM_TOKEN:
  raise RuntimeError(
      "Faltan configurar CLAVE_API o TELEGRAM_TOKEN en las variables de"
      " entorno."
  )

cliente_ia = genai.Client(api_key=CLAVE_API)
chat_jarvis = cliente_ia.chats.create(
    model="gemini-3.5-flash-lite",
    config=types.GenerateContentConfig(
        system_instruction=(
            "Sos J.A.R.V.I.S., el asistente personal de Máximo. Respondé en"
            " español, de forma amigable, clara y breve."
        )
    ),
)


def enviar_mensaje(chat_id, texto):
  url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage"
  payload = json.dumps({"chat_id": str(chat_id), "text": str(texto)}).encode(
      "utf-8"
  )
  req = urllib.request.Request(
      url,
      data=payload,
      headers={"Content-Type": "application/json"},
      method="POST",
  )
  with urllib.request.urlopen(req, timeout=8) as resp:
    data = json.loads(resp.read().decode("utf-8", errors="ignore"))
    return bool(data.get("ok"))


def obtener_updates(offset=None):
  url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/getUpdates?timeout=5"
  if offset is not None:
    url += f"&offset={offset}"
  with urllib.request.urlopen(url, timeout=10) as resp:
    return json.loads(resp.read().decode("utf-8", errors="ignore"))


def responder(texto):
  limpio = (texto or "").strip()
  minuscula = limpio.lower()

  if minuscula in ("hola jarvis", "hola jarvis!", "jarvis", "hola"):
    return "Hola Maximo"

  if "hora" in minuscula and len(minuscula) < 35:
    return f"Son las {datetime.datetime.now().strftime('%H:%M')}, Maximo."

  if ("fecha" in minuscula or "dia" in minuscula or "día" in minuscula) and len(
      minuscula
  ) < 35:
    return f"Hoy es {datetime.datetime.now().strftime('%d/%m/%Y')}, Maximo."

  try:
    res = chat_jarvis.send_message(limpio)
    return res.text.strip() if res.text else "No recibí respuesta esta vez."
  except Exception as e:
    print(f"[Error Gemini]: {e}")
    return "Tuve un problema al consultar a Gemini."


def main():
  print("J.A.R.V.I.S. nube iniciado...")
  offset = None
  while True:
    try:
      data = obtener_updates(offset=offset)
      if data.get("ok"):
        for item in data.get("result", []):
          offset = item["update_id"] + 1
          msg = item.get("message") or item.get("edited_message")
          if not msg:
            continue
          texto = msg.get("text")
          remitente = str(msg.get("chat", {}).get("id", ""))
          if texto and remitente == TELEGRAM_CHAT_ID:
            respuesta = responder(texto)
            enviar_mensaje(remitente, respuesta)
    except Exception as e:
      print(f"[Aviso bucle]: {e}")
      time.sleep(2)
    time.sleep(0.2)


if __name__ == "__main__":
  main()