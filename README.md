# The Farmer's Intel 🌾 (FIA -> Farmer Intelligence Agency)

**Real market data. No guesswork.**

🔗 **GitHub Repository**: [ranjith-s/the-farmers-intel](https://github.com/ranjith-s/the-farmers-intel)

An AI-powered CLI agent that helps Indian farmers make informed selling decisions using real-time/historical government wholesale market price data. Ask questions about commodity current prices across district level mandis, historical/seasonal price trends, and get factual, data-backed answers — no speculation.

---

## What It Does

- **Price Lookup**: "What is the price of onion in Coimbatore for the last 7 days?"
- **Trader Offer Verification**: "A trader offered me ₹1,800/quintal for onions. Is that fair?"
- **Best Market Finder**: "I have a truckload of onions. Which market should I go to today?"
- **Historical Trends**: "What was the price of rice in Thanjavur last month?"
- **Crop Price Comparison**: "Did tomato or onion fetch a better price in August last year?"

All answers include prices in **both per quintal and per kg**, sourced directly from government data.

---

## How It Works

```
┌────────────────────────────────────────────────┐
│  Farmer asks a question in plain English       │
│  e.g. "Price of onion in Coimbatore?"          │
└──────────────────┬─────────────────────────────┘
                   │
                   ▼
┌────────────────────────────────────────────────┐
│  LLM (Qwen 2.5:7b via Ollama)                 │
│  - Interprets the question                     │
│  - Decides which data to fetch                 │
│  - Calls the fetch_commodity_prices tool       │
└──────────────────┬─────────────────────────────┘
                   │
                   ▼
┌────────────────────────────────────────────────┐
│  Agmarknet API (data.gov.in)                   │
│  - Returns real wholesale mandi prices         │
│  - Covers 31 states, all major crops           │
└──────────────────┬─────────────────────────────┘
                   │
                   ▼
┌────────────────────────────────────────────────┐
│  Summariser                                    │
│  - Aggregates per-market stats                 │
│  - Computes district-level averages            │
│  - Converts quintal → kg pricing               │
└──────────────────┬─────────────────────────────┘
                   │
                   ▼
┌────────────────────────────────────────────────┐
│  LLM generates a plain-language answer         │
│  with actual numbers — no predictions          │
└────────────────────────────────────────────────┘
```

---

## Tech Stack

| Component | Technology |
|---|---|
| Language | Python 3.10+ |
| LLM | Qwen 2.5:7b (via [Ollama](https://ollama.com)) |
| Data Source | [data.gov.in Agmarknet API](https://data.gov.in/resource/35985678-0d79-46b4-9ed6-6f13308a1d24) |
| Dependencies | `ollama` (Python package) — no other external deps |

---

## Setup

### Prerequisites

1. **Python 3.10+** installed
2. **Ollama** installed and running ([ollama.com](https://ollama.com))
3. Pull the model:
   ```bash
   ollama pull qwen2.5:7b
   ```

### Installation

```bash
# Clone the repository
git clone https://github.com/ranjith-s/the-farmers-intel.git

# Install the only dependency
pip install ollama

# Copy the example env file and add your API key
cp .env.example .env
# Edit .env and paste your API key from:
# https://www.data.gov.in/resource/variety-wise-daily-market-prices-data-commodity#api
```

> **Note:** The API key is free. Sign up at [data.gov.in](https://data.gov.in), navigate to the [Commodity Prices API](https://www.data.gov.in/resource/variety-wise-daily-market-prices-data-commodity#api), and copy your key.

### Run

```bash
python FIA_farmer_intelligence_agency.py
```

---

## Sample Session

```
  ========================================================
       THE FARMER'S INTEL
       Real market data. No guesswork.
  --------------------------------------------------------
       Date  : 18-06-2026
       States: 31 supported across India
       Model : qwen2.5:7b via Ollama
       Data  : data.gov.in (Agmarknet)
  --------------------------------------------------------
       Type your question in plain English/Tamil.
       Type 'exit' or 'quit' to stop.
  ========================================================

You: What is the price of onion in Coimbatore for the last 7 days?

AGENT:
On average, onion prices in Coimbatore district are around
Rs.2,700 per quintal / Rs.27 per kg. The highest price is at
Udumalpet APMC (Rs.3,250 per quintal / Rs.32.5 per kg), while
the lowest is at Sulur (Rs.2,300 per quintal / Rs.23 per kg).
```

---

## Safety Guardrails

The agent is designed with strict rules to protect farmers from bad advice:

| Guardrail | Description |
|---|---|
| **No Predictions** | Never says "prices will go up" or "hold and wait" |
| **No Sell/Hold Advice** | Refuses to advise whether to sell or hold stock |
| **No Profitability Claims** | Won't say which crop is "more profitable" (yields vary) |
| **Floor Price Checks** | Always states the market floor before evaluating trader offers |
| **Data-Only Answers** | Every number comes directly from the API, never computed by the LLM |
| **Date Clamping** | Hard cap of 30 days per query to prevent API overload |

---

## Project Structure

```
├── FIA_farmer_intelligence_agency.py   # Main agent (CLI + tool + summariser + prompt)
├── predefined_states_districts.json    # State → district mapping for validation
├── state_districts_with_details.json   # Full district list (reference data)
├── .env                                # API key (not committed)
├── .gitignore                          # Repo hygiene
└── README.md                           # This file
```

---

## Supported States

The agent currently supports **31 states and union territories** across India, including:
Tamil Nadu, Kerala, Karnataka, Andhra Pradesh, Telangana, Maharashtra, Gujarat, Rajasthan, Uttar Pradesh, Madhya Pradesh, Punjab, Haryana, West Bengal, Odisha, Bihar, Jharkhand, Himachal Pradesh, Uttarakhand, Assam, Goa, NCT of Delhi, Chandigarh, Pondicherry, Jammu and Kashmir, Tripura, Manipur, Meghalaya, Nagaland, Mizoram, Arunachal Pradesh, Sikkim, and Andaman and Nicobar.

---

## Limitations

- **Data Lag**: The Agmarknet API typically has a 1-day lag; today's prices may not be available yet.
- **Commodity Coverage**: The synonym map covers ~50 common commodities. Uncommon crops may need exact API names.
- **Local Model**: Runs on a 7B parameter model locally. Responses are good but not perfect — occasional formatting issues may occur.
- **No Yield Data**: Cannot compare crop profitability as yield-per-acre data is not available.

---

## License

This project uses publicly available government data from [data.gov.in](https://data.gov.in) under the Government Open Data License - India.
