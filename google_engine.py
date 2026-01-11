import pandas as pd
from serpapi import GoogleSearch
import os
from dotenv import load_dotenv
import time
from functools import wraps

# Load environment variables
load_dotenv()
API_KEY = os.getenv("SERPAPI_KEY")

if not API_KEY:
    print(" WARNING: SERPAPI_KEY not found in .env file.")
    print("Please create a .env file with: SERPAPI_KEY=your_key_here")

# --- RATE LIMITING DECORATOR ---
def rate_limit(calls_per_minute=10):
    """
    Decorator to prevent API rate limit issues.
    SerpApi has limits, so we space out calls.
    """
    min_interval = 60.0 / calls_per_minute
    last_called = [0.0]
    
    def decorator(func):
        @wraps(func)
        def wrapper(*args, **kwargs):
            elapsed = time.time() - last_called[0]
            left_to_wait = min_interval - elapsed
            if left_to_wait > 0:
                time.sleep(left_to_wait)
            ret = func(*args, **kwargs)
            last_called[0] = time.time()
            return ret
        return wrapper
    return decorator

# --- CORE FUNCTIONS ---

@rate_limit(calls_per_minute=8)
def get_related_queries(seed_keyword):
    """
    Fetches 'Rising' related queries using SerpApi.
    These are the breakout trends in the niche.
    
    Returns: DataFrame with columns ['Related Trend', 'Growth %']
    """
    if not API_KEY:
        print("ERROR: Cannot fetch trends without API key.")
        return pd.DataFrame()

    params = {
        "engine": "google_trends",
        "q": seed_keyword,
        "data_type": "RELATED_QUERIES",
        "api_key": API_KEY
    }

    try:
        search = GoogleSearch(params)
        results = search.get_dict()
        
        # Check if we have rising queries
        if "related_queries" in results and "rising" in results["related_queries"]:
            rising_items = results["related_queries"]["rising"]
            
            clean_data = []
            for item in rising_items:
                # Handle both percentage and "Breakout" values
                growth_value = item.get("value", "0")
                if isinstance(growth_value, str):
                    growth_value = growth_value.replace("%", "").replace("+", "")
                
                clean_data.append({
                    "Related Trend": item.get("query", "Unknown"),
                    "Growth %": growth_value
                })
            
            df = pd.DataFrame(clean_data)
            return df.head(10)
        else:
            print(f"No rising trends found for '{seed_keyword}'")
            return pd.DataFrame()
            
    except Exception as e:
        print(f"SerpApi Error in get_related_queries: {e}")
        return pd.DataFrame()

@rate_limit(calls_per_minute=8)
def get_interest_over_time(keyword):
    """
    Fetches historical interest graph data using SerpApi.
    Uses TIMESTAMPS (robust) instead of date strings (fragile).
    
    Returns: DataFrame with dates as index and interest scores as values
    """
    if not API_KEY:
        print("ERROR: Cannot fetch interest data without API key.")
        return pd.DataFrame()

    params = {
        "engine": "google_trends",
        "q": keyword,
        "data_type": "TIMESERIES",
        "api_key": API_KEY
    }

    try:
        search = GoogleSearch(params)
        results = search.get_dict()
        
        if "interest_over_time" in results and "timeline_data" in results["interest_over_time"]:
            timeline = results["interest_over_time"]["timeline_data"]
            
            dates = []
            values = []
            
            for point in timeline:
                # STRATEGY: Use 'timestamp' (Unix epoch) if available
                # This is more reliable than parsing date strings
                if "timestamp" in point:
                    try:
                        ts = int(point["timestamp"])
                        dt_obj = pd.to_datetime(ts, unit='s')
                        dates.append(dt_obj)
                    except (ValueError, TypeError):
                        # Fallback if timestamp is corrupted
                        dates.append(pd.Timestamp.now())
                else:
                    # Fallback to string parsing if timestamp is missing
                    raw_date = point.get("date", "")
                    
                    # Handle date ranges like "Dec 8-14" -> take first date
                    if "–" in raw_date:
                        clean_date = raw_date.split("–")[0].strip()
                    elif "-" in raw_date:
                        clean_date = raw_date.split("-")[0].strip()
                    else:
                        clean_date = raw_date
                        
                    dates.append(pd.to_datetime(clean_date, errors='coerce'))

                # Handle Values (interest score 0-100)
                try:
                    raw_value = point["values"][0]["value"]
                    # Google Trends uses "<1" for very low interest
                    if str(raw_value).strip() == "<1":
                        values.append(0)
                    else:
                        values.append(int(raw_value))
                except (KeyError, ValueError, TypeError, IndexError):
                    values.append(0)

            # Create DataFrame
            df = pd.DataFrame({keyword: values}, index=dates)
            
            # Clean up: Drop rows with invalid dates (NaT)
            df = df.dropna()
            
            # Sort chronologically (critical for line charts)
            df = df.sort_index()
            
            # Remove duplicates (keep last occurrence)
            df = df[~df.index.duplicated(keep='last')]
            
            return df
            
        else:
            print(f"No timeline data found for '{keyword}'")
            return pd.DataFrame()
            
    except Exception as e:
        print(f"SerpApi Graph Error in get_interest_over_time: {e}")
        return pd.DataFrame()

