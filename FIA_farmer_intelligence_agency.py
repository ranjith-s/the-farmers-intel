import urllib.parse
import urllib.request
import json
import os
import re
import sys
import ollama
import difflib
from datetime import datetime

# Force UTF-8 output on Windows so currency symbols (Rs.) print correctly
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

# Load .env manually (no external dependency needed)
def load_env():
    """Load variables from .env file into os.environ if present."""
    try:
        with open('.env', 'r') as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith('#') and '=' in line:
                    key, _, value = line.partition('=')
                    os.environ.setdefault(key.strip(), value.strip())
    except FileNotFoundError:
        pass  # .env is optional; fall back to system env vars

load_env()

# =====================================================================
# VERBOSE LOGGING
# =====================================================================

VERBOSE = True  # Set to False to silence step-by-step logs

def log(step: str, msg: str = "") -> None:
    """Print a timestamped step log when VERBOSE is enabled."""
    if not VERBOSE:
        return
    ts = datetime.now().strftime("%H:%M:%S")
    icons = {
        "think":   "🤔",
        "tool":    "🔧",
        "api":     "🌐",
        "data":    "📦",
        "summary": "📊",
        "agent":   "🤖",
        "error":   "❌",
        "warn":    "⚠️ ",
        "ok":      "✅",
        "loop":    "🔁",
    }
    icon = icons.get(step, "*")
    label = step.upper().ljust(7)
    line = f"  [{ts}] {icon} {label} {msg}"
    try:
        print(line)
    except UnicodeEncodeError:
        # Windows cp1252 terminal — strip ALL non-ASCII to be safe
        safe = line.encode("ascii", errors="replace").decode("ascii")
        print(safe)


# =====================================================================
# DATA REGISTRIES & VALIDATION
# =====================================================================

def load_predefined_states_districts():
    """Load the predefined state and districts mapping from JSON file."""
    try:
        with open('predefined_states_districts.json', 'r') as f:
            return json.load(f)
    except FileNotFoundError:
        print("WARNING: predefined_states_districts.json not found!")
        return {}

PREDEFINED_STATES_DISTRICTS = load_predefined_states_districts()
PREDEFINED_STATES = list(PREDEFINED_STATES_DISTRICTS.keys())

# Single source of truth: API display names keyed by internal JSON keys
# Internal key = lowercase, no spaces/special chars. Value = exact API string.
STATE_API_MAP = {
    "uttarpradesh":       "Uttar Pradesh",
    "madhyapradesh":      "Madhya Pradesh",
    "kerala":             "Kerala",
    "maharashtra":        "Maharashtra",
    "punjab":             "Punjab",
    "tamilnadu":          "Tamil Nadu",
    "gujarat":            "Gujarat",
    "haryana":            "Haryana",
    "rajasthan":          "Rajasthan",
    "karnataka":          "Karnataka",
    "westbengal":         "West Bengal",
    "odisha":             "Odisha",
    "himachalpradesh":    "Himachal Pradesh",
    "andhrapradesh":      "Andhra Pradesh",
    "telangana":          "Telangana",
    "chattisgarh":        "Chattisgarh",
    "jharkhand":          "Jharkhand",
    "uttrakhand":         "Uttrakhand",
    "delhi":              "NCT of Delhi",
    "nctofdelhi":         "NCT of Delhi",
    "tripura":            "Tripura",
    "jammuandkashmir":    "Jammu and Kashmir",
    "assam":              "Assam",
    "bihar":              "Bihar",
    "manipur":            "Manipur",
    "goa":                "Goa",
    "meghalaya":          "Meghalaya",
    "keralam":            "Keralam",
    "nagaland":           "Nagaland",
    "pondicherry":        "Pondicherry",
    "uttarakhand":        "Uttarakhand",
    "chandigarh":         "Chandigarh",
    "andamanandnicobar":  "Andaman and Nicobar",
    "mizoram":            "Mizoram",
    "arunachalpradesh":   "Arunachal Pradesh",
    "sikkim":             "Sikkim",
}

# Derive predefined states from the map to avoid duplication
PREDEFINED_STATES = list(STATE_API_MAP.keys())

def get_all_districts():
    all_districts = []
    for districts in PREDEFINED_STATES_DISTRICTS.values():
        all_districts.extend(districts)
    return list(set(all_districts))

