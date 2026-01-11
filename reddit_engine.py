import requests
from textblob import TextBlob
import time
from functools import wraps
import re
from datetime import datetime, timedelta
import json
import random

# --- RATE LIMITING ---
def rate_limit(calls_per_minute=4):
    """
    Decorator to prevent Reddit rate limiting.
    Reddit is strict - reduced to 4 calls/min for safety.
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

class RedditAnalyzer:
    """
    Enhanced Reddit sentiment and trend analysis engine.
    Uses Reddit's JSON API with improved anti-detection.
    """
    
    def __init__(self):
        # Rotate through realistic User-Agents
        self.user_agents = [
            'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
            'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
            'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
            'Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:121.0) Gecko/20100101 Firefox/121.0',
            'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.1 Safari/605.1.15'
        ]
        
        self.session = requests.Session()
        self._update_headers()
    
    def _update_headers(self):
        """Update headers with random User-Agent to avoid detection"""
        self.session.headers.update({
            'User-Agent': random.choice(self.user_agents),
            'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8',
            'Accept-Language': 'en-US,en;q=0.9',
            'Accept-Encoding': 'gzip, deflate',
            'DNT': '1',
            'Connection': 'keep-alive',
            'Upgrade-Insecure-Requests': '1',
            'Sec-Fetch-Dest': 'document',
            'Sec-Fetch-Mode': 'navigate',
            'Sec-Fetch-Site': 'none',
            'Cache-Control': 'max-age=0'
        })
    
    @rate_limit(calls_per_minute=4)
    def analyze_trend(self, keyword, limit=50, time_filter='month'):
        """
        Main analysis function - searches Reddit and returns sentiment data.
        
        Args:
            keyword: Search term
            limit: Number of posts to analyze (max 100)
            time_filter: 'hour', 'day', 'week', 'month', 'year', 'all'
        
        Returns: Dict with mentions, sentiment_score, recent_posts, etc.
        """
        print(f"Searching Reddit for: {keyword}")
        
        # Update headers before each request
        self._update_headers()
        
        # Use old.reddit.com which is more permissive
        url = f"https://old.reddit.com/search.json"
        params = {
            'q': keyword,
            'sort': 'relevance',
            't': time_filter,
            'limit': min(limit, 100),
            'raw_json': 1
        }
        
        try:
            # Add random delay to appear more human
            time.sleep(random.uniform(1, 3))
            
            response = self.session.get(url, params=params, timeout=15)
            
            # Handle rate limiting
            if response.status_code == 429:
                print(" Reddit rate limit hit. Waiting 60 seconds...")
                time.sleep(60)
                self._update_headers()
                response = self.session.get(url, params=params, timeout=15)
            
            # Handle 403 by trying alternative approach
            if response.status_code == 403:
                print(" Reddit blocked request. Trying alternative method...")
                return self._fallback_scrape(keyword, time_filter)
            
            if response.status_code != 200:
                print(f" Reddit returned status code: {response.status_code}")
                return self._empty_result()
            
            data = response.json()
            
            # Check if we got results
            if 'data' not in data or 'children' not in data['data']:
                print(" No posts found for this keyword")
                return self._empty_result()
            
            posts = data['data']['children']
            
            if len(posts) == 0:
                print(" No posts found for this keyword")
                return self._empty_result()
            
            # Process posts
            return self._process_posts(posts, keyword)
            
        except requests.exceptions.Timeout:
            print(" Reddit request timed out")
            return self._empty_result()
        except requests.exceptions.ConnectionError:
            print(" Could not connect to Reddit")
            return self._empty_result()
        except Exception as e:
            print(f" Unexpected error: {e}")
            return self._empty_result()
    
    def _fallback_scrape(self, keyword, time_filter):
        """
        Fallback method: Search specific subreddits instead of site-wide
        """
        popular_subreddits = ['technology', 'gadgets', 'products', 'BuyItForLife', 'shutupandtakemymoney']
        
        all_posts = []
        
        for subreddit in popular_subreddits[:3]:  # Try top 3 subreddits
            try:
                url = f"https://old.reddit.com/r/{subreddit}/search.json"
                params = {
                    'q': keyword,
                    'restrict_sr': 'on',
                    'sort': 'relevance',
                    't': time_filter,
                    'limit': 25,
                    'raw_json': 1
                }
                
                self._update_headers()
                time.sleep(random.uniform(2, 4))
                
                response = self.session.get(url, params=params, timeout=15)
                
                if response.status_code == 200:
                    data = response.json()
                    if 'data' in data and 'children' in data['data']:
                        all_posts.extend(data['data']['children'])
                
            except Exception as e:
                continue
        
        if all_posts:
            print(f"✓ Found {len(all_posts)} posts via fallback method")
            return self._process_posts(all_posts, keyword)
        else:
            return self._empty_result()
    
    def _process_posts(self, posts, keyword):
        """
        Processes raw Reddit posts and calculates metrics.
        """
        mentions = len(posts)
        sentiment_scores = []
        titles = []
        upvotes = []
        comments_counts = []
        subreddits = []
        urls = []
        
        # Sentiment categories
        positive_count = 0
        negative_count = 0
        neutral_count = 0
        
        for post in posts:
            post_data = post['data']
            
            # Extract data
            title = post_data.get('title', '')
            selftext = post_data.get('selftext', '')
            upvote_count = post_data.get('ups', 0)
            comment_count = post_data.get('num_comments', 0)
            subreddit = post_data.get('subreddit', 'unknown')
            permalink = f"https://reddit.com{post_data.get('permalink', '')}"
            
            # Combine title and body for sentiment
            full_text = f"{title} {selftext}"
            
            # Sentiment analysis
            blob = TextBlob(full_text)
            polarity = blob.sentiment.polarity
            sentiment_scores.append(polarity)
            
            # Categorize sentiment
            if polarity > 0.1:
                positive_count += 1
            elif polarity < -0.1:
                negative_count += 1
            else:
                neutral_count += 1
            
            # Store data
            titles.append(title)
            upvotes.append(upvote_count)
            comments_counts.append(comment_count)
            subreddits.append(subreddit)
            urls.append(permalink)
        
        # Calculate metrics
        avg_sentiment = sum(sentiment_scores) / len(sentiment_scores) if sentiment_scores else 0
        total_upvotes = sum(upvotes)
        total_comments = sum(comments_counts)
        avg_engagement = (total_upvotes + total_comments) / len(posts) if posts else 0
        
        # Find top subreddits
        subreddit_counts = {}
        for sub in subreddits:
            subreddit_counts[sub] = subreddit_counts.get(sub, 0) + 1
        top_subreddits = sorted(subreddit_counts.items(), key=lambda x: x[1], reverse=True)[:5]
        
        # Identify pain points (negative posts)
        pain_points = []
        for i, score in enumerate(sentiment_scores):
            if score < -0.2 and i < len(titles):
                pain_points.append(titles[i])
        
        # Get most engaging posts
        engagement_scores = [u + c for u, c in zip(upvotes, comments_counts)]
        top_indices = sorted(range(len(engagement_scores)), key=lambda i: engagement_scores[i], reverse=True)[:5]
        top_posts = [titles[i] for i in top_indices if i < len(titles)]
        
        return {
            "mentions": mentions,
            "sentiment_score": round(avg_sentiment, 3),
            "sentiment_distribution": {
                "positive": positive_count,
                "negative": negative_count,
                "neutral": neutral_count
            },
            "recent_posts": titles[:10],
            "top_posts": top_posts,
            "pain_points": pain_points[:5],
            "total_upvotes": total_upvotes,
            "total_comments": total_comments,
            "avg_engagement": round(avg_engagement, 1),
            "top_subreddits": top_subreddits,
            "post_urls": urls[:10]
        }
    
    def _empty_result(self):
        """Returns empty result structure when no data available."""
        return {
            "mentions": 0,
            "sentiment_score": 0,
            "sentiment_distribution": {"positive": 0, "negative": 0, "neutral": 0},
            "recent_posts": ["No discussions found. Try a different keyword or check back later."],
            "top_posts": [],
            "pain_points": [],
            "total_upvotes": 0,
            "total_comments": 0,
            "avg_engagement": 0,
            "top_subreddits": [],
            "post_urls": []
        }
    
    @rate_limit(calls_per_minute=4)
    def get_subreddit_sentiment(self, subreddit, keyword=None, limit=50):
        """
        Analyzes sentiment within a specific subreddit.
        Useful for niche community analysis.
        
        Args:
            subreddit: Subreddit name (e.g., 'technology')
            keyword: Optional keyword to filter posts
            limit: Number of posts to analyze
        
        Returns: Sentiment data specific to that subreddit
        """
        self._update_headers()
        
        if keyword:
            url = f"https://old.reddit.com/r/{subreddit}/search.json"
            params = {
                'q': keyword,
                'restrict_sr': 'on',
                'sort': 'relevance',
                'limit': limit,
                'raw_json': 1
            }
        else:
            url = f"https://old.reddit.com/r/{subreddit}/hot.json"
            params = {'limit': limit, 'raw_json': 1}
        
        try:
            time.sleep(random.uniform(1, 3))
            response = self.session.get(url, params=params, timeout=15)
            
            if response.status_code != 200:
                return self._empty_result()
            
            data = response.json()
            posts = data['data']['children']
            
            if len(posts) == 0:
                return self._empty_result()
            
            return self._process_posts(posts, keyword or subreddit)
            
        except Exception as e:
            print(f"Subreddit analysis error: {e}")
            return self._empty_result()
    
    def compare_keywords(self, keywords, time_filter='month'):
        """
        Compares sentiment across multiple keywords.
        
        Args:
            keywords: List of keywords to compare
            time_filter: Time range for comparison
        
        Returns: Dict mapping keyword -> sentiment data
        """
        results = {}
        
        for keyword in keywords:
            print(f"Analyzing: {keyword}")
            results[keyword] = self.analyze_trend(keyword, time_filter=time_filter)
            time.sleep(random.uniform(3, 6))  # Longer delays between keywords
        
        return results
    
    def get_trending_discussions(self, subreddit='all', limit=25):
        """
        Gets currently trending discussions from Reddit.
        
        Args:
            subreddit: Subreddit to check (default: 'all' for r/all)
            limit: Number of posts to fetch
        
        Returns: List of trending post titles
        """
        self._update_headers()
        url = f"https://old.reddit.com/r/{subreddit}/hot.json"
        params = {'limit': limit, 'raw_json': 1}
        
        try:
            time.sleep(random.uniform(1, 3))
            response = self.session.get(url, params=params, timeout=15)
            
            if response.status_code != 200:
                return []
            
            data = response.json()
            posts = data['data']['children']
            
            trending = []
            for post in posts:
                post_data = post['data']
                trending.append({
                    "title": post_data.get('title', ''),
                    "subreddit": post_data.get('subreddit', ''),
                    "upvotes": post_data.get('ups', 0),
                    "comments": post_data.get('num_comments', 0),
                    "url": f"https://reddit.com{post_data.get('permalink', '')}"
                })
            
            return trending
            
        except Exception as e:
            print(f"Trending discussions error: {e}")
            return []
    
    def extract_keywords_from_posts(self, keyword, min_frequency=2):
        """
        Extracts common words/phrases from posts about a keyword.
        Useful for discovering related trends.
        
        Args:
            keyword: Main search term
            min_frequency: Minimum times a word must appear
        
        Returns: List of (word, frequency) tuples
        """
        result = self.analyze_trend(keyword, limit=100)
        
        # Combine all post titles
        all_text = ' '.join(result['recent_posts']).lower()
        
        # Remove common words
        stop_words = {'the', 'a', 'an', 'and', 'or', 'but', 'in', 'on', 'at', 'to', 
                     'for', 'of', 'with', 'is', 'was', 'are', 'be', 'this', 'that'}
        
        # Extract words
        words = re.findall(r'\b[a-z]{3,}\b', all_text)
        
        # Count frequencies
        word_freq = {}
        for word in words:
            if word not in stop_words:
                word_freq[word] = word_freq.get(word, 0) + 1
        
        # Filter and sort
        common_words = [(w, f) for w, f in word_freq.items() if f >= min_frequency]
        common_words.sort(key=lambda x: x[1], reverse=True)
        
        return common_words[:20]
    
    def detect_controversy(self, keyword):
        """
        Detects if a topic is controversial based on sentiment distribution.
        
        Returns: Dict with controversy score and explanation
        """
        result = self.analyze_trend(keyword, limit=100)
        
        dist = result['sentiment_distribution']
        total = dist['positive'] + dist['negative'] + dist['neutral']
        
        if total == 0:
            return {
                "is_controversial": False,
                "score": 0,
                "explanation": "Insufficient data"
            }
        
        # Calculate controversy (high when positive and negative are both high)
        pos_ratio = dist['positive'] / total
        neg_ratio = dist['negative'] / total
        
        # Controversy score: high when opinions are divided
        controversy = min(pos_ratio, neg_ratio) * 2
        
        is_controversial = controversy > 0.3  # 30% threshold
        
        explanation = ""
        if is_controversial:
            explanation = f"Highly divided opinions: {dist['positive']} positive vs {dist['negative']} negative posts"
        else:
            if dist['positive'] > dist['negative'] * 2:
                explanation = "Mostly positive sentiment"
            elif dist['negative'] > dist['positive'] * 2:
                explanation = "Mostly negative sentiment"
            else:
                explanation = "Mixed but not controversial"
        
        return {
            "is_controversial": is_controversial,
            "score": round(controversy, 2),
            "explanation": explanation,
            "distribution": dist
        }

# --- UTILITY FUNCTIONS ---

def quick_sentiment_check(keyword):
    """
    Quick one-liner for testing.
    Usage: quick_sentiment_check("AI agents")
    """
    analyzer = RedditAnalyzer()
    result = analyzer.analyze_trend(keyword)
    
    print(f"\n{'='*50}")
    print(f"Keyword: {keyword}")
    print(f"Mentions: {result['mentions']}")
    print(f"Sentiment: {result['sentiment_score']} (-1=negative, +1=positive)")
    print(f"Engagement: {result['avg_engagement']} avg upvotes+comments")
    print(f"\nTop Post: {result['recent_posts'][0] if result['recent_posts'] else 'None'}")
    print(f"{'='*50}\n")
    
    return result

def find_product_gaps(keyword):
    """
    Identifies complaints/pain points = product opportunities.
    """
    analyzer = RedditAnalyzer()
    result = analyzer.analyze_trend(keyword, limit=100)
    
    print(f"\n Product Gap Analysis for: {keyword}")
    print(f"{'='*50}")
    
    if result['pain_points']:
        print("\n USER COMPLAINTS (Opportunity to solve):")
        for i, pain in enumerate(result['pain_points'], 1):
            print(f"  {i}. {pain}")
    else:
        print("\n No major complaints detected")
    
    print(f"\n Sentiment: {result['sentiment_score']:.2f}")
    print(f" Total Mentions: {result['mentions']}")
    print(f"{'='*50}\n")
    
    return result['pain_points']

# --- DIAGNOSTICS ---

if __name__ == "__main__":
    print("=" * 60)
    print("Reddit Sentiment Engine - Diagnostic Test")
    print("=" * 60)
    
    analyzer = RedditAnalyzer()
    
    # Test 1: Basic sentiment analysis
    print("\n1. Testing basic sentiment analysis...")
    test_keyword = "mechanical keyboard"  # Changed to more discussion-friendly term
    result = analyzer.analyze_trend(test_keyword, limit=25)
    
    if result['mentions'] > 0:
        print(f"✓ Found {result['mentions']} posts")
        print(f"  Sentiment: {result['sentiment_score']:.2f}")
        print(f"  Engagement: {result['avg_engagement']:.1f}")
        print(f"  Top subreddit: {result['top_subreddits'][0] if result['top_subreddits'] else 'N/A'}")
    else:
        print("✗ No data returned")
    
    # Test 2: Controversy detection
    print("\n2. Testing controversy detection...")
    controversy = analyzer.detect_controversy(test_keyword)
    print(f"  Controversial: {controversy['is_controversial']}")
    print(f"  Explanation: {controversy['explanation']}")
    
    # Test 3: Pain point extraction
    print("\n3. Testing pain point extraction...")
    if result['pain_points']:
        print(f"✓ Found {len(result['pain_points'])} pain points")
        print(f"  Example: {result['pain_points'][0][:80]}...")
    else:
        print("  No major complaints detected")
    
    print("\n" + "=" * 60)
    print("Diagnostic Complete")
    print("=" * 60)
    print("\n Try: quick_sentiment_check('your keyword here')")
    print(" Try: find_product_gaps('your product here')")