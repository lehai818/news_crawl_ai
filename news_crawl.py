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

# Cấu hình ID Thread/Topic tương ứng trong Supergroup Telegram
TELEGRAM_THREAD_IDS= {
    "AI": 2,       # Topic AI / Tech
    "FINANCE": 5,  # Topic Finance / Macro
    "CRYPTO": 10,  # Topic Crypto
    "OTHER": 12    # Topic Other
}

TXT_FILE_PATH = "posted_ids.txt"
MAX_SAVED_IDS = 500
# Cấu hình Rate Limit (Giây)
SLEEP_BETWEEN_TICKERS = 1.5  # Nghỉ giữa mỗi lần cào Yahoo API
SLEEP_BETWEEN_TELEGRAM = 1.0 # Nghỉ giữa các lượt gửi tin nhắn Telegram

SYMBOLS = [
    "^GSPC", "SPY", "QQQ", "XLK", "XLF", 
    "NVDA", "MSFT", "GOOGL", "AAPL"
]

# Khởi tạo Gemini
genai.configure(api_key=GEMINI_API_KEY)
model = genai.GenerativeModel(main_ai_model)


# =====================================================================
# 1. HÀM CÀO TIN TỨC TỪ YAHOO FINANCE
# =====================================================================
def get_ticker_news(symbol, count=2):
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
                        "symbol": symbol,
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
# 2. HÀM XỬ LÝ HÀNG LOẠT BẰNG GEMINI (BATCH PROCESSING)
# =====================================================================
def batch_process_news_with_gemini(raw_articles):
    """
    Gửi toàn bộ danh sách bài viết sang Gemini trong 1 Prompt duy nhất.
    Gemini sẽ:
    - Loại bỏ tin trùng nội dung
    - Dịch & tóm tắt sang Tiếng Việt (1-2 câu)
    - Phân loại danh mục (TÀI CHÍNH, CÔNG NGHỆ, VĨ MÔ, THỊ TRƯỜNG, KHÁC)
    """
    if not raw_articles:
        return []

    # Gom danh sách bài viết thành văn bản gửi cho Gemini
    articles_text = ""
    for idx, item in enumerate(raw_articles, 1):
        articles_text += f"[{idx}] Mã: #{item['symbol']} | Tiêu đề: \"{item['title']}\" | Link: {item['link']} | Nguồn: {item['publisher']}\n"

    prompt = f"""
    Bạn là một chuyên gia phân tích tài chính. Dưới đây là danh sách tin tức vừa cào được:

    {articles_text}

    Yêu cầu:
    1. Lọc bỏ các bài viết bị trùng lặp ý hoặc trùng nội dung.
    2. Với mỗi bài viết hợp lệ, hãy:
       - Phân loại vào 1 trong các danh mục: AI, FINANCE, CRYPTO, OTHER.
       - Dịch và tóm tắt tiêu đề/ý chính sang Tiếng Việt ngắn gọn trong 1-2 câu.
    
    Trả về kết quả dưới dạng danh sách JSON duy nhất (không thêm markdown backticks) với định dạng:
    [
      {{
        "symbol": "TÊN_MÃ",
        "category": "TÊN_DANH_MỤC",
        "summary": "Nội dung tóm tắt tiếng Việt",
        "link": "Đường link bài viết",
        "publisher": "Tên nguồn báo"
      }}
    ]
    """

    try:
        response = model.generate_content(prompt)
        text = response.text.strip()
        
        # Làm sạch chuỗi JSON nếu Gemini bọc trong Markdown code block
        if text.startswith("```"):
            lines = text.splitlines()
            text = "\n".join(lines[1:-1]).strip()
            
        return json.loads(text)
    except Exception as e:
        print(f"❌ Lỗi xử lý Batch AI: {e}")
        return []


