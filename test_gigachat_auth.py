import os
import uuid
import urllib3
import requests
from dotenv import load_dotenv

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

AUTH_URL = "https://ngw.devices.sberbank.ru:9443/api/v2/oauth"

load_dotenv()

client_id = os.getenv("GIGACHAT_CLIENT_ID")
client_secret = os.getenv("GIGACHAT_CLIENT_SECRET")

print("CLIENT_ID:", client_id)
print("CLIENT_SECRET (первые 6 символов):", (client_secret or "")[:6], "...")

if not client_secret:
    print("❌ Переменная GIGACHAT_CLIENT_SECRET не найдена в .env")
    exit(1)

# ВАЖНО: для персонального GigaChat используем СЕКРЕТ КАК ЕСТЬ,
# без дополнительного base64 и без client_id.
auth_header = client_secret.strip()

headers = {
    "Authorization": f"Basic {auth_header}",
    "Content-Type": "application/x-www-form-urlencoded",
    "RqUID": str(uuid.uuid4()),
}
data = {"scope": "GIGACHAT_API_PERS"}

resp = requests.post(AUTH_URL, headers=headers, data=data, verify=False, timeout=30)

print("\nСтатус:", resp.status_code)
print("Тело ответа:")
print(resp.text)