@rate_limit(calls_per_minute=8)
def fetch_market_prices(keyword):
    """
    Scrapes Google Shopping via SerpApi to find competitor pricing.
    
    Returns: Dict with {avg_price, min_price, max_price, competitor_count}
    or None if no data found
    """
    if not API_KEY:
        print("ERROR: Cannot fetch prices without API key.")
        return None

    params = {
        "engine": "google_shopping",
        "q": keyword,
        "api_key": API_KEY,
        "num": 20,  # Scan top 20 competitors
        "gl": "us"  # Country (us = United States)
    }

    try:
        search = GoogleSearch(params)
        results = search.get_dict()
        
        if "shopping_results" in results:
            items = results["shopping_results"]
            prices = []
            
            for item in items:
                # Extract numeric price (e.g., "$24.99" -> 24.99)
                if "price" in item:
                    # Remove currency symbols, commas, and extra text
                    raw_price = str(item["price"])
                    
                    # Handle different formats: "$24.99", "24.99", "$24.99 delivered"
                    # Remove common currency symbols
                    raw_price = raw_price.replace("$", "").replace("€", "").replace("£", "")
                    raw_price = raw_price.replace(",", "").strip()
                    
                    # Take first number if there are multiple (e.g., "24.99 delivered")
                    if " " in raw_price:
                        raw_price = raw_price.split(" ")[0]
                    
                    try:
                        price_float = float(raw_price)
                        # Sanity check: ignore unrealistic prices
                        if 0.01 <= price_float <= 100000:
                            prices.append(price_float)
                    except (ValueError, TypeError):
                        continue
            
            if prices:
                return {
                    "avg_price": round(sum(prices) / len(prices), 2),
                    "min_price": round(min(prices), 2),
                    "max_price": round(max(prices), 2),
                    "competitor_count": len(prices)
                }
            else:
                print(f"No valid prices found for '{keyword}'")
                return None
        else:
            print(f"No shopping results found for '{keyword}'")
            return None
            
    except Exception as e:
        print(f"Shopping Engine Error in fetch_market_prices: {e}")
        return None

# --- ADVANCED FEATURES ---

@rate_limit(calls_per_minute=8)
def get_regional_interest(keyword, regions=None):
    """
    Fetches interest by region (which states/countries are searching most).
    Useful for geo-targeted marketing.
    
    Args:
        keyword: Search term
        regions: List of region codes (e.g., ['US', 'GB', 'CA']) or None for all
    
    Returns: DataFrame with columns ['Region', 'Interest Score']
    """
    if not API_KEY:
        return pd.DataFrame()
    
    params = {
        "engine": "google_trends",
        "q": keyword,
        "data_type": "GEO_MAP",
        "api_key": API_KEY
    }
    
    try:
        search = GoogleSearch(params)
        results = search.get_dict()
        
        if "interest_by_region" in results:
            region_data = []
            for region in results["interest_by_region"]:
                region_data.append({
                    "Region": region.get("location", "Unknown"),
                    "Interest Score": region.get("value", 0)
                })
            
            df = pd.DataFrame(region_data)
            return df.head(10)
        else:
            return pd.DataFrame()
            
    except Exception as e:
        print(f"Regional Interest Error: {e}")
        return pd.DataFrame()

@rate_limit(calls_per_minute=8)
def get_top_queries(keyword):
    """
    Gets the TOP (not rising) related queries.
    These are steady, high-volume searches.
    
    Returns: DataFrame with columns ['Query', 'Score']
    """
    if not API_KEY:
        return pd.DataFrame()
    
    params = {
        "engine": "google_trends",
        "q": keyword,
        "data_type": "RELATED_QUERIES",
        "api_key": API_KEY
    }
    
    try:
        search = GoogleSearch(params)
        results = search.get_dict()
        
        if "related_queries" in results and "top" in results["related_queries"]:
            top_items = results["related_queries"]["top"]
            
            clean_data = []
            for item in top_items:
                clean_data.append({
                    "Query": item.get("query", "Unknown"),
                    "Score": item.get("value", 0)
                })
            
            df = pd.DataFrame(clean_data)
            return df.head(10)
        else:
            return pd.DataFrame()
            
    except Exception as e:
        print(f"Top Queries Error: {e}")
        return pd.DataFrame()