# =====================================================================
# 3. HÀM GỬI THÔNG BÁO TỔNG HỢP THEO CATEGORY VÀO THREAD TELEGRAM
# =====================================================================
def send_telegram_batch_message(category, articles):
    if not TELEGRAM_BOT_TOKEN or not TELEGRAM_CHAT_ID or not articles:
        return

    # Xây dựng nội dung tin nhắn gộp
    header = f"📰 <b>TỔNG HỢP TIN TỨC: [{category}]</b>\n"
    header += f"⏰ <i>Cập nhật lúc: {time.strftime('%H:%M - %d/%m/%Y')}</i>\n"
    header += "───────────────────\n\n"

    body = ""
    for idx, item in enumerate(articles, 1):
        symbol = item.get("symbol", "").replace("^", "")
        summary = item.get("summary", "")
        link = item.get("link", "")
        publisher = item.get("publisher", "Yahoo")

        body += (
            f"<b>{idx}. #{symbol}</b> - {summary}\n"
            f"👉 <a href='{link}'>Xem chi tiết ({publisher})</a>\n\n"
        )

    full_message = header + body

    # url = f"[https://api.telegram.org/bot](https://api.telegram.org/bot){TELEGRAM_BOT_TOKEN}/sendMessage"
    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
    payload = {
        "chat_id": TELEGRAM_CHAT_ID,
        "text": full_message,
        "parse_mode": "HTML",
        "disable_web_page_preview": True # Đặt True để tin nhắn không bị phình to do preview link
    }

    # Định tuyến Thread Telegram dựa vào Category
    thread_id = TELEGRAM_THREAD_IDS.get(category)
    if thread_id is not None:
        payload["message_thread_id"] = thread_id

    try:
        res = requests.post(url, json=payload, timeout=10)
        if res.status_code == 429:
            print("⚠️ Telegram Hit Rate Limit, tạm hoãn 3 giây...")
            time.sleep(3)
            requests.post(url, json=payload, timeout=10)
        print(f"✅ Đã gửi bản tin gộp [{category}] ({len(articles)} tin) -> Thread ID: {thread_id}")
    except Exception as e:
        print(f"❌ Lỗi gửi Telegram cho danh mục {category}: {e}")


# =====================================================================
# 4. LUỒNG CHẠY CHÍNH (MAIN PROCESS)
# =====================================================================
def main():
    print("🚀 Bắt đầu quá trình cào tin...")
    all_raw_articles = []
    processed_links = set()

    # BƯỚC 1: Thu thập toàn bộ tin tức thô từ các Ticker
    for symbol in SYMBOLS:
        print(f"📡 Đang tải tin tức cho {symbol}...")
        articles = get_ticker_news(symbol, count=2)
        
        for art in articles:
            if art["link"] not in processed_links:
                processed_links.add(art["link"])
                all_raw_articles.append(art)
        
        time.sleep(SLEEP_BETWEEN_TICKERS)

    if not all_raw_articles:
        print("❌ Không thu thập được tin tức mới nào.")
        return

    print(f"📊 Thu thập thành công {len(all_raw_articles)} tin thô. Đang gửi sang Gemini AI để xử lý...")

    # BƯỚC 2: Gửi toàn bộ dữ liệu sang Gemini xử lý 1 lần duy nhất
    processed_articles = batch_process_news_with_gemini(all_raw_articles)
    
    if not processed_articles:
        print("❌ Không có dữ liệu trả về từ Gemini.")
        return

    # BƯỚC 3: Gom nhóm bài viết theo Danh mục (Category Aggregation)
    categorized_news = {}
    for item in processed_articles:
        cat = item.get("category", "THỊ TRƯỜNG").upper()
        if cat not in TELEGRAM_THREAD_IDS:
            cat = "THỊ TRƯỜNG"
            
        if cat not in categorized_news:
            categorized_news[cat] = []
        categorized_news[cat].append(item)

    print(f"📦 Đã phân loại xong thành {len(categorized_news)} danh mục. Đang gửi Telegram...")

    # BƯỚC 4: Gửi mỗi Danh mục thành 1 tin nhắn duy nhất vào Thread tương ứng
    for category, articles in categorized_news.items():
        send_telegram_batch_message(category, articles)
        time.sleep(SLEEP_BETWEEN_TELEGRAM)

    print("🎉 Hoàn tất chu kỳ cào tin và gửi bản tin tổng hợp!")

if __name__ == "__main__":
    main()