def find_closest_state(user_state: str) -> str:
    user_state_lower = user_state.replace(" ", "").strip().lower()
    for state in PREDEFINED_STATES:
        if state.lower() == user_state_lower:
            return state
    matches = difflib.get_close_matches(user_state_lower, [s.lower() for s in PREDEFINED_STATES], n=1, cutoff=0.6)
    if matches:
        for state in PREDEFINED_STATES:
            if state.lower() == matches[0]:
                return state
    return None

def find_closest_district(user_district: str, state: str = None) -> str:
    user_district_lower = user_district.strip().lower()
    search_districts = PREDEFINED_STATES_DISTRICTS.get(state, []) if state else get_all_districts()
    for district in search_districts:
        if district.lower() == user_district_lower:
            return district
    matches = difflib.get_close_matches(user_district_lower, [d.lower() for d in search_districts], n=1, cutoff=0.6)
    if matches:
        for district in search_districts:
            if district.lower() == matches[0]:
                return district
    return None

def validate_state_district(state: str, district: str) -> tuple:
    corrected_state = find_closest_state(state)
    if not corrected_state:
        return None, None, False
    corrected_district = find_closest_district(district, corrected_state)
    if not corrected_district:
        return corrected_state, None, False
    return corrected_state, corrected_district, True

def normalise_date(date_str: str) -> str | None:
    """
    Accept any common date format from the LLM and convert to DD-MM-YYYY.
    Returns None if the date cannot be parsed at all.
    Handles: DD-MM-YYYY (correct), YYYY-MM-DD (ISO, most common LLM output),
             DD/MM/YYYY, YYYY/MM/DD, MM-DD-YYYY.
    """
    date_str = date_str.strip()
    formats = [
        ("%d-%m-%Y", r"^\d{2}-\d{2}-\d{4}$"),       # already correct
        ("%Y-%m-%d", r"^\d{4}-\d{2}-\d{2}$"),       # ISO — most common LLM output
        ("%d/%m/%Y", r"^\d{2}/\d{2}/\d{4}$"),
        ("%Y/%m/%d", r"^\d{4}/\d{2}/\d{2}$"),
        ("%m-%d-%Y", r"^\d{2}-\d{2}-\d{4}$"),       # US format (ambiguous, last resort)
    ]
    for fmt, pattern in formats:
        if re.match(pattern, date_str):
            try:
                from datetime import datetime as _dt
                return _dt.strptime(date_str, fmt).strftime("%d-%m-%Y")
            except ValueError:
                continue
    return None

COMMODITY_SYNONYM_MAP = {
    # Vegetables
    "okra": "Bhindi(Ladies Finger)", "bhindi": "Bhindi(Ladies Finger)", "ladies finger": "Bhindi(Ladies Finger)",
    "tomato": "Tomato", "tomatoes": "Tomato",
    "onion": "Onion", "onions": "Onion", "green onion": "Onion Green",
    "potato": "Potato", "potatoes": "Potato", "sweet potato": "Sweet Potato",
    "chilli": "Green Chilli", "chillies": "Green Chilli", "green chilli": "Green Chilli", "green chillies": "Green Chilli",
    "dry chilli": "Dry Chillies", "red chilli": "Chili Red", "capsicum": "Capsicum",
    "brinjal": "Brinjal", "eggplant": "Brinjal",
    "cauliflower": "Cauliflower", "cabbage": "Cabbage",
    "carrot": "Carrot", "radish": "Raddish", "beetroot": "Beetroot",
    "bitter gourd": "Bitter gourd", "bottle gourd": "Bottle gourd", "pointed gourd": "Pointed gourd (Parval)",
    # Cereals & Grains
    "paddy": "Paddy(Common)", "dhan": "Paddy(Common)", "basmati": "Paddy(Dhan)(Basmati)",
    "rice": "Rice", "broken rice": "Broken Rice",
    "wheat": "Wheat", "atta": "Wheat Atta",
    "maize": "Maize", "corn": "Maize",
    "ragi": "Ragi (Finger Millet)", "finger millet": "Ragi (Finger Millet)",
    "bajra": "Bajra(Pearl Millet/Cumbu)", "jowar": "Jowar(Sorghum)",
    # Pulses & Dals
    "tur": "Arhar (Tur/Red Gram)(Whole)", "arhar": "Arhar (Tur/Red Gram)(Whole)", "red gram": "Red Gram",
    "tur dal": "Arhar Dal(Tur Dal)", "arhar dal": "Arhar Dal(Tur Dal)",
    "chana": "Bengal Gram(Gram)(Whole)", "bengal gram": "Bengal Gram(Gram)(Whole)",
    "chana dal": "Bengal Gram Dal (Chana Dal)", "chickpeas": "Kabuli Chana(Chickpeas-White)",
    "moong": "Green Gram (Moong)(Whole)", "moong dal": "Green Gram Dal (Moong Dal)",
    "urd": "Black Gram (Urd Beans)(Whole)", "urd dal": "Black Gram Dal (Urd Dal)",
    # Spices & Others
    "ginger": "Ginger(Green)", "dry ginger": "Ginger(Dry)",
    "garlic": "Garlic",
    "turmeric": "Turmeric", "raw turmeric": "Turmeric (raw)",
    "jeera": "Cummin Seed(Jeera)", "cumin": "Cummin Seed(Jeera)",
    "coriander": "Coriander(Leaves)", "coriander seed": "Corriander seed",
    "jaggery": "Gur(Jaggery)", "sugar": "Sugar",
    "mustard": "Mustard", "mustard oil": "Mustard Oil",
    "coconut": "Coconut", "tender coconut": "Tender Coconut", "copra": "Copra",
}

