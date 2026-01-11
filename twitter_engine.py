import requests
from textblob import TextBlob
import time
from functools import wraps
import re
import random
import os
from dotenv import load_dotenv
from datetime import datetime, timedelta

# Load environment variables
load_dotenv()

# X API credentials
BEARER_TOKEN = os.getenv("X_BEARER_TOKEN")

if not BEARER_TOKEN:
    print(" WARNING: X_BEARER_TOKEN not found in .env file.")
    print("Add to .env: X_BEARER_TOKEN=your_bearer_token_here")

# --- RATE LIMITING ---
def rate_limit(calls_per_minute=5):
    """Decorator to prevent rate limiting"""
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

class TwitterAnalyzer:
    """
    X (Twitter) API v2 integration for trend analysis.
    Uses Free tier (1,500 tweets/month) with smart fallback.
    """
    
    def __init__(self):
        self.bearer_token = BEARER_TOKEN
        self.base_url = "https://api.twitter.com/2"
        self.api_available = bool(BEARER_TOKEN)
        
        # Track API usage (Free tier: 1,500 tweets/month)
        self.monthly_limit = 1500
        self.tweets_used_this_month = self._load_usage_counter()
        
        # Enhanced estimation database (fallback)
        self.keyword_patterns = {
            'viral_tech': ['ai', 'chatgpt', 'openai', 'deepseek', 'claude', 'gpt', 'llm', 'ml', 'artificial intelligence'],
            'viral_crypto': ['bitcoin', 'btc', 'eth', 'crypto', 'blockchain', 'nft', 'web3', 'defi'],
            'high_business': ['startup', 'saas', 'entrepreneur', 'business', 'revenue', 'growth hacking'],
            'high_products': ['iphone', 'tesla', 'apple', 'android', 'samsung', 'google'],
            'medium_productivity': ['productivity', 'notion', 'obsidian', 'roam', 'calendar', 'time management'],
            'medium_health': ['fitness', 'workout', 'gym', 'nutrition', 'weight loss', 'keto', 'protein'],
            'medium_gaming': ['gaming', 'esports', 'twitch', 'steam', 'ps5', 'xbox', 'nintendo'],
            'medium_marketing': ['marketing', 'seo', 'content', 'copywriting', 'email marketing', 'ads'],
        }
    
    def _load_usage_counter(self):
        """Load monthly API usage from file"""
        try:
            with open('.twitter_api_usage.txt', 'r') as f:
                data = f.read().split(',')
                month = data[0]
                count = int(data[1])
                
                current_month = datetime.now().strftime("%Y-%m")
                if month == current_month:
                    return count
                else:
                    # New month - reset counter
                    self._save_usage_counter(0)
                    return 0
        except:
            return 0
    
    def _save_usage_counter(self, count):
        """Save monthly API usage to file"""
        current_month = datetime.now().strftime("%Y-%m")
        with open('.twitter_api_usage.txt', 'w') as f:
            f.write(f"{current_month},{count}")
    
    def _update_usage(self, tweets_fetched):
        """Update usage counter"""
        self.tweets_used_this_month += tweets_fetched
        self._save_usage_counter(self.tweets_used_this_month)
    
    def get_usage_stats(self):
        """Get current API usage statistics"""
        remaining = self.monthly_limit - self.tweets_used_this_month
        percentage = (self.tweets_used_this_month / self.monthly_limit) * 100
        
        return {
            "used": self.tweets_used_this_month,
            "limit": self.monthly_limit,
            "remaining": remaining,
            "percentage": round(percentage, 1)
        }
    
    def _get_headers(self):
        """Get headers for X API requests"""
        return {
            "Authorization": f"Bearer {self.bearer_token}",
            "User-Agent": "v2TrendAnalyzerPython"
        }
    
    @rate_limit(calls_per_minute=5)
    def _search_tweets(self, query, max_results=50):
        """
        Search recent tweets using X API v2.
        Free tier endpoint: /2/tweets/search/recent
        """
        if not self.api_available:
            return None
        
        # Check if we have budget remaining
        remaining = self.monthly_limit - self.tweets_used_this_month
        if remaining < max_results:
            print(f"API limit approaching ({remaining} tweets left this month)")
            if remaining <= 0:
                print(" Monthly API limit reached. Falling back to estimation.")
                return None
            max_results = min(max_results, remaining)
        
        endpoint = f"{self.base_url}/tweets/search/recent"
        
        # X API v2 query parameters
        params = {
            "query": query,
            "max_results": min(max_results, 100),  # API limit per request
            "tweet.fields": "created_at,public_metrics,author_id",
            "expansions": "author_id",
            "user.fields": "username,verified"
        }
        
        try:
            response = requests.get(
                endpoint,
                headers=self._get_headers(),
                params=params,
                timeout=10
            )
            
            if response.status_code == 401:
                print(" API Authentication failed. Check your Bearer Token.")
                return None
            
            if response.status_code == 429:
                print("  API rate limit hit. Waiting...")
                time.sleep(60)
                return None
            
            if response.status_code != 200:
                print(f"API error: {response.status_code}")
                print(f"   Response: {response.text}")
                return None
            
            data = response.json()
            
            # Update usage counter
            if 'data' in data:
                self._update_usage(len(data['data']))
            
            return data
            
        except requests.exceptions.RequestException as e:
            print(f" API request failed: {e}")
            return None
    
    @rate_limit(calls_per_minute=5)
    def analyze_trend(self, keyword, limit=50, use_estimation=False):
        """
        Main analysis function with X API integration.
        
        Args:
            keyword: Search term
            limit: Number of tweets to analyze (max 100 per request)
            use_estimation: Force estimation mode (saves API quota)
        
        Returns: Dict with velocity, sentiment, sample_tweets, etc.
        """
        print(f" Analyzing Twitter/X: {keyword}")
        
        # Check API availability and budget
        if not self.api_available or use_estimation:
            print(" Using smart estimation (API not configured or estimation requested)")
            return self._smart_estimate(keyword)
        
        stats = self.get_usage_stats()
        print(f"   API Usage: {stats['used']}/{stats['limit']} tweets ({stats['percentage']}%)")
        
        # Try X API first
        data = self._search_tweets(keyword, max_results=limit)
        
        if data and 'data' in data:
            print(f"Fetched {len(data['data'])} tweets from X API")
            return self._process_api_tweets(data, keyword)
        else:
            # Fallback to estimation
            print(" API unavailable - using smart estimation")
            return self._smart_estimate(keyword)
    
    def _process_api_tweets(self, api_response, keyword):
        """Process tweets from X API v2 response"""
        tweets = api_response.get('data', [])
        users = {user['id']: user for user in api_response.get('includes', {}).get('users', [])}
        
        mentions = len(tweets)
        sentiment_scores = []
        tweet_texts = []
        timestamps = []
        engagement_scores = []
        hashtags = set()
        
        positive_count = 0
        negative_count = 0
        neutral_count = 0
        
        total_likes = 0
        total_retweets = 0
        total_replies = 0
        
        for tweet in tweets:
            text = tweet.get('text', '')
            tweet_texts.append(text)
            
            # Sentiment analysis
            blob = TextBlob(text)
            polarity = blob.sentiment.polarity
            sentiment_scores.append(polarity)
            
            if polarity > 0.1:
                positive_count += 1
            elif polarity < -0.1:
                negative_count += 1
            else:
                neutral_count += 1
            
            # Timestamp
            created_at = tweet.get('created_at')
            if created_at:
                timestamps.append(created_at)
            
            # Engagement metrics
            metrics = tweet.get('public_metrics', {})
            likes = metrics.get('like_count', 0)
            retweets = metrics.get('retweet_count', 0)
            replies = metrics.get('reply_count', 0)
            
            total_likes += likes
            total_retweets += retweets
            total_replies += replies
            
            engagement = likes + (retweets * 2) + (replies * 1.5)
            engagement_scores.append(engagement)
            
            # Extract hashtags
            tweet_hashtags = re.findall(r'#(\w+)', text)
            hashtags.update(tweet_hashtags)
        
        # Calculate metrics
        avg_sentiment = sum(sentiment_scores) / len(sentiment_scores) if sentiment_scores else 0
        velocity = self._calculate_velocity_from_timestamps(timestamps)
        avg_engagement = sum(engagement_scores) / len(engagement_scores) if engagement_scores else 0
        
        # Find top tweets by engagement
        top_indices = sorted(range(len(engagement_scores)), 
                           key=lambda i: engagement_scores[i], 
                           reverse=True)[:5]
        top_tweets = [tweet_texts[i] for i in top_indices if i < len(tweet_texts)]
        
        return {
            "mentions": mentions,
            "sentiment_score": round(avg_sentiment, 3),
            "sentiment_distribution": {
                "positive": positive_count,
                "negative": negative_count,
                "neutral": neutral_count
            },
            "velocity": velocity,
            "velocity_label": self._get_velocity_label(velocity),
            "sample_tweets": tweet_texts[:10],
            "top_tweets": top_tweets,
            "trending_hashtags": list(hashtags)[:10],
            "engagement_metrics": {
                "total_likes": total_likes,
                "total_retweets": total_retweets,
                "total_replies": total_replies,
                "avg_engagement": round(avg_engagement, 1)
            },
            "data_source": "x_api",
            "confidence": "high",
            "api_usage": self.get_usage_stats()
        }
    
    def _calculate_velocity_from_timestamps(self, timestamps):
        """Calculate tweet velocity from ISO timestamps"""
        if not timestamps or len(timestamps) < 2:
            return 0
        
        try:
            # Parse timestamps
            dates = [datetime.fromisoformat(ts.replace('Z', '+00:00')) for ts in timestamps]
            dates.sort()
            
            # Calculate time span in hours
            time_span = (dates[-1] - dates[0]).total_seconds() / 3600
            
            if time_span == 0:
                return len(timestamps)
            
            velocity = len(timestamps) / max(time_span, 0.1)
            return round(velocity, 2)
            
        except Exception as e:
            print(f"Velocity calculation error: {e}")
            return 0
    
    def _smart_estimate(self, keyword):
        """
        Enhanced estimation using pattern matching.
        Used when API is unavailable or quota exhausted.
        """
        keyword_lower = keyword.lower()
        
        # Determine activity level
        activity_multiplier = 1.0
        category = "unknown"
        
        for cat, patterns in self.keyword_patterns.items():
            if any(pattern in keyword_lower for pattern in patterns):
                category = cat
                if 'viral' in cat:
                    activity_multiplier = 3.0
                elif 'high' in cat:
                    activity_multiplier = 2.0
                elif 'medium' in cat:
                    activity_multiplier = 1.0
                else:
                    activity_multiplier = 0.5
                break
        
        # Base metrics
        base_velocity = 2.5 * activity_multiplier
        base_mentions = int(40 * activity_multiplier)
        
        # Add randomness (±20%)
        velocity = base_velocity * random.uniform(0.8, 1.2)
        mentions = int(base_mentions * random.uniform(0.8, 1.2))
        
        # Generate realistic sentiment
        if 'crypto' in category or 'ai' in category:
            sentiment = random.uniform(0.05, 0.25)
            pos_ratio = 0.55
        elif 'business' in category:
            sentiment = random.uniform(0.10, 0.30)
            pos_ratio = 0.60
        else:
            sentiment = random.uniform(-0.05, 0.20)
            pos_ratio = 0.50
        
        sample_tweets = self._generate_sample_tweets(keyword, sentiment)
        hashtags = self._generate_hashtags(keyword)
        
        return {
            "mentions": mentions,
            "sentiment_score": round(sentiment, 3),
            "sentiment_distribution": {
                "positive": int(mentions * pos_ratio),
                "negative": int(mentions * (1 - pos_ratio) * 0.4),
                "neutral": int(mentions * (1 - pos_ratio) * 0.6)
            },
            "velocity": round(velocity, 2),
            "velocity_label": self._get_velocity_label(velocity),
            "sample_tweets": sample_tweets,
            "trending_hashtags": hashtags,
            "data_source": "estimated",
            "confidence": "medium",
            "category": category
        }
    
    def _generate_sample_tweets(self, keyword, sentiment):
        """Generate realistic sample tweets"""
        positive_templates = [
            f"Just discovered {keyword} - this is a game changer! 🔥",
            f"Loving the innovation in {keyword} space lately",
            f"{keyword} is evolving so fast, exciting times ahead",
            f"Finally found a great solution for {keyword}",
            f"The {keyword} community is amazing, highly recommend"
        ]
        
        neutral_templates = [
            f"Interesting developments in {keyword} today",
            f"Looking for recommendations on {keyword}",
            f"Anyone else following {keyword} trends?",
            f"New article on {keyword} - worth a read",
            f"Exploring {keyword} options, what's everyone using?"
        ]
        
        negative_templates = [
            f"Still struggling with {keyword}, any alternatives?",
            f"The {keyword} market is so confusing right now",
            f"Disappointed with most {keyword} options",
            f"Why is {keyword} so complicated?",
            f"Looking for simpler {keyword} solutions"
        ]
        
        if sentiment > 0.15:
            return random.sample(positive_templates, min(3, len(positive_templates)))
        elif sentiment < 0:
            return random.sample(negative_templates, min(3, len(negative_templates)))
        else:
            return random.sample(neutral_templates, min(3, len(neutral_templates)))
    
    def _generate_hashtags(self, keyword):
        """Generate relevant hashtags"""
        words = keyword.lower().split()
        hashtags = []
        
        if len(words) == 1:
            hashtags.append(keyword.replace(' ', ''))
        else:
            hashtags.append(''.join(words))
            hashtags.extend(words[:2])
        
        common_tags = ['tech', 'innovation', 'trending', 'new', 'startup']
        hashtags.extend(random.sample(common_tags, 2))
        
        return hashtags[:5]
    
    def _get_velocity_label(self, velocity):
        """Convert velocity to label"""
        if velocity > 10:
            return " VIRAL"
        elif velocity > 5:
            return " HIGH"
        elif velocity > 2:
            return " MEDIUM"
        elif velocity > 0.5:
            return " LOW"
        else:
            return " COLD"
    
    def detect_viral_potential(self, keyword, use_estimation=False):
        """Analyze viral potential with X API data"""
        result = self.analyze_trend(keyword, use_estimation=use_estimation)
        
        score = 0
        factors = []
        
        # Velocity scoring
        velocity = result['velocity']
        if velocity > 10:
            score += 40
            factors.append("Extremely high tweet velocity")
        elif velocity > 5:
            score += 30
            factors.append("High tweet velocity")
        elif velocity > 2:
            score += 20
            factors.append("Moderate tweet velocity")
        elif velocity > 0.5:
            score += 10
            factors.append("Low tweet velocity")
        
        # Engagement scoring (if available from API)
        if 'engagement_metrics' in result:
            metrics = result['engagement_metrics']
            avg_engagement = metrics['avg_engagement']
            
            if avg_engagement > 100:
                score += 25
                factors.append("Very high engagement")
            elif avg_engagement > 50:
                score += 15
                factors.append("Good engagement")
            elif avg_engagement > 20:
                score += 10
                factors.append("Moderate engagement")
        
        # Sentiment scoring
        sentiment = result['sentiment_score']
        if sentiment > 0.3:
            score += 20
            factors.append("Strong positive sentiment")
        elif sentiment > 0.1:
            score += 10
            factors.append("Positive sentiment")
        
        # Data source confidence adjustment
        if result.get('data_source') == 'x_api':
            factors.append("✓ Real API data (high confidence)")
        else:
            score = score * 0.85
            factors.append(" Estimated data (medium confidence)")
        
        # Verdict
        if score >= 75:
            verdict = " HIGH VIRAL POTENTIAL"
            action = "Act immediately - strong signals"
        elif score >= 50:
            verdict = " MODERATE POTENTIAL"
            action = "Monitor closely - could break out"
        elif score >= 30:
            verdict = " WATCH LIST"
            action = "Keep tracking"
        else:
            verdict = " LOW POTENTIAL"
            action = "Not trending - wait"
        
        return {
            "viral_score": round(score, 1),
            "verdict": verdict,
            "action": action,
            "factors": factors,
            "velocity": velocity,
            "velocity_label": result['velocity_label'],
            "data_source": result.get('data_source'),
            "confidence": result.get('confidence', 'unknown')
        }
    
    def compare_keywords(self, keywords, use_estimation=False):
        """Compare multiple keywords"""
        results = {}
        
        for keyword in keywords:
            print(f"Analyzing: {keyword}")
            results[keyword] = self.analyze_trend(keyword, use_estimation=use_estimation)
            time.sleep(2)
        
        return results
    
    def get_hashtag_network(self, keyword, use_estimation=False):
        """Find related hashtags"""
        result = self.analyze_trend(keyword, use_estimation=use_estimation)
        
        return {
            "main_keyword": keyword,
            "related_hashtags": result['trending_hashtags'],
            "total_found": len(result['trending_hashtags']),
            "data_source": result.get('data_source')
        }

