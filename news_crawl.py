import requests
from dotenv import load_dotenv
import json
import os
import time
# from google import genai
from bs4 import BeautifulSoup
import sys
from typing import List, Set, Dict, Any
import yfinance as yf
from collections import defaultdict
import google.generativeai as genai



# Nạp các biến từ file .env vào môi trường
load_dotenv("key.env")

# Lấy giá trị ra dùng
bot_token = os.getenv("Telegram_pivot_bot_id")
chat_id = os.getenv("news_channel")
gemini_api_key = os.getenv("gemimi_api")

# Kiểm tra xem đã lấy được key chưa
if not bot_token:
    raise ValueError("❌ Không tìm thấy TOKEN trong file .env!")

print("✅ Đã lấy Key thành công:")

# =====================================================================
# CẤU HÌNH CONFIG
# =====================================================================
GEMINI_API_KEY = gemini_api_key
TELEGRAM_BOT_TOKEN = bot_token
TELEGRAM_CHAT_ID = chat_id
# cls_ai_model = "gemini-3.1-flash-lite" # có thể chọn 2.5-pro  hoặc "gemini-2.0-flash-lite"
main_ai_model = "gemini-3.1-flash-lite"
# Bảng Mapping chuẩn của bạn
TOPIC_MAPPING = {
    "AI": 2,       # Topic AI / Tech
    "FINANCE": 5,  # Topic Finance / Macro
    "CRYPTO": 10,  # Topic Crypto
    "OTHER": 12    # Topic Other
}

TXT_FILE_PATH = "posted_ids.txt"
MAX_SAVED_IDS = 500

# Cấu hình Rate Limit (Giây)
SLEEP_BETWEEN_TICKERS = 2.0  # Nghỉ giữa mỗi mã cổ phiếu
SLEEP_BETWEEN_GEMINI = 15  # Nghỉ giữa các lần gọi Gemini AI
SLEEP_BETWEEN_TELEGRAM = 0.5 # Nghỉ giữa các lần gửi tin nhắn Telegram

SYMBOLS = [
    "^GSPC", "SPY", "QQQ", "XLK", "XLF", 
    "NVDA", "MSFT", "GOOGL", "AAPL"
]

# Khởi tạo Gemini
genai.configure(api_key=GEMINI_API_KEY)
model = genai.GenerativeModel("gemini-2.5-flash")


# =====================================================================
# HÀM LẤY TIN TỨC TỪ YAHOO FINANCE
# =====================================================================
def get_ticker_news(symbol, count=3):
    formatted_symbol = symbol.replace("^", "%5E")
    url = f"https://query2.finance.yahoo.com/v1/finance/search?q={formatted_symbol}&newsCount={count}"
    
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/120.0.0.0 Safari/537.36"
        )
    }
    
    try:
        response = requests.get(url, headers=headers, timeout=10)
        if response.status_code == 200:
            data = response.json()
            raw_news = data.get("news", [])
            news_list = []
            
            for item in raw_news:
                title = item.get("title")
                link = item.get("link")
                publisher = item.get("publisher", "Yahoo Finance")
                
                if title and link:
                    news_list.append({
                        "title": title,
                        "link": link,
                        "publisher": publisher
                    })
            return news_list
        elif response.status_code == 429:
            print(f"⚠️ Yahoo Finance Hit Rate Limit cho {symbol}, tạm nghỉ 5s...")
            time.sleep(5)
            return []
        else:
            print(f"⚠️ Yahoo API HTTP {response.status_code} cho {symbol}")
            return []
    except Exception as e:
        print(f"❌ Lỗi khi lấy tin {symbol}: {e}")
        return []