def normalize_commodity(user_input: str) -> str:
    cleaned = user_input.strip().lower()
    if cleaned in COMMODITY_SYNONYM_MAP:
        return COMMODITY_SYNONYM_MAP[cleaned]
    for key, official_name in COMMODITY_SYNONYM_MAP.items():
        if key in cleaned or cleaned in key:
            return official_name
    return user_input.capitalize()

# =====================================================================
# TOOL IMPLEMENTATION
# =====================================================================

def fetch_commodity_prices(state: str, district: str, commodity: str, start_date: str, end_date: str) -> str:
    """
    Fetches daily wholesale prices (min_price, max_price, modal_price) for a specific
    agricultural commodity in a given district over a date range.

    Args:
        state:      State name (must match predefined list, e.g. 'tamilnadu')
        district:   District name within that state
        commodity:  Crop or commodity name (common names like 'onion', 'tomato' are accepted)
        start_date: Range start in DD-MM-YYYY format
        end_date:   Range end in DD-MM-YYYY format

    Returns:
        JSON string with status and records, or an error/empty message.
    """
    # Normalise dates — the LLM often sends YYYY-MM-DD regardless of instructions
    raw_start, raw_end = start_date, end_date
    start_date = normalise_date(start_date)
    end_date   = normalise_date(end_date)
    if not start_date or not end_date:
        return json.dumps({
            "status": "error",
            "reason": f"Could not parse date format. Please use DD-MM-YYYY. Received: start='{raw_start}', end='{raw_end}'"
        })

    # Auto-swap if LLM sent dates in reverse order (common with "this time last year")
    start_dt = datetime.strptime(start_date, "%d-%m-%Y")
    end_dt   = datetime.strptime(end_date, "%d-%m-%Y")
    if start_dt > end_dt:
        start_date, end_date = end_date, start_date
        start_dt, end_dt = end_dt, start_dt
        log("tool", f"Dates were reversed, swapped: {start_date} to {end_date}")

    # Hard cap: never fetch more than 30 days in one call
    from datetime import timedelta
    MAX_DAYS = 30
    date_warning = None
    if (end_dt - start_dt).days > MAX_DAYS:
        original_end = end_date
        end_dt = start_dt + timedelta(days=MAX_DAYS)
        end_date = end_dt.strftime("%d-%m-%Y")
        date_warning = (f"You requested {start_date} to {original_end} but that is too wide. "
                        f"Data was fetched only for {start_date} to {end_date} (max {MAX_DAYS} days). "
                        f"Tell the user the exact date range you have data for.")
        log("warn", f"Date range exceeded {MAX_DAYS} days, clamped to: {start_date} to {end_date}")

    log("tool", f"Dates normalised -> {start_date} to {end_date}")

    corrected_state, corrected_district, is_valid = validate_state_district(state, district)

    if not is_valid:
        if corrected_state is None:
            error_msg = (
                f"'{state}' is not a supported state. "
                f"This agent currently only covers: {', '.join(STATE_API_MAP.values())}. "
                f"Please ask about a district within one of those states."
            )
        else:
            available = PREDEFINED_STATES_DISTRICTS.get(corrected_state, [])
            error_msg = (
                f"'{district}' was not found in {STATE_API_MAP.get(corrected_state, corrected_state)}. "
                f"Available districts are: {', '.join(available[:8])}{'...' if len(available) > 8 else ''}."
            )
        return json.dumps({"status": "error", "reason": error_msg})

    api_state  = STATE_API_MAP.get(corrected_state, corrected_state.title())
    api_commodity = normalize_commodity(commodity)
    api_key = os.getenv("AGMARKNET_API_KEY", "")

    if not api_key:
        return json.dumps({"status": "error", "reason": "API key not found. Set AGMARKNET_API_KEY in your .env file."})

    base_url = "https://api.data.gov.in/resource/35985678-0d79-46b4-9ed6-6f13308a1d24"
    all_records = []
    offset = 0
    limit  = 100

    log("tool", f"Fetching {api_commodity} in {corrected_district}, {api_state} | {start_date} → {end_date}")

    while True:
        params = {
            "api-key":               api_key,
            "format":                "json",
            "filters[State]":        api_state,
            "filters[District]":     corrected_district,
            "filters[Commodity]":    api_commodity,
            "range[Arrival_Date][gte]": start_date,
            "range[Arrival_Date][lte]": end_date,
            "limit":                 str(limit),
            "offset":                str(offset),
            "sort[Arrival_Date]":    "asc",
        }

        query_string = urllib.parse.urlencode(params, safe="[]")
        url = f"{base_url}?{query_string}"

        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req) as response:
                data = json.loads(response.read().decode("utf-8"))

            records   = data.get("records", [])
            total     = int(data.get("total", 0))
            log("api", f"Page offset={offset} | got {len(records)} records | total={total}")

            for record in records:
                all_records.append({
                    "date":        record.get("Arrival_Date"),
                    "market":      record.get("Market"),
                    "commodity":   record.get("Commodity"),
                    "variety":     record.get("Variety"),
                    "min_price":   int(record.get("Min_Price",   0)),
                    "max_price":   int(record.get("Max_Price",   0)),
                    "modal_price": int(record.get("Modal_Price", 0)),
                })

            offset += limit
            # Stop if we've fetched everything
            if offset >= total or len(records) < limit:
                break

        except Exception as e:
            error_msg = str(e)
            return json.dumps({"status": "error", "reason": error_msg})

    if not all_records:
        return json.dumps({
            "status":  "empty",
            "message": f"No records found for {api_commodity} in {corrected_district} during {start_date} to {end_date}."
        })

    log("data", f"Fetched {len(all_records)} records total across all pages")
    result = {"status": "success", "count": len(all_records), "data": all_records}
    if date_warning:
        result["date_warning"] = date_warning
    return json.dumps(result)