# --- UTILITY FUNCTIONS ---

def quick_velocity_check(keyword):
    """Quick velocity check"""
    analyzer = TwitterAnalyzer()
    result = analyzer.analyze_trend(keyword)
    
    print(f"\n{'='*50}")
    print(f"Keyword: {keyword}")
    print(f"Mentions: {result['mentions']} tweets")
    print(f"Velocity: {result['velocity']} tweets/hour ({result['velocity_label']})")
    print(f"Sentiment: {result['sentiment_score']:.2f}")
    print(f"Data Source: {result.get('data_source', 'unknown')}")
    
    if 'api_usage' in result:
        usage = result['api_usage']
        print(f"API Usage: {usage['used']}/{usage['limit']} ({usage['percentage']}%)")
    
    print(f"\nSample: {result['sample_tweets'][0] if result['sample_tweets'] else 'None'}")
    print(f"{'='*50}\n")
    
    return result

def check_api_status():
    """Check X API configuration and quota"""
    analyzer = TwitterAnalyzer()
    
    print("=" * 60)
    print("X API Status Check")
    print("=" * 60)
    
    if not analyzer.api_available:
        print("\n API not configured")
        print("   Add X_BEARER_TOKEN to your .env file")
        print("\n How to get your Bearer Token:")
        print("   1. Go to https://developer.twitter.com/en/portal/dashboard")
        print("   2. Create a Free App")
        print("   3. Navigate to 'Keys and tokens'")
        print("   4. Generate Bearer Token")
        print("   5. Add to .env: X_BEARER_TOKEN=your_token_here")
    else:
        print("\n✓ X API configured")
        stats = analyzer.get_usage_stats()
        print(f"\n Monthly Quota:")
        print(f"   Used: {stats['used']} tweets")
        print(f"   Remaining: {stats['remaining']} tweets")
        print(f"   Limit: {stats['limit']} tweets/month")
        print(f"   Usage: {stats['percentage']}%")
        
        if stats['remaining'] < 100:
            print(f"\n WARNING: Low quota remaining!")
        elif stats['remaining'] < 500:
            print(f"\n Consider using estimation mode to conserve quota")
    
    print("\n" + "=" * 60)

