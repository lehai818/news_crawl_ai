import requests
from dotenv import load_dotenv
import json
import os
import time
import html
# from google import genai
from bs4 import BeautifulSoup
import sys
from typing import List, Set, Dict, Any
# import yfinance as yf
from collections import defaultdict
import google.generativeai as genai
import re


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
# cls_ai_model = "gemini-3.1-flash-lite" # có thể chọn 2.5-pro  hoặc "gemini-3.1-flash-lite hoặc gemma-4-31b-it "
main_ai_model = "gemini-3.1-flash-lite" # gemini-3.1-flash-lite /-/ gemma-4-31b-it

# Cấu hình ID Thread/Topic tương ứng trong Supergroup Telegram
TELEGRAM_THREAD_IDS= {
    "AI": 2,       # Topic AI / Tech
    "FINANCE": 5,  # Topic Finance / Macro
    "CRYPTO": 10,  # Topic Crypto
    #"VIET_STOCK":216, # dành cho các thông tin liên quan đến thị trường chứng khoán việt nam 
    "POLITICS":249, # nói về mấy thứ drama, tweet, bắt giữ, chửi này chửi kia  
    "OTHER": 12    # Topic Other
}

TXT_FILE_PATH = "posted_ids.txt"
MAX_SAVED_IDS = 500
# Cấu hình Rate Limit (Giây)
SLEEP_BETWEEN_TICKERS = 1.5  # Nghỉ giữa mỗi lần cào Yahoo API
SLEEP_BETWEEN_TELEGRAM = 1.0 # Nghỉ giữa các lượt gửi tin nhắn Telegram

