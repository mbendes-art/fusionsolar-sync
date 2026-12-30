import csv
import os
import subprocess
import time
from datetime import date, datetime, timedelta, timezone
import requests
from playwright.sync_api import sync_playwright

# --- AYARLAR ---
KULLANICI_ADI = os.environ["FS_USER"]
SIFRE = os.environ["FS_PASS"]

LOGIN_URL = "https://intl.fusionsolar.huawei.com/pvmswebsite/login/build/index.html"
API_URL = "https://sg5.fusionsolar.huawei.com/rest/pvms/web/report/v1/station/station-kpi-list"
MO_CATI = "NE=70591914"
MO_ARAZI = "NE=70591922"
CSV_DOSYA = "uretim.csv"

def oturum_bilgisi_al():
    auth = {"cookie": "", "roarand": ""}
    def on_request(request):
        if "fusionsolar.huawei.com/rest/" in request.url:
            headers = request.headers
            if "roarand" in headers and not auth["roarand"]:
                auth["roarand"] = headers["roarand"]
            if "cookie" in headers and not auth["cookie"]:
                auth["cookie"] = headers["cookie"]

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context()
        page = context.new_page()
        page.on("request", on_request)

        page.goto(LOGIN_URL, timeout=60000)
        page.wait_for_load_state("networkidle")
        page.locator('input[type="text"], input#username').first.fill(KULLANICI_ADI)
        page.locator('input[type="password"], input#value').first.fill(SIFRE)
        page.locator('button[type="submit"], #submitDataverify, .login_btn').first.click()

        for _ in range(25):
            if auth["roarand"] and "pvmswebsite" in page.url:
                break
            time.sleep(1)

        cookies = context.cookies()
        if cookies:
            auth["cookie"] = "; ".join(f"{c['name']}={c['value']}" for c in cookies)
        browser.close()

    if not auth["roarand"] or not auth["cookie"]:
        raise Exception("Oturum bilgisi yakalanamadı!")
    return auth

def istasyon_verisi_cek(auth, mo_string, yil, ay):
    tz_tr = timezone(timedelta(hours=3))
    stat_time_ms = int(datetime(yil, ay, 1, 0, 0, tzinfo=tz_tr).timestamp() * 1000)
    headers = {
        "Accept": "application/json, text/plain, */*",
        "Content-Type": "application/json",
        "Locale": "tr-TR",
        "Origin": "https://sg5.fusionsolar.huawei.com",
        "Referer": "https://sg5.fusionsolar.huawei.com/uniportal/pvmswebsite/assets/build/cloud.html",
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
        "async": "true",
        "roarand": auth["roarand"],
        "x-non-renewal-session": "true",
        "x-timezone-offset": "180",
        "Cookie": auth["cookie"],
    }
    payload = {
        "currencyUnit": "¥",
        "orderBy": "fmtCollectTimeStr",
        "page": 1,
        "pageSize": 100,
        "moList": [{"moType": 20801, "moString": mo_string}],
        "counterIDs": ["productPower", "inverterPower", "onGridPower", "perpowerRatio", "usePower", "selfUsePower", "powerProfit"],
        "sort": "asc",
        "statDim": "4",
        "statTime": stat_time_ms,
        "statType": "1",
        "station": "1",
        "timeZone": 3,
        "timeZoneStr": "Europe/Istanbul",
    }
    r = requests.post(API_URL, json=payload, headers=headers, timeout=30)
    r.raise_for_status()
    sonuc = {}
    for item in r.json().get("data", {}).get("list", []):
        tarih_str = item.get("fmtCollectTimeStr", "")[:10]
        guc = item.get("productPower")
        if tarih_str and guc is not None:
            sonuc[tarih_str] = float(guc)
    return sonuc

def github_gonder():
    subprocess.run(["git", "add", CSV_DOSYA], check=True)
    durum = subprocess.run(["git", "diff", "--cached", "--quiet"])
    if durum.returncode != 0:
        subprocess.run(["git", "commit", "-m", f"Guncelleme {date.today()}"], check=True)
        subprocess.run(["git", "push"], check=True)
        print("[TAMAM] uretim.csv GitHub'a gönderildi.")
    else:
        print("[BİLGİ] Yeni değişiklik yok, push yapılmadı.")

def main():
    dun = date.today() - timedelta(days=1)
    yil, ay = dun.year, dun.month
    auth = oturum_bilgisi_al()
    cati = istasyon_verisi_cek(auth, MO_CATI, yil, ay)
    arazi = istasyon_verisi_cek(auth, MO_ARAZI, yil, ay)

    with open(CSV_DOSYA, "w", newline="", encoding="utf-8") as f:
        yazici = csv.writer(f, delimiter=";")
        yazici.writerow(["tarih", "cati_ges", "arazi_ges"])
        for gun in range(1, dun.day + 1):
            t_str = f"{yil}-{ay:02d}-{gun:02d}"
            yazici.writerow([t_str, cati.get(t_str, ""), arazi.get(t_str, "")])

    print(f"[TAMAM] {CSV_DOSYA} güncellendi.")
    github_gonder()

if __name__ == "__main__":
    main()