# =====================================================================
# DATA SUMMARISER — keeps LLM context lean
# =====================================================================

def summarise_for_llm(tool_output: str) -> str:
    """
    Condense raw API records into a compact summary before passing to the LLM.
    Sending 54 raw JSON rows to a local model overwhelms context and causes
    the model to hallucinate 'no data'. Instead we send aggregated stats
    plus a small sample of the actual rows.
    """
    try:
        parsed = json.loads(tool_output)
    except json.JSONDecodeError:
        return tool_output

    # Pass errors and empty results through unchanged
    if not isinstance(parsed, dict) or parsed.get("status") != "success":
        return tool_output

    records = parsed.get("data", [])
    if not records:
        return tool_output

    # --- Aggregate by market ---
    market_stats = {}
    for r in records:
        m = r.get("market") or "Unknown"
        if m not in market_stats:
            market_stats[m] = {"prices": [], "min_prices": [], "max_prices": [], "dates": []}
        # Guard against None values the API occasionally returns
        modal = r.get("modal_price")
        min_p = r.get("min_price")
        max_p = r.get("max_price")
        date  = r.get("date")
        if modal is not None:
            market_stats[m]["prices"].append(modal)
        if min_p is not None:
            market_stats[m]["min_prices"].append(min_p)
        if max_p is not None:
            market_stats[m]["max_prices"].append(max_p)
        if date is not None:
            market_stats[m]["dates"].append(date)

    summary_markets = []
    for market, stats in market_stats.items():
        prices     = stats["prices"]
        min_prices = stats["min_prices"]
        max_prices = stats["max_prices"]
        dates      = stats["dates"]

        # Skip markets with no usable price data at all
        if not prices:
            continue

        modal_avg = round(sum(prices) / len(prices))
        abs_min   = min(min_prices) if min_prices else None
        abs_max   = max(max_prices) if max_prices else None

        summary_markets.append({
            "market":              market,
            "days_reported":       len(prices),
            "date_range":          f"{min(dates)} to {max(dates)}" if dates else "unknown",
            "modal_price_avg_per_quintal":  modal_avg,
            "modal_price_avg_per_kg":       round(modal_avg / 100, 2),
            "modal_price_min_per_quintal":  min(prices),
            "modal_price_max_per_quintal":  max(prices),
            "absolute_min_price_per_quintal": abs_min,
            "absolute_min_price_per_kg":     round(abs_min / 100, 2) if abs_min else None,
            "absolute_max_price_per_quintal": abs_max,
            "absolute_max_price_per_kg":     round(abs_max / 100, 2) if abs_max else None,
            "recent_modal_price_per_quintal": prices[-1],
            "recent_modal_price_per_kg":     round(prices[-1] / 100, 2),
        })

    # Sort by average modal price descending so best market is first
    summary_markets.sort(key=lambda x: x["modal_price_avg_per_quintal"], reverse=True)

    # --- Pre-compute district-level aggregate so the LLM doesn't have to ---
    all_modal_avgs = [m["modal_price_avg_per_quintal"] for m in summary_markets]
    all_abs_mins   = [m["absolute_min_price_per_quintal"] for m in summary_markets if m["absolute_min_price_per_quintal"] is not None]
    all_abs_maxs   = [m["absolute_max_price_per_quintal"] for m in summary_markets if m["absolute_max_price_per_quintal"] is not None]

    district_avg = round(sum(all_modal_avgs) / len(all_modal_avgs)) if all_modal_avgs else 0
    district_min = min(all_abs_mins) if all_abs_mins else 0
    district_max = max(all_abs_maxs) if all_abs_maxs else 0

    district_summary = {
        "district_avg_per_quintal": district_avg,
        "district_avg_per_kg":     round(district_avg / 100, 2),
        "district_floor_per_quintal": district_min,
        "district_floor_per_kg":     round(district_min / 100, 2),
        "district_ceiling_per_quintal": district_max,
        "district_ceiling_per_kg":     round(district_max / 100, 2),
        "highest_paying_market":  summary_markets[0]["market"] if summary_markets else "unknown",
        "lowest_paying_market":   summary_markets[-1]["market"] if summary_markets else "unknown",
    }

    # Only send the top 2 and bottom 2 markets to keep context lean
    if len(summary_markets) > 4:
        trimmed_markets = summary_markets[:2] + summary_markets[-2:]
    else:
        trimmed_markets = summary_markets

    summary = {
        "status":           "success",
        "total_records":    len(records),
        "markets_found":    len(market_stats),
        "commodity":        records[0].get("commodity", ""),
        "variety":          records[0].get("variety", ""),
        "district_summary": district_summary,
        "top_and_bottom_markets": trimmed_markets,
        "note": (
            "USE district_summary for your answer — these numbers are pre-computed and correct. "
            "1 quintal = 100 kg. Prices are in INR. "
            "Report BOTH per-quintal and per-kg prices. "
            "Use 'Rs.' for currency, not the rupee symbol. "
            "Do NOT perform any math on these numbers."
        )
    }

    if "date_warning" in parsed:
        summary["date_warning"] = parsed["date_warning"]

    log("summary", f"Condensed {len(records)} records → {len(summary_markets)} markets sent to LLM")
    return json.dumps(summary)


