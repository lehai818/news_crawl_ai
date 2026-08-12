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

# =====================================================================
# 1. HÀM BÓC TÁCH YFINANCE 1.5.x+
# =====================================================================
def parse_yfinance_news_item(item: dict) -> dict:
    content = item.get("content", {}) if isinstance(item.get("content"), dict) else item
    title = content.get("title") or item.get("title") or ""
    
    click_url = content.get("clickThroughUrl")
    canonical_url = content.get("canonicalUrl")
    if isinstance(click_url, dict) and click_url.get("url"):
        link = click_url.get("url")
    elif isinstance(canonical_url, dict) and canonical_url.get("url"):
        link = canonical_url.get("url")
    else:
        link = content.get("link") or item.get("link") or ""

    provider = content.get("provider", {})
    publisher = provider.get("displayName") if isinstance(provider, dict) else item.get("publisher", "Yahoo Finance")
    news_id = content.get("id") or item.get("uuid") or link

    return {
        "id": news_id,
        "title": title,
        "link": link,
        "publisher": publisher
    }

# =====================================================================
# 2. BỘ LỌC TRÙNG BẰNG FILE TEXT
# =====================================================================
def load_processed_ids() -> Set[str]:
    if not os.path.exists(TXT_FILE_PATH):
        return set()
    with open(TXT_FILE_PATH, "r", encoding="utf-8") as f:
        lines = [line.strip() for line in f if line.strip()]
    return set(lines[-MAX_SAVED_IDS:])

def save_processed_id(news_id: str):
    ids = load_processed_ids()
    ids.add(news_id)
    with open(TXT_FILE_PATH, "w", encoding="utf-8") as f:
        for _id in list(ids)[-MAX_SAVED_IDS:]:
            f.write(f"{_id}\n")

# =====================================================================
# 3. LẤY TIN TỨC & CÀO NỘI DUNG
# =====================================================================
def fetch_all_news() -> List[Dict[str, Any]]:
    TICKERS = [
        "^GSPC", "SPY", "QQQ", "XLK", "XLF",
        "NVDA", "MSFT", "GOOGL", "AAPL", "BABA", "BTC-USD", "COIN"
    ]
    raw_news = []
    print("📡 Đang tải tin tức...")
    
    for symbol in TICKERS:
        try:
            ticker = yf.Ticker(symbol)
            news_list = ticker.news or []
            for item in news_list[:3]:
                parsed = parse_yfinance_news_item(item)
                if parsed["title"] and parsed["link"]:
                    raw_news.append(parsed)
        except Exception as e:
            print(f"⚠️ Lỗi lấy tin cho {symbol}: {e}")

    return raw_news

def extract_full_text(url: str) -> str:
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
    try:
        resp = requests.get(url, headers=headers, timeout=10)
        if resp.status_code == 200:
            soup = BeautifulSoup(resp.text, "html.parser")
            paragraphs = soup.find_all("p")
            text = " ".join([p.get_text() for p in paragraphs])
            return text[:3500]
    except Exception:
        pass
    return ""

# =====================================================================
# 4. HÀM GỬI BẢN TIN TỔNG HỢP VÀO TELEGRAM (Gom nhóm)
# =====================================================================
def send_telegram_batch(category: str, articles_list: List[Dict[str, Any]]):
    if not articles_list:
        return

    thread_id = TOPIC_MAPPING.get(category, TOPIC_MAPPING["OTHER"])
    
    # Tiêu đề của bản tin gộp
    header_text = f"🔔 *BẢN TIN TỔNG HỢP [{category}] (30 PHÚT QUA)*\n"
    header_text += f"📊 Tổng số tin: {len(articles_list)}\n"
    header_text += "━" * 25 + "\n\n"

    body_chunks = []
    for idx, item in enumerate(articles_list, 1):
        block = (
            f"*{idx}. {item['title']}*\n"
            f"🏢 Nguồn: {item['publisher']}\n"
            f"💡 *Tóm tắt:* {item['summary']}\n"
            f"🔗 [Đọc bài gốc]({item['link']})\n"
            f"───────────────────\n"
        )
        body_chunks.append(block)

    full_message = header_text + "\n".join(body_chunks)

    # Telegram giới hạn 4096 ký tự/tin nhắn. Nếu quá dài thì tự cắt làm nhiều phần.
    if len(full_message) > 4000:
        parts = [full_message[i:i+3900] for i in range(0, len(full_message), 3900)]
        for part in parts:
            send_single_message(thread_id, part)
            time.sleep(1)
    else:
        send_single_message(thread_id, full_message)