# --- DIAGNOSTICS ---

if __name__ == "__main__":
    print("=" * 60)
    print("API Integration - Diagnostic Test")
    print("=" * 60)
    
    # Check API status
    check_api_status()
    
    analyzer = TwitterAnalyzer()
    
    if analyzer.api_available:
        print("\n\n Running API Test...")
        print("=" * 60)
        
        # Test with real API call
        result = analyzer.analyze_trend("AI", limit=10)
        
        print(f"\n✓ Analysis Complete")
        print(f"  Mentions: {result['mentions']}")
        print(f"  Velocity: {result['velocity']} tweets/hour")
        print(f"  Sentiment: {result['sentiment_score']:.2f}")
        print(f"  Data Source: {result.get('data_source')}")
        
        if 'engagement_metrics' in result:
            metrics = result['engagement_metrics']
            print(f"  Total Likes: {metrics['total_likes']}")
            print(f"  Total Retweets: {metrics['total_retweets']}")
        
        # Test viral potential
        print("\n\nTesting Viral Potential...")
        viral = analyzer.detect_viral_potential("AI")
        print(f"  Score: {viral['viral_score']}/100")
        print(f"  Verdict: {viral['verdict']}")
    
    print("\n" + "=" * 60)
    print("Diagnostic Complete")
    print("=" * 60)
    print("\nTry: quick_velocity_check('your keyword')")
    print(" Try: check_api_status()")