# news_crawl_ai
# enlish below 


# 🤖 Automated Telegram News Bot Workflow

This system fetches financial and technology news every 30 minutes, classifies articles into specific categories using **Gemini API**, summarizes full article content in Vietnamese, and posts aggregated batch summaries to corresponding **Telegram Topics**.

---

## 📐 System Architecture & Workflow Diagram

```text
========================================================================================
             AUTOMATED TELEGRAM NEWS AGGREGATOR WORKFLOW (30-MIN INTERVAL)
========================================================================================

  [ TIMER: CRONJOB / SCHEDULER (EVERY 30 MINS) ]
                     │
                     ▼
  [ 1. FETCH ALL NEWS ] ───────────► Scans wide portfolio tickers (Macro, Tech, Finance, Crypto)
                     │               via yfinance (Safe extraction for v1.5.x+ data format)
                     ▼
  [ 2. DEDUPLICATION FILTER ] ─────► Reads 'posted_ids.txt' to filter out previously posted IDs
                     │
                     ├─────────────────── (Queue = 0) ──► [ SLEEP & WAIT FOR NEXT CYCLE ]
                     │
                     ▼ (Found N new articles in processing queue)
  ┌──────────────────────────────────────────────────────────────────────────────────┐
  │ 3. SEQUENTIAL PROCESSING LOOP (Handles 5 RPM Gemini Free Tier Rate Limit)        │
  │                                                                                  │
  │   ┌───► [ REQ 1: Gemini Classify ] ──► Sends Title -> Assigns Label              │
  │   │                                    (AI / FINANCE / CRYPTO / OTHER)           │
  │   │            │                                                                 │
  │   │            ▼                                                                 │
  │   │     [ SLEEP 3s ]                                                             │
  │   │            │                                                                 │
  │   │            ▼                                                                 │
  │   │     [ SCRAPE CONTENT ] ──────────► Scrapes Full Text using BeautifulSoup     │
  │   │            │                                                                 │
  │   │            ▼                                                                 │
  │   │   [ REQ 2: Gemini Summarize ] ─► Generates 2-3 sentence Vietnamese summary    │
  │   │            │                                                                 │
  │   │            ▼                                                                 │
  │   │     [ GROUP TO DICTIONARY ] ─────► Appends item to grouped_news[category]    │
  │   │            │                       Saves ID to 'posted_ids.txt'              │
  │   │            ▼                                                                 │
  │   └──── [ SLEEP 15s ] ────────────────► Maintains safe execution under 5 Requests/Min│
  │                                                                                  │
  └────────────────────────────────────────┬─────────────────────────────────────────┘
                                           │
                                           ▼
  [ 4. BATCH PUBLISHING TO TELEGRAM ] ────► Iterates through categories in grouped_news
                                           │
                                           ├─► Aggregates all articles per topic into 1 message
                                           ├─► Escapes Markdown characters to avoid HTTP 400
                                           │
                                           ▼
  ┌──────────────────────────────────────────────────────────────────────────────────┐
  │ 5. TELEGRAM TOPIC ROUTING (Routed by message_thread_id)                           │
  │                                                                                  │
  │   ├──► Send Single Batch Msg ──► Topic AI        (thread_id = 2)                 │
  │   ├──► Send Single Batch Msg ──► Topic FINANCE   (thread_id = 5)                 │
  │   ├──► Send Single Batch Msg ──► Topic CRYPTO    (thread_id = 10)                │
  │   └──► Send Single Batch Msg ──► Topic OTHER     (thread_id = 12)                │
  │                                                                                  │
  └──────────────────────────────────────────────────────────────────────────────────┘
