import datetime
import json
import random
import time
import requests

OUTPUT_FILE = "latest_stocks.json"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36",
    "Accept": "application/json, text/javascript, */*; q=0.01",
    "Accept-Language": "zh-TW,zh;q=0.9,en-US;q=0.8,en;q=0.7",
}

def safe_float(val, default=0.0):
    try:
        s = str(val).replace(",", "").strip()
        if s in ("", "--", "---", "X", "除權息", "無"):
            return default
        return float(s)
    except Exception:
        return default

def fetch_with_retry(url, retries=3):
    for i in range(retries):
        try:
            r = requests.get(url, headers=HEADERS, timeout=20)
            if r.status_code == 200:
                return r.json()
        except Exception as e:
            print(f"請求失敗 ({i+1}/{retries}): {url} -> {e}")
        time.sleep(random.uniform(2.5, 5.5))
    return None

def get_recent_weekdays(n=14):
    dates = []
    d = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8))).date()
    while len(dates) < n:
        if d.weekday() < 5:
            dates.append(d)
        d -= datetime.timedelta(days=1)
    return dates

def fetch_twse_day(date_obj):
    date_str = date_obj.strftime("%Y%m%d")
    url = f"https://www.twse.com.tw/rwd/zh/afterTrading/MI_INDEX?date={date_str}&type=ALLBUT0999&response=json"
    data = fetch_with_retry(url)
    if not data or data.get("stat") != "OK":
        return None
    target_table = None
    for tbl in data.get("tables", []):
        if "每日收盤行情" in tbl.get("title", "") and len(tbl.get("data", [])) > 500:
            target_table = tbl
            break
    if not target_table:
        return None

    rows = {}
    for row in target_table["data"]:
        code = row[0].strip()
        if not (len(code) == 4 and code.isdigit()):
            continue
        name = row[1].strip()
        vol = safe_float(row[2])
        open_p = safe_float(row[5])
        high_p = safe_float(row[6])
        low_p = safe_float(row[7])
        close_p = safe_float(row[8])
        if close_p <= 0 or vol <= 0:
            continue
        rows[code] = {
            "code": code,
            "name": name,
            "market": "TWSE",
            "date": date_obj.strftime("%Y-%m-%d"),
            "open": open_p,
            "high": high_p,
            "low": low_p,
            "close": close_p,
            "volume": round(vol / 1000, 1),
        }
    return rows if len(rows) > 500 else None

def fetch_tpex_day(date_obj):
    roc_year = date_obj.year - 1911
    date_str = f"{roc_year}/{date_obj.strftime('%m/%d')}"
    url = f"https://www.tpex.org.tw/web/stock/aftertrading/daily_close_quotes/stk_quote_result.php?l=zh-tw&d={date_str}&o=json"
    data = fetch_with_retry(url)
    if not data or "aaData" not in data or len(data.get("aaData", [])) < 300:
        return None

    rows = {}
    for row in data["aaData"]:
        code = str(row[0]).strip()
        if not (len(code) == 4 and code.isdigit()):
            continue
        name = str(row[1]).strip()
        close_p = safe_float(row[2])
        open_p = safe_float(row[4])
        high_p = safe_float(row[5])
        low_p = safe_float(row[6])
        vol = safe_float(row[8])
        if close_p <= 0 or vol <= 0:
            continue
        rows[code] = {
            "code": code,
            "name": name,
            "market": "TPEx",
            "date": date_obj.strftime("%Y-%m-%d"),
            "open": open_p,
            "high": high_p,
            "low": low_p,
            "close": close_p,
            "volume": round(vol / 1000, 1),
        }
    return rows if len(rows) > 300 else None

def main():
    candidates = get_recent_weekdays(14)
    twse_days, tpex_days = [], []

    for d in candidates:
        if len(twse_days) < 6:
            res = fetch_twse_day(d)
            if res:
                twse_days.append((d.strftime("%Y-%m-%d"), res))
            time.sleep(random.uniform(1.5, 3.0))
        if len(tpex_days) < 6:
            res = fetch_tpex_day(d)
            if res:
                tpex_days.append((d.strftime("%Y-%m-%d"), res))
            time.sleep(random.uniform(1.5, 3.0))
        if len(twse_days) >= 6 and len(tpex_days) >= 6:
            break

    if len(twse_days) < 6 and len(tpex_days) < 6:
        print("抓檔天數不足（可能遇休市或暫時阻擋），保留既有資料。")
        return

    twse_days.sort(key=lambda x: x[0])
    tpex_days.sort(key=lambda x: x[0])

    results = []
    for market_days in (twse_days, tpex_days):
        if len(market_days) < 6:
            continue
        today_str, today_map = market_days[-1]
        for code, today in today_map.items():
            history = [day_map[code] for _, day_map in market_days if code in day_map]
            if len(history) < 6:
                continue

            closes = [h["close"] for h in history]
            vols = [h["volume"] for h in history]

            ma5_today = sum(closes[-5:]) / 5
            ma5_yesterday = sum(closes[-6:-1]) / 5
            vol_ma5_prev = sum(vols[-6:-1]) / 5
            vol_ratio = (today["volume"] / vol_ma5_prev) if vol_ma5_prev > 0 else 0
            change_pct = ((today["close"] - history[-2]["close"]) / history[-2]["close"] * 100) if history[-2]["close"] > 0 else 0

            results.append({
                "code": today["code"],
                "name": today["name"],
                "market": today["market"],
                "date": today_str,
                "open": today["open"],
                "high": today["high"],
                "low": today["low"],
                "close": today["close"],
                "changePct": round(change_pct, 2),
                "volume": int(today["volume"]),
                "volMa5": round(vol_ma5_prev, 1),
                "volRatio": round(vol_ratio, 2),
                "ma5": round(ma5_today, 2),
                "ma5Prev": round(ma5_yesterday, 2),
                "isMa5Rising": ma5_today > ma5_yesterday,
                "isAboveMa5": today["close"] >= ma5_today,
                "isStrictAboveMa5": today["low"] >= ma5_today,
            })

    if not results:
        print("無有效運算結果，保留既有資料。")
        return

    payload = {
        "updatedAt": datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8))).strftime("%Y-%m-%d %H:%M"),
        "count": len(results),
        "data": results,
    }
    with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False)
    print(f"成功更新 {len(results)} 檔上市櫃資料 -> {OUTPUT_FILE}")

if __name__ == "__main__":
    main()