def send_single_message(thread_id: int, text: str):
    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
    payload = {
        "chat_id": TELEGRAM_CHAT_ID,
        "message_thread_id": thread_id,
        "text": text,
        # "parse_mode": "Markdown",
        "disable_web_page_preview": True
    }
    res = requests.post(url, json=payload)
    if res.status_code == 200:
        print(f"✅ Đã gửi bản tin tổng hợp vào Topic (thread_id={thread_id})")
    else:
        print(f"❌ Lỗi gửi Telegram: {res.text}")

# =====================================================================
# 5. MAIN PIPELINE
# =====================================================================
def main():
    processed_ids = load_processed_ids()
    raw_news = fetch_all_news()

    # Lọc các bài chưa đăng
    queue_articles = [item for item in raw_news if item["id"] not in processed_ids]

    if not queue_articles:
        print("💤 Không có tin mới trong 30 phút qua.")
        sys.exit(0)

    total = len(queue_articles)
    print(f"📦 Tìm thấy {total} tin tức mới. Đang xử lý qua AI...")

    # client = genai.Client(api_key=GEMINI_API_KEY)
    genai.configure(api_key=GEMINI_API_KEY)
    model = genai.GenerativeModel(main_ai_model) # Hoặc "gemini-1.5-flash"

    # Dictionary lưu trữ danh sách tin đã xử lý theo từng Topic
    # Ví dụ: grouped_news["AI"] = [bài 1, bài 2], grouped_news["FINANCE"] = [bài 3]
    grouped_news = defaultdict(list)

    for idx, item in enumerate(queue_articles, 1):
        print(f"⏳ [{idx}/{total}] Đang xử lý: '{item['title'][:40]}...'")

        # --- REQ 1: AI Phân loại ---
        prompt_cls = f"""
        Phân loại tiêu đề sau vào ĐÚNG 1 nhãn:
        - "AI": Công nghệ, AI, Bán dẫn, Chip, LLM, Big Tech.
        - "FINANCE": Kinh tế vĩ mô, Lãi suất, Chứng khoán, Ngân hàng, Dầu mỏ.
        - "CRYPTO": Bitcoin, Ethereum, Crypto, Blockchain, Web3.
        - "OTHER": Các chủ đề khác.

        Tiêu đề: {item['title']}
        Chỉ trả về 1 từ nhãn (AI, FINANCE, CRYPTO, hoặc OTHER).
        """
        try:
            # res_cls = client.models.generate_content(
            res_cls = model.generate_content(prompt_cls)
            category = res_cls.text.strip().upper()
            if category not in TOPIC_MAPPING:
                category = "OTHER"
        except Exception as e:
            print(f"❌ Lỗi Gemini Classify: {e}")
            category = "OTHER"

        time.sleep(3) # Delay nhỏ giữa 2 request

        # --- REQ 2: Cào Full Text & AI Tóm tắt ---
        full_text = extract_full_text(item["link"])
        prompt_sum = f"""
        Tóm tắt bài báo sau sang Tiếng Việt trong 2-3 câu súc tích:
        Tiêu đề: {item['title']}
        Nội dung: {full_text}
        """
        try:
            res_sum = model.generate_content(prompt_sum)
                # model=main_ai_model,
            summary = res_sum.text.strip()
        except Exception as e:
            summary = "Không thể tạo tóm tắt cho bài báo này."

        # Lưu thông tin bài viết vào nhóm Topic tương ứng
        grouped_news[category].append({
            "title": item["title"],
            "publisher": item["publisher"],
            "summary": summary,
            "link": item["link"]
        })

        # Đánh dấu đã xử lý xong bài này
        save_processed_id(item["id"])

        # Delay 15 giây để duy trì Rate Limit 5 Requests/Phút của Gemini API
        if idx < total:
            time.sleep(15)

    # =====================================================================
    # GỬI CÁC BẢN TIN TỔNG HỢP VÀO TELEGRAM
    # =====================================================================
    print("\n🚀 Bắt đầu gửi bản tin gộp vào Telegram...")
    for category, articles in grouped_news.items():
        if articles:
            print(f"📤 Gửi {len(articles)} tin vào Topic [{category}]...")
            send_telegram_batch(category, articles)

if __name__ == "__main__":
    main()