# =====================================================================
# HÀM XỬ LÝ AI VỚI GEMINI
# =====================================================================
def process_news_with_gemini(symbol, title):
    prompt = f"""
    Bạn là một chuyên gia phân tích tài chính. Hãy xử lý bài báo dưới đây:
    Mã chứng khoán liên quan: {symbol}
    Tiêu đề bài báo: "{title}"

    Yêu cầu:
    1. Phân loại danh mục (Chỉ chọn 1 trong các từ: TÀI CHÍNH, CÔNG NGHỆ, VĨ MÔ, THỊ TRƯỜNG, KHÁC).
    2. Dịch và tóm tắt tiêu đề/ý chính sang Tiếng Việt trong 1-2 câu ngắn gọn, súc tích.

    Trả về kết quả theo định dạng JSON duy nhất như sau (không thêm markdown backticks):
    {{"category": "TÊN_DANH_MỤC", "summary": "Nội dung tóm tắt tiếng Việt"}}
    """
    
    try:
        response = model.generate_content(prompt)
        text = response.text.strip()
        
        if text.startswith("```"):
            lines = text.splitlines()
            text = "\n".join(lines[1:-1]).strip()
            
        data = json.loads(text)
        category = data.get("category", "THỊ TRƯỜNG").upper()
        if category not in TELEGRAM_THREAD_IDS:
            category = "THỊ TRƯỜNG"
            
        return category, data.get("summary", title)
    except Exception as e:
        print(f"⚠️ Lỗi AI cho {symbol}: {e}")
        return "THỊ TRƯỜNG", title


# =====================================================================
# HÀM GỬI THÔNG BÁO THEO THREAD TELEGRAM
# =====================================================================
def send_telegram_message(message, category="KHÁC"):
    if not TELEGRAM_BOT_TOKEN or not TELEGRAM_CHAT_ID:
        print(message)
        return
        
    url = f"[https://api.telegram.org/bot](https://api.telegram.org/bot){TELEGRAM_BOT_TOKEN}/sendMessage"
    payload = {
        "chat_id": TELEGRAM_CHAT_ID,
        "text": message,
        "parse_mode": "HTML",
        "disable_web_page_preview": False
    }
    
    # Lấy ID Topic/Thread tương ứng với danh mục
    thread_id = TELEGRAM_THREAD_IDS.get(category)
    if thread_id is not None:
        payload["message_thread_id"] = thread_id
        
    try:
        res = requests.post(url, json=payload, timeout=10)
        if res.status_code == 429:
            print("⚠️ Telegram Hit Rate Limit, tạm hoãn 3 giây...")
            time.sleep(3)
            requests.post(url, json=payload, timeout=10)
    except Exception as e:
        print(f"❌ Lỗi gửi Telegram: {e}")


# =====================================================================
# LUỒNG CHẠY CHÍNH (MAIN PROCESS)
# =====================================================================
def main():
    print("🚀 Bắt đầu quá trình cào tin và xử lý AI...")
    processed_links = set()
    
    for symbol in SYMBOLS:
        print(f"📡 Đang tải tin tức cho {symbol}...")
        articles = get_ticker_news(symbol, count=2)
        
        # Tạm nghỉ sau khi gọi Yahoo API
        time.sleep(SLEEP_BETWEEN_TICKERS)
        
        if not articles:
            continue
            
        for article in articles:
            link = article["link"]
            title = article["title"]
            publisher = article["publisher"]
            
            if link in processed_links:
                continue
            processed_links.add(link)
            
            # 1. Gọi Gemini AI phân loại & tóm tắt
            category, summary_vi = process_news_with_gemini(symbol, title)
            
            # Tạm nghỉ để tuân thủ Gemini API Rate Limit
            time.sleep(SLEEP_BETWEEN_GEMINI)
            
            # 2. Tạo tin nhắn
            message = (
                f"🏷 <b>[{category}] #{symbol}</b>\n"
                f"📰 <b>{summary_vi}</b>\n\n"
                f"🔗 <a href='{link}'>Đọc bài gốc ({publisher})</a>"
            )
            
            # 3. Gửi vào đúng Thread/Topic trong Telegram
            send_telegram_message(message, category=category)
            print(f"✅ Đã gửi tin [{category}] (#{symbol}) -> Thread ID: {TELEGRAM_THREAD_IDS.get(category)}")
            
            # Tạm nghỉ để tránh Telegram Anti-Spam
            time.sleep(SLEEP_BETWEEN_TELEGRAM)

    print("🎉 Hoàn tất chu kỳ cào tin!")

if __name__ == "__main__":
    main()