SYMBOLS = [
    # ==========================================
    # 1. CHỈ SỐ THỊ TRƯỜNG CHÍNH (BENCHMARKS)
    # ==========================================
    "^GSPC",   # S&P 500 Index
    "^DJI",    # Dow Jones Industrial Average
    "^IXIC",   # Nasdaq Composite
    "^RUT",    # Russell 2000 (Cổ phiếu vốn hóa nhỏ)
    "^VIX",    # Chỉ số đo lường rủi ro/biến động thị trường
    # ==========================================
    # 2. BÁN DẪN & CÔNG NGHỆ CAO (SEMIS & TECH)
    # ==========================================
    "NVDA",    # Nvidia (Chip AI)
    "AAPL",    # Apple
    "MSFT",    # Microsoft
    "GOOGL",   # Alphabet (Google)
    "AMZN",    # Amazon
    "META",    # Meta (Facebook)
    "TSLA",    # Tesla
    "AVGO",    # Broadcom
    "AMD",     # AMD
    "TSM",     # TSMC (Gã khổng lồ gia công chip)
    "ASML",    # ASML (Máy quang khắc chip)
    "ORCL",    # Oracle (Đám mây & Cơ sở dữ liệu)
    # ==========================================
    # 3. TÀI CHÍNH & NGÂN HÀNG (FINANCE & BANKING)
    # ==========================================
    "JPM",     # JPMorgan Chase
    "BAC",     # Bank of America
    "GS",      # Goldman Sachs
    "MS",      # Morgan Stanley
    "V",       # Visa
    "MA",      # Mastercard
    # ==========================================
    # 4. QUỸ ETF THEO NGÀNH (SECTOR ETFs)
    # ==========================================
    "SPY",     # Quỹ mô phỏng S&P 500
    "QQQ",     # Quỹ mô phỏng Nasdaq 100
    "XLK",     # Quỹ Ngành Công nghệ
    "XLF",     # Quỹ Ngành Tài chính
    "XLE",     # Quỹ Ngành Năng lượng/Dầu khí
    "XLV",     # Quỹ Ngành Y tế/Chăm sóc sức khỏe
    "XLI",     # Quỹ Ngành Công nghiệp
    "XLY",     # Quỹ Tiêu dùng không thiết yếu
    "XLP",     # Quỹ Tiêu dùng thiết yếu
    "SMH",     # Quỹ Ngành Bán dẫn (VanEck Semiconductor)
    # ==========================================
    # 5. HÀNG HÓA & TIỀN TỆ (COMMODITIES & FX)
    # ==========================================
    "GLD",     # Quỹ ETF Vàng (SPDR Gold Shares)
    "SLV",     # Quỹ ETF Bạc (iShares Silver)
    "USO",     # Quỹ Dầu thô Mỹ (United States Oil Fund)
    "DX-Y.NYB",# Chỉ số Sức mạnh Đồng USD (DXY)
    "UUP",     # Quỹ mô phỏng đồng USD
    # ==========================================
    # 6. THỊ TRƯỜNG MỚI NỔI & TOÀN CẦU (GLOBAL & EM)
    # ==========================================
    "EEM",     # iShares MSCI Emerging Markets ETF
    "FXI",     # iShares China Large-Cap ETF (Cổ phiếu Trung Quốc)
    "EWJ",     # iShares MSCI Japan ETF (Nhật Bản)
    "VGK",     # Vanguard FTSE Europe ETF (Châu Âu)
    # ==========================================
    # 7. CRYPTO & BLOCKCHAIN-LINKED
    # ==========================================
    "IBIT",    # iShares Bitcoin Trust (Bitcoin Spot ETF)
    "ETHA",    # iShares Ethereum Trust (Ethereum Spot ETF)
    "MSTR",    # MicroStrategy
    "COIN"     # Coinbase Global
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
def batch_process_news_with_gemini(raw_articles, chunk_size=20):
    if not raw_articles:
        return []

    # Cấu hình ép model trả về đúng định dạng JSON
    generation_config = {
        "response_mime_type": "application/json"
    }

    all_processed = []

    # Chia nhỏ 71 bài báo thành từng cụm (mỗi cụm 15-20 bài) để tránh tràn token và timeout
    for i in range(0, len(raw_articles), chunk_size):
        chunk = raw_articles[i:i + chunk_size]
        
        articles_text = ""
        for idx, item in enumerate(chunk, 1):
            articles_text += f"[{idx}] Mã: #{item['symbol']} | Tiêu đề: \"{item['title']}\" | Link: {item['link']} | Nguồn: {item['publisher']}\n"

        prompt = f"""
        Bạn là một chuyên gia phân tích tài chính quốc tế. Hãy xử lý danh sách tin tức sau:

        {articles_text}

        Yêu cầu:
        1. Lọc bỏ bài viết trùng lặp ý.
        2. Với mỗi bài viết:
           - Phân loại vào 1 trong các danh mục: FINANCE, AI, CRYPTO, OTHER ,POLITICS
           - Dịch tiêu đề bài báo sang Tiếng Việt.
           - Tóm tắt 2-3 câu Tiếng Việt về tác động thị trường.

        Trả về duy nhất mảng JSON:
        [
          {{
            "symbol": "TÊN_MÃ",
            "category": "TÊN_DANH_MỤC",
            "title_vi": "Tiêu đề tiếng Việt",
            "summary": "Tóm tắt",
            "link": "Đường link",
            "publisher": "Nguồn báo"
          }}
        ]
        """

        try:
            # Truyền generation_config vào model
            response = model.generate_content(
                prompt,
                generation_config=generation_config
            )
            
            text = response.text.strip()
            
            # Làm sạch nếu dính markdown fences
            if text.startswith("```"):
                text = re.sub(r"^```(?:json)?\n|\n```$", "", text, flags=re.MULTILINE).strip()
            
            data = json.loads(text)
            if isinstance(data, list):
                all_processed.extend(data)
                
            time.sleep(30) # Nghỉ 1s giữa các lượt batch để tránh rate limit AI
        except Exception as e:
            print(f"❌ Lỗi xử lý Batch (từ tin {i} đến {i+len(chunk)}): {e}")
            if 'response' in locals() and hasattr(response, 'text'):
                print(f"DEBUG Output: {response.text[:200]}")

    return all_processed

# =====================================================================
# 3. HÀM GỬI THÔNG BÁO TỔNG HỢP THEO CATEGORY VÀO THREAD TELEGRAM
# =====================================================================

def send_telegram_batch_message(category, articles):
    if not TELEGRAM_BOT_TOKEN or not TELEGRAM_CHAT_ID or not articles:
        return

    thread_id = TELEGRAM_THREAD_IDS.get(category)
    if thread_id is None:
        return

    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
    
    # Tạo tiêu đề bảng tin
    header = (
        f"📊 <b>TỔNG HỢP TIN TỨC: [{category}]</b>\n"
        f"<i>Cập nhật lúc: {time.strftime('%H:%M - %d/%m/%Y')}</i>\n"
        f"────────────────────────\n\n"
    )

    current_body = header
    part = 1

    for idx, item in enumerate(articles, 1):
        symbol = html.escape(str(item.get("symbol", "")).replace("^", ""))
        title_vi = html.escape(str(item.get("title_vi", item.get("title", ""))))
        publisher = html.escape(str(item.get("publisher", "Yahoo Finance")))
        summary = html.escape(str(item.get("summary", "")))
        link = item.get("link", "")

        article_text = (
            f"<b>{idx}. {title_vi}</b> (#{symbol})\n"
            f"📰 Nguồn: {publisher}\n"
            f"💡 <i>Tóm tắt:</i> {summary}\n"
            f"🔗 <a href='{link}'>Đọc bài gốc</a>\n\n"
        )

        # Nếu thêm bài này làm tin nhắn vượt quá 3800 ký tự -> Gửi phần hiện tại và tạo tin nhắn mới
        if len(current_body) + len(article_text) > 3800:
            _send_single_telegram_msg(url, current_body, thread_id, category, part)
            part += 1
            current_body = f"📊 <b>TỔNG HỢP [{category}] (Phần {part})</b>\n────────────────────────\n\n" + article_text
        else:
            current_body += article_text

    # Gửi phần còn lại
    if current_body:
        _send_single_telegram_msg(url, current_body, thread_id, category, part if part > 1 else None)


def _send_single_telegram_msg(url, text, thread_id, category, part=None):
    """Hàm phụ trợ gửi tin nhắn với xác thực phản hồi"""
    payload = {
        "chat_id": TELEGRAM_CHAT_ID,
        "text": text,
        "parse_mode": "HTML",
        "disable_web_page_preview": True,
        "message_thread_id": thread_id
    }
    
    try:
        res = requests.post(url, json=payload, timeout=15)
        part_str = f" (Phần {part})" if part else ""
        
        if res.status_code == 200:
            print(f"✅ Đã gửi thành công [{category}]{part_str} -> Topic: {thread_id}")
        elif res.status_code == 429:
            retry_after = res.json().get("parameters", {}).get("retry_after", 3)
            print(f"⚠️ Telegram Rate Limit, chờ {retry_after}s...")
            time.sleep(retry_after)
            requests.post(url, json=payload, timeout=15)
        else:
            print(f"❌ Lỗi gửi Telegram [{category}]: HTTP {res.status_code} - {res.text}")
    except Exception as e:
        print(f"❌ Ngoại lệ khi gửi Telegram [{category}]: {e}")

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
        cat = item.get("category", "OTHER").upper()
        if cat not in TELEGRAM_THREAD_IDS:
            cat = "OTHER"
            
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