def calculate_trend_velocity(keyword, lookback_days=30):
    """
    Calculates how fast interest is growing.
    
    Returns: Dict with {velocity, trend_direction, acceleration}
    """
    df = get_interest_over_time(keyword)
    
    if df.empty or len(df) < 7:
        return {
            "velocity": 0,
            "trend_direction": "insufficient_data",
            "acceleration": 0
        }
    
    # Get recent vs old interest
    recent_avg = df.tail(7)[keyword].mean()
    old_avg = df.head(7)[keyword].mean()
    
    # Calculate velocity (% change)
    if old_avg > 0:
        velocity = ((recent_avg - old_avg) / old_avg) * 100
    else:
        velocity = 0
    
    # Determine direction
    if velocity > 10:
        direction = "rising"
    elif velocity < -10:
        direction = "falling"
    else:
        direction = "stable"
    
    # Calculate acceleration (is velocity increasing?)
    mid_avg = df[7:14][keyword].mean() if len(df) >= 14 else recent_avg
    if mid_avg > 0:
        acceleration = ((recent_avg - mid_avg) / mid_avg) * 100
    else:
        acceleration = 0
    
    return {
        "velocity": round(velocity, 2),
        "trend_direction": direction,
        "acceleration": round(acceleration, 2)
    }

# --- UTILITY FUNCTIONS ---

def validate_api_key():
    """
    Tests if the API key works by making a simple request.
    
    Returns: (bool, str) - (is_valid, message)
    """
    if not API_KEY:
        return False, "No API key found in .env file"
    
    params = {
        "engine": "google_trends",
        "q": "test",
        "data_type": "TIMESERIES",
        "api_key": API_KEY
    }
    
    try:
        search = GoogleSearch(params)
        results = search.get_dict()
        
        if "error" in results:
            return False, f"API Error: {results['error']}"
        else:
            return True, "API key is valid!"
            
    except Exception as e:
        return False, f"Connection Error: {str(e)}"

def get_competitor_products(keyword, min_price=None, max_price=None):
    """
    Gets detailed product information from Google Shopping.
    Useful for competitive analysis.
    
    Returns: List of dicts with product details
    """
    if not API_KEY:
        return []
    
    params = {
        "engine": "google_shopping",
        "q": keyword,
        "api_key": API_KEY,
        "num": 30
    }
    
    if min_price:
        params["min_price"] = min_price
    if max_price:
        params["max_price"] = max_price
    
    try:
        search = GoogleSearch(params)
        results = search.get_dict()
        
        if "shopping_results" in results:
            products = []
            for item in results["shopping_results"]:
                # Extract price
                raw_price = str(item.get("price", "0")).replace("$", "").replace(",", "")
                try:
                    price = float(raw_price.split(" ")[0])
                except:
                    price = 0
                
                products.append({
                    "title": item.get("title", "Unknown"),
                    "price": price,
                    "source": item.get("source", "Unknown"),
                    "rating": item.get("rating", 0),
                    "reviews": item.get("reviews", 0),
                    "link": item.get("link", "")
                })
            
            return products
        else:
            return []
            
    except Exception as e:
        print(f"Competitor Products Error: {e}")
        return []

# --- BATCH PROCESSING ---

def analyze_multiple_keywords(keywords, include_prices=False):
    """
    Analyzes multiple keywords in one go.
    Useful for comparing multiple niches.
    
    Args:
        keywords: List of keywords to analyze
        include_prices: Whether to fetch pricing data (slower)
    
    Returns: Dict mapping keyword -> analysis results
    """
    results = {}
    
    for keyword in keywords:
        print(f"Analyzing: {keyword}")
        
        analysis = {
            "related_trends": get_related_queries(keyword),
            "velocity": calculate_trend_velocity(keyword)
        }
        
        if include_prices:
            analysis["pricing"] = fetch_market_prices(keyword)
        
        results[keyword] = analysis
        
        # Small delay between keywords to be polite to API
        time.sleep(2)
    
    return results

# --- DIAGNOSTICS ---

if __name__ == "__main__":
    print("=" * 50)
    print("Google Trends Engine - Diagnostic Test")
    print("=" * 50)
    
    # Test 1: API Key
    is_valid, message = validate_api_key()
    print(f"\n1. API Key: {message}")
    
    if is_valid:
        # Test 2: Related Queries
        print("\n2. Testing Related Queries...")
        df = get_related_queries("AI")
        if not df.empty:
            print(f"✓ Found {len(df)} rising trends")
            print(df.head(3))
        else:
            print("✗ No data returned")
        
        # Test 3: Interest Over Time
        print("\n3. Testing Interest Over Time...")
        df = get_interest_over_time("AI")
        if not df.empty:
            print(f"✓ Found {len(df)} data points")
            print(f"   Date range: {df.index[0]} to {df.index[-1]}")
        else:
            print("✗ No data returned")
        
        # Test 4: Pricing
        print("\n4. Testing Price Scraping...")
        prices = fetch_market_prices("iPhone 15")
        if prices:
            print(f"✓ Found pricing data")
            print(f"   Average: ${prices['avg_price']}")
            print(f"   Range: ${prices['min_price']} - ${prices['max_price']}")
        else:
            print("✗ No pricing data")
    
    print("\n" + "=" * 50)
    print("Diagnostic Complete")
    print("=" * 50)