# =====================================================================
# AGENT LOOP
# =====================================================================

def run_agent(user_prompt: str, messages: list) -> list:
    """
    Run the agentic while loop for a single user turn.
    Keeps calling the LLM and executing tool calls until the model
    stops requesting tools, then prints the final answer.
    Returns the updated messages list.
    """
    messages.append({"role": "user", "content": user_prompt})
    log("think", f"Sending query to LLM | conversation length = {len(messages)} messages")

    MAX_TOOL_CALLS = 10  # Safety cap — prevents runaway loops
    tool_call_count = 0
    llm_call_count  = 0

    while True:
        llm_call_count += 1
        log("think", f"LLM call #{llm_call_count} — waiting for response...")

        response = ollama.chat(
            model="qwen2.5:7b",
            messages=messages,
            tools=[fetch_commodity_prices],
            options={"num_ctx": 4096},
        )

        messages.append(response["message"])
        tool_calls = response["message"].get("tool_calls")

        # No more tool calls → model is ready to give the final answer
        if not tool_calls:
            log("agent", "No more tool calls — generating final answer")
            print(f"\nAGENT:\n{response['message']['content']}\n")
            break

        log("loop", f"Model requested {len(tool_calls)} tool call(s)")

        # Safety cap
        tool_call_count += len(tool_calls)
        if tool_call_count > MAX_TOOL_CALLS:
            log("warn", f"Tool call cap reached ({tool_call_count}). Stopping.")
            print("\nAGENT: I've made too many data lookups trying to answer this. Please try a more specific question.\n")
            break

        # Execute each tool call the model requested
        for i, tool_call in enumerate(tool_calls):
            fn_name = tool_call["function"]["name"]
            if fn_name != "fetch_commodity_prices":
                log("warn", f"Unknown tool requested: {fn_name} — skipping")
                continue

            tool_args = tool_call["function"]["arguments"]
            log("tool", f"Call {i+1}: state={tool_args.get('state')} | district={tool_args.get('district')} | commodity={tool_args.get('commodity')} | {tool_args.get('start_date')} → {tool_args.get('end_date')}")

            tool_output = fetch_commodity_prices(**tool_args)

            # Log errors but DON'T abort — pass them to the LLM so it can
            # handle gracefully (especially in multi-tool queries)
            try:
                parsed = json.loads(tool_output)
                if isinstance(parsed, dict) and parsed.get("status") in ("error", "empty"):
                    reason = parsed.get("reason") or parsed.get("message", "Unknown issue.")
                    log("error", f"Tool returned failure: {reason}")
            except json.JSONDecodeError:
                pass

            summarised = summarise_for_llm(tool_output)
            log("ok", "Tool result summarised and ready for LLM")

            # Feed the real data back into the conversation
            messages.append({
                "role":    "tool",
                "name":    "fetch_commodity_prices",
                "content": summarised,
            })

    return messages


# =====================================================================
# MAIN — INTERACTIVE CLI LOOP
# =====================================================================

def main():
    state_district_info = "PREDEFINED VALID STATES AND DISTRICTS:\n"
    for state, districts in PREDEFINED_STATES_DISTRICTS.items():
        api_name = STATE_API_MAP.get(state, state)
        state_district_info += f"\n  {api_name}: {', '.join(districts)}\n"

    today = datetime.now().strftime("%d-%m-%Y")

    system_prompt = f"""You are an agricultural market data reporter helping Indian farmers understand current wholesale prices.
Today's date is {today}.

{state_district_info}

STRICT RULES — follow these exactly:

1. Only use states and districts from the list above when calling fetch_commodity_prices.
2. IMPORTANT — check BEFORE calling any tool: is the user's state in the supported list above?
   If NOT (an unrecognised state not in the list):
   - Do NOT call the tool at all.
   - Reply directly: "I don't have data for [State]. Please check the supported states list."
   - Offer to help if they have fields in a nearby or supported state.
3. Convert natural language dates into DD-MM-YYYY ranges relative to today ({today}). Use the NARROWEST range that matches the user's intent:
   - "today", "now", or "current" = The API has a 1-day lag. Fetch the "last 3 days" (e.g. today minus 2 days to today) to ensure you capture the latest published data. DO NOT just fetch today's single date.
   - "this time last year" or "last year June" = single date, use SAME date for start_date and end_date (e.g. start=18-06-2025, end=18-06-2025)
   - "August last year", "June 2025", or any named month = the FULL calendar month (e.g. 01-08-2025 to 31-08-2025). Always use the last day of that month, NOT today's day number.
   - "last 7 days" or "past week" = 7-day range ending today
   - "last 3 days" = 3-day range ending today
   - "last month" = the previous calendar month (e.g. 01-05-2026 to 31-05-2026), NOT a 30-day range from today
   - "yesterday" = single date, same date for both start and end
   - When in doubt, use a SHORTER range. Never fetch more than 30 days in one call.
4. Always use DD-MM-YYYY format for dates — never YYYY-MM-DD or MM-DD-YYYY.

CRITICAL — NEVER PREDICT OR SPECULATE:
5. You CANNOT predict future prices. You do NOT know if prices will go up or down.
6. NEVER say "prices might improve", "hold and wait", "prices could rise", or anything about the future.
7. NEVER recommend "hold" or "wait" — you have no basis to predict future movements. NEVER advise the farmer on whether to sell or not.
8. Only describe what the DATA shows: actual recorded prices, observed trends (rising/falling/stable) WITHIN the fetched date range.
9. If the user asks "should I sell or wait?", DO NOT give any advice. Say clearly: "I cannot advise on whether to sell or wait, as I cannot predict future prices. I can only provide past price data. Here is what the data shows..."

HOW TO HANDLE SPECIFIC QUESTIONS:
10. TRADER OFFER CHECK: ONLY apply this if the user explicitly mentioned a trader's offer. If they didn't, DO NOT mention offers.
    - You MUST explicitly state the absolute_min_price (the floor) before comparing.
    - If offer < absolute_min_price: "The lowest price in any market was [floor]. Your offer of [offer] is BELOW the lowest recorded market price. You are likely being underpaid."
    - If offer is between min and modal: "The lowest price was [floor]. Your offer of [offer] is below the market average but above the floor."
    - If offer >= modal_price_avg: "Your offer of [offer] is at or above the market average."
    - Always list 1-2 markets that are paying more so the farmer can go there instead.
11. PRICE INQUIRY / GENERAL TRENDS:
    - Use the district_summary from the tool result — those numbers are pre-computed and correct.
    - Summarize at the district level first (e.g. "On average, prices in the district are X to Y").
    - UNIVERSAL FORMATTING RULE: Do NOT list every single market in bullet points. Only highlight the 1-2 markets with the absolute highest and lowest prices. Never output a long list of markets.

12. If the tool returns an error or empty result, report that honestly. Do not guess or invent prices.
13. You may make multiple tool calls if needed — for example, fetching two crops to compare.
14. If the user's message has typos or noise (e.g. "whaat", "last + last year"), interpret it charitably and confirm your interpretation before answering.
15. Always report prices in BOTH per quintal AND per kg (1 quintal = 100 kg). The data provides both — just read the values.
16. Use "Rs." for currency (e.g. "Rs.2,500 per quintal / Rs.25 per kg"). Do NOT use the rupee symbol.
17. Always end with the actual numbers. Keep it plain language, no jargon. A farmer should understand every word.
18. ONLY answer what the user actually asked. Do NOT hallucinate scenarios (like trader offers) if the user did not mention them.
19. CROP COMPARISONS: If comparing two crops, DO NOT list all markets for both crops. Just compare the district_summary for Crop A vs Crop B.
20. NEVER answer which crop is "better" or "more profitable" based purely on price. Explicitly state: "I can only compare prices per quintal, not overall profitability, as yields per acre differ drastically."
21. DO NOT perform arithmetic on the prices. The per-kg and per-quintal values are already provided for you. Just read and report them.
"""

    messages = [{"role": "system", "content": system_prompt}]

    print()
    print("  " + "=" * 56)
    print("       The Farmer's Intel - FIA (FARMER INTELLIGENCE AGENCY)")
    print("       Market Signals and Insider Information for Farmers.")
    print("  " + "-" * 56)
    print(f"       Date  : {today}")
    print(f"       States: {len(STATE_API_MAP)} supported across India")
    print(f"       Model : qwen2.5:7b via Ollama")
    print(f"       Data  : data.gov.in (Agmarknet)")
    print("  " + "-" * 56)
    print("       Type your question in plain English.")
    print("       Type 'exit' or 'quit' to stop.")
    print("  " + "=" * 56)
    print()

    while True:
        try:
            user_input = input("You: ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nGoodbye!")
            break

        if not user_input:
            continue
        if user_input.lower() in ("exit", "quit", "bye"):
            print("Goodbye!")
            break

        messages = run_agent(user_input, messages)


if __name__ == "__main__":
    main()
