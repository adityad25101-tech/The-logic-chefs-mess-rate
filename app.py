from flask import Flask, request, redirect, render_template_string, jsonify
from flask_login import LoginManager, login_user, login_required, logout_user, current_user, UserMixin
from flask_mysqldb import MySQL
from werkzeug.security import generate_password_hash, check_password_hash
import datetime
from collections import defaultdict, Counter
import re

# AI Libraries
try:
    from textblob import TextBlob  # For sentiment analysis
except:
    print("Install textblob: pip install textblob")

app = Flask(__name__)
app.secret_key = "your_secret_key"

# MySQL config
app.config["MYSQL_HOST"] = "localhost"
app.config["MYSQL_USER"] = "root"
app.config["MYSQL_PASSWORD"] = "mysql"
app.config["MYSQL_DB"] = "mess_review"
mysql = MySQL(app)

# Login manager
login_manager = LoginManager()
login_manager.init_app(app)
login_manager.login_view = "welcome"

# User class
class User(UserMixin):
    def __init__(self, id, username, role):
        self.id = id
        self.username = username
        self.role = role

@login_manager.user_loader
def load_user(user_id):
    cur = mysql.connection.cursor()
    cur.execute("SELECT id, username, role FROM users WHERE id = %s", (user_id,))
    user = cur.fetchone()
    cur.close()
    if user:
        return User(user[0], user[1], user[2])
    return None

# ============================================
# 🤖 AI HELPER FUNCTIONS
# ============================================

def analyze_sentiment(text):
    """Analyze sentiment of review text using TextBlob"""
    try:
        blob = TextBlob(text)
        polarity = blob.sentiment.polarity  # -1 to 1
        
        if polarity > 0.3:
            return "positive", "😊", polarity
        elif polarity < -0.3:
            return "negative", "😞", polarity
        else:
            return "neutral", "😐", polarity
    except:
        return "neutral", "😐", 0

def get_user_preferences(username):
    """Get user's highly rated dishes for recommendations"""
    cur = mysql.connection.cursor()
    cur.execute("""
        SELECT dish, AVG(rating) as avg_rating 
        FROM reviews 
        WHERE username = %s 
        GROUP BY dish 
        HAVING avg_rating >= 4
    """, (username,))
    preferences = cur.fetchall()
    cur.close()
    return [dish[0] for dish in preferences]

def get_smart_recommendations(username):
    """AI-powered dish recommendations based on collaborative filtering"""
    user_prefs = get_user_preferences(username)
    
    if not user_prefs:
        # New user - recommend most popular dishes
        cur = mysql.connection.cursor()
        cur.execute("""
            SELECT dish, AVG(rating) as avg_rating, COUNT(*) as review_count
            FROM reviews 
            GROUP BY dish 
            HAVING avg_rating >= 4 AND review_count >= 3
            ORDER BY avg_rating DESC, review_count DESC
            LIMIT 5
        """)
        recommendations = cur.fetchall()
        cur.close()
        return [(dish[0], round(dish[1], 1), "Popular Choice") for dish in recommendations]
    
    # Find similar users who also liked the same dishes
    cur = mysql.connection.cursor()
    placeholders = ','.join(['%s'] * len(user_prefs))
    cur.execute(f"""
        SELECT DISTINCT username 
        FROM reviews 
        WHERE dish IN ({placeholders}) 
        AND rating >= 4 
        AND username != %s
        LIMIT 20
    """, tuple(user_prefs + [username]))
    similar_users = [row[0] for row in cur.fetchall()]
    
    if similar_users:
        # Get dishes liked by similar users
        placeholders = ','.join(['%s'] * len(similar_users))
        cur.execute(f"""
            SELECT dish, AVG(rating) as avg_rating, COUNT(*) as count
            FROM reviews 
            WHERE username IN ({placeholders}) 
            AND rating >= 4
            AND dish NOT IN ({','.join(['%s'] * len(user_prefs))})
            GROUP BY dish
            ORDER BY avg_rating DESC, count DESC
            LIMIT 5
        """, tuple(similar_users + user_prefs))
        recommendations = cur.fetchall()
        cur.close()
        return [(dish[0], round(dish[1], 1), "Based on Similar Tastes") for dish in recommendations]
    
    cur.close()
    return []

def get_dish_sentiment_summary(dish):
    """Get sentiment analysis summary for a specific dish"""
    cur = mysql.connection.cursor()
    cur.execute("SELECT comment FROM reviews WHERE dish = %s", (dish,))
    comments = cur.fetchall()
    cur.close()
    
    if not comments:
        return None
    
    sentiments = {"positive": 0, "negative": 0, "neutral": 0}
    total_polarity = 0
    
    for comment in comments:
        sentiment, _, polarity = analyze_sentiment(comment[0])
        sentiments[sentiment] += 1
        total_polarity += polarity
    
    total = len(comments)
    avg_polarity = total_polarity / total if total > 0 else 0
    
    return {
        "positive_percent": round((sentiments["positive"] / total) * 100, 1),
        "negative_percent": round((sentiments["negative"] / total) * 100, 1),
        "neutral_percent": round((sentiments["neutral"] / total) * 100, 1),
        "overall_sentiment": "positive" if avg_polarity > 0.1 else ("negative" if avg_polarity < -0.1 else "neutral"),
        "sentiment_score": round(avg_polarity, 2)
    }

def extract_keywords_from_reviews(dish):
    """Extract common keywords from reviews for a dish"""
    cur = mysql.connection.cursor()
    cur.execute("SELECT comment FROM reviews WHERE dish = %s", (dish,))
    comments = cur.fetchall()
    cur.close()
    
    if not comments:
        return []
    
    # Common food-related words to look for
    positive_words = ['delicious', 'tasty', 'amazing', 'excellent', 'perfect', 'fresh', 'good', 'great', 'love', 'best']
    negative_words = ['bad', 'poor', 'terrible', 'awful', 'cold', 'stale', 'worst', 'bland', 'oily', 'spicy']
    
    all_text = ' '.join([comment[0].lower() for comment in comments])
    
    found_keywords = []
    for word in positive_words + negative_words:
        if word in all_text:
            count = all_text.count(word)
            if count >= 2:
                found_keywords.append((word, count))
    
    found_keywords.sort(key=lambda x: x[1], reverse=True)
    return found_keywords[:5]

def get_menu_optimization_insights():
    """AI-powered menu optimization suggestions for admins"""
    cur = mysql.connection.cursor()
    
    # Get all dishes with stats
    cur.execute("""
        SELECT 
            dish,
            AVG(rating) as avg_rating,
            COUNT(*) as review_count,
            COUNT(DISTINCT username) as unique_reviewers
        FROM reviews 
        GROUP BY dish
        HAVING review_count >= 3
    """)
    dishes = cur.fetchall()
    
    # Get vote data
    cur.execute("""
        SELECT dish, COUNT(*) as vote_count
        FROM votes
        GROUP BY dish
    """)
    votes = {row[0]: row[1] for row in cur.fetchall()}
    cur.close()
    
    insights = {
        "top_performers": [],
        "needs_improvement": [],
        "underrated_gems": [],
        "remove_candidates": []
    }
    
    for dish_data in dishes:
        dish, avg_rating, review_count, unique_reviewers = dish_data
        vote_count = votes.get(dish, 0)
        
        # Top performers: High rating + High engagement
        if avg_rating >= 4.0 and review_count >= 5:
            insights["top_performers"].append({
                "dish": dish,
                "rating": round(avg_rating, 1),
                "reviews": review_count,
                "reason": "High satisfaction and engagement"
            })
        
        # Needs improvement: Low rating but good engagement
        elif avg_rating < 3.0 and review_count >= 5:
            insights["needs_improvement"].append({
                "dish": dish,
                "rating": round(avg_rating, 1),
                "reviews": review_count,
                "reason": "Popular but low satisfaction"
            })
        
        # Underrated gems: High rating but low votes
        elif avg_rating >= 4.0 and vote_count < 3:
            insights["underrated_gems"].append({
                "dish": dish,
                "rating": round(avg_rating, 1),
                "votes": vote_count,
                "reason": "High quality but needs promotion"
            })
        
        # Remove candidates: Low rating + Low engagement
        elif avg_rating < 2.5 and review_count >= 3:
            insights["remove_candidates"].append({
                "dish": dish,
                "rating": round(avg_rating, 1),
                "reviews": review_count,
                "reason": "Consistently poor performance"
            })
    
    # Sort each category
    insights["top_performers"].sort(key=lambda x: x["rating"], reverse=True)
    insights["needs_improvement"].sort(key=lambda x: x["rating"])
    insights["underrated_gems"].sort(key=lambda x: x["rating"], reverse=True)
    insights["remove_candidates"].sort(key=lambda x: x["rating"])
    
    # Limit results
    for key in insights:
        insights[key] = insights[key][:5]
    
    return insights

# ============================================
# 🌐 FRONTEND TEMPLATES
# ============================================

welcome_template = '''
<!DOCTYPE html>
<html>
<head>
    <title>MessRate - Your Food, Your Voice</title>
    <link href="https://cdn.jsdelivr.net/npm/bootstrap@5.3.0/dist/css/bootstrap.min.css" rel="stylesheet">
    <link rel="stylesheet" href="https://cdnjs.cloudflare.com/ajax/libs/font-awesome/6.4.0/css/all.min.css">
    <style>
        * {
            margin: 0;
            padding: 0;
            box-sizing: border-box;
        }
        
        body {
            font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif;
            overflow-x: hidden;
        }
        
        .hero-section {
            min-height: 100vh;
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            position: relative;
            overflow: hidden;
        }
        
        .hero-section::before {
            content: '';
            position: absolute;
            top: 0;
            left: 0;
            right: 0;
            bottom: 0;
            background: url('data:image/svg+xml,<svg width="100" height="100" xmlns="http://www.w3.org/2000/svg"><circle cx="50" cy="50" r="2" fill="white" opacity="0.1"/></svg>');
            animation: float 20s linear infinite;
        }
        
        @keyframes float {
            from { transform: translateY(0); }
            to { transform: translateY(-100px); }
        }
        
        .navbar-custom {
            background: rgba(255, 255, 255, 0.1);
            backdrop-filter: blur(10px);
            border-bottom: 1px solid rgba(255, 255, 255, 0.2);
        }
        
        .navbar-brand {
            font-size: 1.8rem;
            font-weight: 700;
            color: white !important;
            text-shadow: 2px 2px 4px rgba(0,0,0,0.2);
        }
        
        .hero-content {
            position: relative;
            z-index: 1;
            padding: 100px 0;
            color: white;
            text-align: center;
        }
        
        .hero-title {
            font-size: 4rem;
            font-weight: 800;
            margin-bottom: 1.5rem;
            text-shadow: 3px 3px 6px rgba(0,0,0,0.3);
            animation: fadeInUp 1s ease;
        }
        
        .hero-subtitle {
            font-size: 1.5rem;
            margin-bottom: 3rem;
            opacity: 0.95;
            animation: fadeInUp 1s ease 0.2s both;
        }
        
        @keyframes fadeInUp {
            from {
                opacity: 0;
                transform: translateY(30px);
            }
            to {
                opacity: 1;
                transform: translateY(0);
            }
        }
        
        .ai-badge {
            background: rgba(255, 255, 255, 0.2);
            padding: 10px 20px;
            border-radius: 50px;
            display: inline-block;
            margin-bottom: 20px;
            animation: fadeInUp 1s ease 0.3s both;
        }
        
        .cta-buttons {
            animation: fadeInUp 1s ease 0.4s both;
        }
        
        .btn-hero {
            padding: 15px 40px;
            font-size: 1.2rem;
            font-weight: 600;
            border-radius: 50px;
            margin: 10px;
            transition: all 0.3s ease;
            border: none;
            box-shadow: 0 4px 15px rgba(0,0,0,0.2);
        }
        
        .btn-hero:hover {
            transform: translateY(-3px);
            box-shadow: 0 6px 25px rgba(0,0,0,0.3);
        }
        
        .btn-student {
            background: white;
            color: #667eea;
        }
        
        .btn-admin {
            background: #ff6b6b;
            color: white;
        }
        
        .btn-signup {
            background: transparent;
            color: white;
            border: 2px solid white;
        }
        
        .features-section {
            padding: 100px 0;
            background: #f8f9fa;
        }
        
        .feature-card {
            background: white;
            border-radius: 20px;
            padding: 40px 30px;
            text-align: center;
            box-shadow: 0 10px 30px rgba(0,0,0,0.1);
            transition: all 0.3s ease;
            margin-bottom: 30px;
            border: none;
        }
        
        .feature-card:hover {
            transform: translateY(-10px);
            box-shadow: 0 15px 40px rgba(0,0,0,0.15);
        }
        
        .feature-icon {
            font-size: 3.5rem;
            margin-bottom: 20px;
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            -webkit-background-clip: text;
            -webkit-text-fill-color: transparent;
        }
        
        .ai-badge-small {
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            color: white;
            padding: 5px 15px;
            border-radius: 20px;
            font-size: 0.8rem;
            font-weight: 600;
            display: inline-block;
            margin-top: 10px;
        }
        
        .feature-title {
            font-size: 1.5rem;
            font-weight: 700;
            margin-bottom: 15px;
            color: #333;
        }
        
        .feature-text {
            color: #666;
            line-height: 1.6;
        }
        
        .emoji-float {
            position: absolute;
            font-size: 3rem;
            opacity: 0.2;
            animation: floatEmoji 15s infinite;
        }
        
        @keyframes floatEmoji {
            0%, 100% { transform: translateY(0) rotate(0deg); }
            50% { transform: translateY(-50px) rotate(180deg); }
        }
        
        .footer {
            background: #2d3748;
            color: white;
            padding: 40px 0;
            text-align: center;
        }
    </style>
</head>
<body>
    <div class="emoji-float" style="top: 10%; left: 10%;">🍕</div>
    <div class="emoji-float" style="top: 20%; right: 15%; animation-delay: 2s;">🍜</div>
    <div class="emoji-float" style="top: 60%; left: 5%; animation-delay: 4s;">🍛</div>
    <div class="emoji-float" style="top: 70%; right: 10%; animation-delay: 6s;">🥘</div>

    <div class="hero-section">
        <nav class="navbar navbar-expand-lg navbar-custom">
            <div class="container">
                <a class="navbar-brand" href="/welcome">
                    <i class="fas fa-utensils"></i> MessRate
                </a>
            </div>
        </nav>
        
        <div class="hero-content">
            <div class="container">
                <div class="ai-badge">
                    <i class="fas fa-robot"></i> AI-Powered Food Review System
                </div>
                <h1 class="hero-title">
                    <i class="fas fa-star"></i> Rate Your Mess Food
                </h1>
                <p class="hero-subtitle">
                    Smart Recommendations • Sentiment Analysis • Menu Optimization
                </p>
                
                <div class="cta-buttons">
                    <a href="/student/login" class="btn btn-hero btn-student">
                        <i class="fas fa-user-graduate"></i> Student Login
                    </a>
                    <a href="/admin/login" class="btn btn-hero btn-admin">
                        <i class="fas fa-user-shield"></i> Admin Login
                    </a>
                    <a href="/student/signup" class="btn btn-hero btn-signup">
                        <i class="fas fa-user-plus"></i> Sign Up
                    </a>
                </div>
            </div>
        </div>
    </div>

    <div class="features-section">
        <div class="container">
            <div class="text-center mb-5">
                <h2 class="display-4 fw-bold mb-3">🤖 AI-Powered Features</h2>
                <p class="lead text-muted">Intelligent insights for better dining experience</p>
            </div>
            
            <div class="row">
                <div class="col-md-4">
                    <div class="feature-card">
                        <div class="feature-icon">
                            <i class="fas fa-brain"></i>
                        </div>
                        <h3 class="feature-title">Smart Recommendations</h3>
                        <p class="feature-text">Get personalized dish suggestions based on your taste preferences and what similar students enjoyed.</p>
                        <span class="ai-badge-small">AI Feature</span>
                    </div>
                </div>
                
                <div class="col-md-4">
                    <div class="feature-card">
                        <div class="feature-icon">
                            <i class="fas fa-smile"></i>
                        </div>
                        <h3 class="feature-title">Sentiment Analysis</h3>
                        <p class="feature-text">Automatic mood detection from reviews shows you how students really feel about each dish.</p>
                        <span class="ai-badge-small">AI Feature</span>
                    </div>
                </div>
                
                <div class="col-md-4">
                    <div class="feature-card">
                        <div class="feature-icon">
                            <i class="fas fa-chart-line"></i>
                        </div>
                        <h3 class="feature-title">Menu Optimization</h3>
                        <p class="feature-text">Admins get AI-driven insights on which dishes to keep, improve, or remove from the menu.</p>
                        <span class="ai-badge-small">AI Feature</span>
                    </div>
                </div>
            </div>
        </div>
    </div>

    <div class="footer">
        <div class="container">
            <p class="mb-0">
                <i class="fas fa-robot"></i> MessRate AI © 2025 | 
                Making mess food better with artificial intelligence
            </p>
        </div>
    </div>

    <script src="https://cdn.jsdelivr.net/npm/bootstrap@5.3.0/dist/js/bootstrap.bundle.min.js"></script>
</body>
</html>
'''

app_template = '''
<!DOCTYPE html>
<html>
<head>
    <title>MessRate - Dashboard</title>
    <link href="https://cdn.jsdelivr.net/npm/bootstrap@5.3.0/dist/css/bootstrap.min.css" rel="stylesheet">
    <link rel="stylesheet" href="https://cdnjs.cloudflare.com/ajax/libs/font-awesome/6.4.0/css/all.min.css">
    <style>
        body {
            font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif;
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            min-height: 100vh;
        }
        
        .navbar-custom {
            background: rgba(255, 255, 255, 0.95);
            backdrop-filter: blur(10px);
            box-shadow: 0 2px 10px rgba(0,0,0,0.1);
        }
        
        .navbar-brand {
            font-size: 1.5rem;
            font-weight: 700;
            color: #667eea !important;
        }
        
        .main-container {
            padding: 40px 0;
        }
        
        .card-custom {
            background: white;
            border-radius: 20px;
            padding: 30px;
            margin-bottom: 25px;
            box-shadow: 0 10px 30px rgba(0,0,0,0.15);
            border: none;
        }
        
        .card-title {
            font-size: 1.5rem;
            font-weight: 700;
            margin-bottom: 20px;
            color: #333;
        }
        
        .ai-badge {
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            color: white;
            padding: 5px 15px;
            border-radius: 20px;
            font-size: 0.85rem;
            font-weight: 600;
            display: inline-block;
            margin-left: 10px;
        }
        
        .recommendation-card {
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            color: white;
            padding: 20px;
            border-radius: 15px;
            margin-bottom: 15px;
            transition: all 0.3s ease;
        }
        
        .recommendation-card:hover {
            transform: translateX(5px);
            box-shadow: 0 5px 20px rgba(102, 126, 234, 0.4);
        }
        
        .sentiment-positive {
            color: #28a745;
            font-weight: 600;
        }
        
        .sentiment-negative {
            color: #dc3545;
            font-weight: 600;
        }
        
        .sentiment-neutral {
            color: #6c757d;
            font-weight: 600;
        }
        
        .sentiment-bar {
            height: 25px;
            border-radius: 10px;
            margin-bottom: 10px;
        }
        
        .insight-card {
            border-left: 4px solid #667eea;
            background: #f8f9fa;
            padding: 15px;
            border-radius: 10px;
            margin-bottom: 15px;
        }
        
        .insight-improve {
            border-left-color: #ffc107;
        }
        
        .insight-remove {
            border-left-color: #dc3545;
        }
        
        .insight-gem {
            border-left-color: #28a745;
        }
        
        .menu-item {
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            color: white;
            padding: 15px 20px;
            border-radius: 10px;
            margin-bottom: 10px;
            display: flex;
            align-items: center;
            gap: 10px;
        }
        
        .review-item {
            background: #f8f9fa;
            padding: 15px;
            border-radius: 10px;
            margin-bottom: 15px;
            border-left: 4px solid #667eea;
        }
        
        .rating-stars {
            color: #ffc107;
        }
        
        .form-control {
            border-radius: 10px;
            border: 2px solid #e0e0e0;
            padding: 12px;
        }
        
        .form-control:focus {
            border-color: #667eea;
            box-shadow: 0 0 0 0.2rem rgba(102, 126, 234, 0.25);
        }
        
        .btn-custom {
            padding: 12px 30px;
            border-radius: 10px;
            font-weight: 600;
            border: none;
            transition: all 0.3s ease;
        }
        
        .btn-primary-custom {
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            color: white;
        }
        
        .btn-primary-custom:hover {
            transform: translateY(-2px);
            box-shadow: 0 5px 15px rgba(102, 126, 234, 0.4);
        }
        
        .vote-badge {
            background: #667eea;
            color: white;
            padding: 5px 15px;
            border-radius: 20px;
            font-weight: 600;
        }
        
        .stat-card {
            background: linear-gradient(135deg, #f093fb 0%, #f5576c 100%);
            color: white;
            padding: 25px;
            border-radius: 15px;
            text-align: center;
            margin-bottom: 20px;
        }
        
        .stat-number {
            font-size: 2.5rem;
            font-weight: 800;
        }
        
        .user-badge {
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            color: white;
            padding: 10px 20px;
            border-radius: 10px;
            display: inline-block;
            margin-bottom: 20px;
        }
        
        .keyword-badge {
            background: #e9ecef;
            padding: 5px 12px;
            border-radius: 15px;
            margin: 5px;
            display: inline-block;
            font-size: 0.9rem;
        }
    </style>
</head>
<body>
    <nav class="navbar navbar-custom sticky-top">
        <div class="container">
            <a class="navbar-brand" href="/">
                <i class="fas fa-utensils"></i> MessRate <span class="ai-badge"><i class="fas fa-robot"></i> AI</span>
            </a>
            <div>
                {% if current_user.is_authenticated %}
                <span class="user-badge me-3">
                    <i class="fas fa-user"></i> {{ current_user.username }}
                    {% if is_admin %}
                    <i class="fas fa-shield-alt ms-2"></i>
                    {% endif %}
                </span>
                <a href="/logout" class="btn btn-outline-danger btn-sm">
                    <i class="fas fa-sign-out-alt"></i> Logout
                </a>
                {% endif %}
            </div>
        </div>
    </nav>

    <div class="main-container">
        <div class="container">
            
            {% if not is_admin and recommendations %}
            <!-- AI Recommendations for Students -->
            <div class="card-custom">
                <h4 class="card-title">
                    <i class="fas fa-brain"></i> Smart Recommendations For You
                    <span class="ai-badge"><i class="fas fa-robot"></i> AI</span>
                </h4>
                <p class="text-muted mb-3">Based on your preferences and similar students' tastes</p>
                {% for dish, rating, reason in recommendations %}
                <div class="recommendation-card">
                    <div class="d-flex justify-content-between align-items-center">
                        <div>
                            <h5 class="mb-1"><i class="fas fa-star"></i> {{ dish }}</h5>
                            <small><i class="fas fa-chart-line"></i> {{ reason }}</small>
                        </div>
                        <div class="text-end">
                            <div class="rating-stars">
                                {% for i in range(rating|int) %}
                                <i class="fas fa-star"></i>
                                {% endfor %}
                            </div>
                            <small>{{ rating }}/5 avg</small>
                        </div>
                    </div>
                </div>
                {% endfor %}
            </div>
            {% endif %}

            {% if is_admin %}
            <!-- Admin Stats -->
            <div class="row">
                <div class="col-md-4">
                    <div class="stat-card">
                        <div class="stat-number">{{ review_count }}</div>
                        <div>Total Reviews</div>
                    </div>
                </div>
                <div class="col-md-4">
                    <div class="stat-card" style="background: linear-gradient(135deg, #fa709a 0%, #fee140 100%);">
                        <div class="stat-number">{{ avg_ratings|length }}</div>
                        <div>Dishes Rated</div>
                    </div>
                </div>
                <div class="col-md-4">
                    <div class="stat-card" style="background: linear-gradient(135deg, #30cfd0 0%, #330867 100%);">
                        <div class="stat-number">{{ top_dishes|length }}</div>
                        <div>Top Voted Dishes</div>
                    </div>
                </div>
            </div>

            <!-- AI Menu Optimization -->
            <div class="card-custom">
                <h4 class="card-title">
                    <i class="fas fa-chart-line"></i> AI Menu Optimization Insights
                    <span class="ai-badge"><i class="fas fa-robot"></i> AI</span>
                </h4>
                
                {% if optimization_insights.top_performers %}
                <h5 class="mt-4"><i class="fas fa-trophy text-warning"></i> Top Performers - Keep These!</h5>
                {% for item in optimization_insights.top_performers %}
                <div class="insight-card">
                    <div class="d-flex justify-content-between align-items-center">
                        <div>
                            <strong>{{ item.dish }}</strong>
                            <div class="text-muted small">{{ item.reason }}</div>
                        </div>
                        <div class="text-end">
                            <div class="rating-stars">
                                {% for i in range(item.rating|int) %}
                                <i class="fas fa-star"></i>
                                {% endfor %}
                            </div>
                            <small>{{ item.reviews }} reviews</small>
                        </div>
                    </div>
                </div>
                {% endfor %}
                {% endif %}

                {% if optimization_insights.needs_improvement %}
                <h5 class="mt-4"><i class="fas fa-tools text-warning"></i> Needs Improvement</h5>
                {% for item in optimization_insights.needs_improvement %}
                <div class="insight-card insight-improve">
                    <div class="d-flex justify-content-between align-items-center">
                        <div>
                            <strong>{{ item.dish }}</strong>
                            <div class="text-muted small">{{ item.reason }}</div>
                        </div>
                        <div class="text-end">
                            <div class="rating-stars">
                                {% for i in range(item.rating|int) %}
                                <i class="fas fa-star"></i>
                                {% endfor %}
                            </div>
                            <small>{{ item.reviews }} reviews</small>
                        </div>
                    </div>
                </div>
                {% endfor %}
                {% endif %}

                {% if optimization_insights.underrated_gems %}
                <h5 class="mt-4"><i class="fas fa-gem text-success"></i> Underrated Gems - Promote These!</h5>
                {% for item in optimization_insights.underrated_gems %}
                <div class="insight-card insight-gem">
                    <div class="d-flex justify-content-between align-items-center">
                        <div>
                            <strong>{{ item.dish }}</strong>
                            <div class="text-muted small">{{ item.reason }}</div>
                        </div>
                        <div class="text-end">
                            <div class="rating-stars">
                                {% for i in range(item.rating|int) %}
                                <i class="fas fa-star"></i>
                                {% endfor %}
                            </div>
                            <small>{{ item.votes }} votes</small>
                        </div>
                    </div>
                </div>
                {% endfor %}
                {% endif %}

                {% if optimization_insights.remove_candidates %}
                <h5 class="mt-4"><i class="fas fa-trash text-danger"></i> Consider Removing</h5>
                {% for item in optimization_insights.remove_candidates %}
                <div class="insight-card insight-remove">
                    <div class="d-flex justify-content-between align-items-center">
                        <div>
                            <strong>{{ item.dish }}</strong>
                            <div class="text-muted small">{{ item.reason }}</div>
                        </div>
                        <div class="text-end">
                            <div class="rating-stars">
                                {% for i in range(item.rating|int) %}
                                <i class="fas fa-star"></i>
                                {% endfor %}
                            </div>
                            <small>{{ item.reviews }} reviews</small>
                        </div>
                    </div>
                </div>
                {% endfor %}
                {% endif %}
            </div>

            <!-- Sentiment Analysis by Dish -->
            <div class="card-custom">
                <h4 class="card-title">
                    <i class="fas fa-smile"></i> Sentiment Analysis by Dish
                    <span class="ai-badge"><i class="fas fa-robot"></i> AI</span>
                </h4>
                {% for dish, avg in avg_ratings[:5] %}
                    {% if sentiment_data[dish] %}
                    <div class="mb-4">
                        <h6><strong>{{ dish }}</strong> - 
                            <span class="sentiment-{{ sentiment_data[dish].overall_sentiment }}">
                                {{ sentiment_data[dish].overall_sentiment|upper }}
                            </span>
                        </h6>
                        
                        <div class="progress" style="height: 25px;">
                            <div class="progress-bar bg-success" style="width: {{ sentiment_data[dish].positive_percent }}%">
                                {{ sentiment_data[dish].positive_percent }}% 😊
                            </div>
                            <div class="progress-bar bg-secondary" style="width: {{ sentiment_data[dish].neutral_percent }}%">
                                {{ sentiment_data[dish].neutral_percent }}% 😐
                            </div>
                            <div class="progress-bar bg-danger" style="width: {{ sentiment_data[dish].negative_percent }}%">
                                {{ sentiment_data[dish].negative_percent }}% 😞
                            </div>
                        </div>
                        
                        {% if keywords_data[dish] %}
                        <div class="mt-2">
                            <small class="text-muted">Common words: </small>
                            {% for word, count in keywords_data[dish] %}
                            <span class="keyword-badge">{{ word }} ({{ count }})</span>
                            {% endfor %}
                        </div>
                        {% endif %}
                    </div>
                    {% endif %}
                {% endfor %}
            </div>
            {% endif %}

            <!-- Today's Menu -->
            <div class="card-custom">
                <h4 class="card-title">
                    <i class="fas fa-calendar-day"></i> Today's Menu - {{ current_day }}
                </h4>
                <div class="row">
                    {% for item in today_menu %}
                    <div class="col-md-6">
                        <div class="menu-item">
                            <i class="fas fa-utensils"></i>
                            <span>{{ item }}</span>
                        </div>
                    </div>
                    {% endfor %}
                </div>
            </div>

            {% if current_user.is_authenticated and not is_admin %}
            <div class="row">
                <div class="col-md-6">
                    <div class="card-custom">
                        <h4 class="card-title">
                            <i class="fas fa-pen"></i> Submit a Review
                        </h4>
                        <form method="POST" action="/review">
                            <input name="dish" placeholder="Dish name" class="form-control mb-3" required>
                            <input name="rating" type="number" min="1" max="5" placeholder="Rating (1-5)" class="form-control mb-3" required>
                            <textarea name="comment" placeholder="Share your experience..." class="form-control mb-3" rows="3" required></textarea>
                            <button type="submit" class="btn btn-primary-custom w-100">
                                <i class="fas fa-paper-plane"></i> Submit Review
                            </button>
                        </form>
                    </div>
                </div>

                <div class="col-md-6">
                    <div class="card-custom">
                        <h4 class="card-title">
                            <i class="fas fa-thumbs-up"></i> Vote for a Dish
                        </h4>
                        <form method="POST" action="/vote">
                            <input name="dish" placeholder="Dish name" class="form-control mb-3" required>
                            <button type="submit" class="btn btn-primary-custom w-100">
                                <i class="fas fa-vote-yea"></i> Cast Your Vote
                            </button>
                        </form>
                    </div>
                </div>
            </div>
            {% endif %}

            <!-- Recent Reviews with Sentiment -->
            <div class="card-custom">
                <h4 class="card-title">
                    <i class="fas fa-comments"></i> Recent Reviews
                    <span class="ai-badge"><i class="fas fa-robot"></i> Sentiment AI</span>
                </h4>
                {% for user, dish, rating, comment, sentiment, emoji in reviews_with_sentiment %}
                <div class="review-item">
                    <div class="d-flex justify-content-between align-items-start mb-2">
                        <strong><i class="fas fa-user-circle"></i> {{ user }}</strong>
                        <div>
                            <div class="rating-stars">
                                {% for i in range(rating) %}
                                <i class="fas fa-star"></i>
                                {% endfor %}
                            </div>
                            <span class="sentiment-{{ sentiment }} ms-2">{{ emoji }}</span>
                        </div>
                    </div>
                    <div><strong>{{ dish }}</strong></div>
                    <div class="text-muted">"{{ comment }}"</div>
                </div>
                {% endfor %}
            </div>

            <!-- Vote Counts -->
            <div class="card-custom">
                <h4 class="card-title">
                    <i class="fas fa-chart-bar"></i> Vote Counts
                </h4>
                <div class="row">
                    {% for dish, count in votes %}
                    <div class="col-md-6">
                        <div class="review-item">
                            <div class="d-flex justify-content-between align-items-center">
                                <span>{{ dish }}</span>
                                <span class="vote-badge">{{ count }} votes</span>
                            </div>
                        </div>
                    </div>
                    {% endfor %}
                </div>
            </div>
        </div>
    </div>

    <script src="https://cdn.jsdelivr.net/npm/bootstrap@5.3.0/dist/js/bootstrap.bundle.min.js"></script>
</body>
</html>
'''

login_template = '''
<!DOCTYPE html>
<html>
<head>
    <title>{{ title }} - MessRate</title>
    <link href="https://cdn.jsdelivr.net/npm/bootstrap@5.3.0/dist/css/bootstrap.min.css" rel="stylesheet">
    <link rel="stylesheet" href="https://cdnjs.cloudflare.com/ajax/libs/font-awesome/6.4.0/css/all.min.css">
    <style>
        body {
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            min-height: 100vh;
            display: flex;
            align-items: center;
            justify-content: center;
            font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif;
        }
        
        .login-card {
            background: white;
            border-radius: 20px;
            padding: 50px;
            box-shadow: 0 20px 60px rgba(0,0,0,0.3);
            max-width: 450px;
            width: 100%;
        }
        
        .login-icon {
            font-size: 4rem;
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            -webkit-background-clip: text;
            -webkit-text-fill-color: transparent;
            text-align: center;
            margin-bottom: 20px;
        }
        
        .login-title {
            text-align: center;
            font-size: 2rem;
            font-weight: 700;
            margin-bottom: 30px;
            color: #333;
        }
        
        .form-control {
            border-radius: 10px;
            border: 2px solid #e0e0e0;
            padding: 15px;
            margin-bottom: 20px;
        }
        
        .form-control:focus {
            border-color: #667eea;
            box-shadow: 0 0 0 0.2rem rgba(102, 126, 234, 0.25);
        }
        
        .btn-login {
            width: 100%;
            padding: 15px;
            border-radius: 10px;
            border: none;
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            color: white;
            font-weight: 600;
            font-size: 1.1rem;
            transition: all 0.3s ease;
        }
        
        .btn-login:hover {
            transform: translateY(-2px);
            box-shadow: 0 10px 25px rgba(102, 126, 234, 0.4);
        }
        
        .back-link {
            text-align: center;
            margin-top: 20px;
        }
        
        .back-link a {
            color: #667eea;
            text-decoration: none;
            font-weight: 600;
        }
        
        .back-link a:hover {
            text-decoration: underline;
        }
        
        .alert {
            border-radius: 10px;
        }
    </style>
</head>
<body>
    <div class="login-card">
        <div class="login-icon">
            <i class="{{ icon }}"></i>
        </div>
        <h2 class="login-title">{{ title }}</h2>
        
        {% if error %}
        <div class="alert alert-danger" role="alert">
            <i class="fas fa-exclamation-circle"></i> {{ error }}
        </div>
        {% endif %}
        
        <form method="POST">
            <input name="username" placeholder="Username" class="form-control" required>
            <input name="password" type="password" placeholder="Password" class="form-control" required>
            <button type="submit" class="btn btn-login">
                <i class="fas fa-sign-in-alt"></i> {{ button_text }}
            </button>
        </form>
        
        <div class="back-link">
            <a href="/welcome">
                <i class="fas fa-arrow-left"></i> Back to Home
            </a>
        </div>
    </div>
</body>
</html>
'''

# Weekly menu
weekly_menu = {
    "Monday": ["Rajma Chawal", "Aloo Gobi"],
    "Tuesday": ["Chole Bhature", "Mix Veg"],
    "Wednesday": ["Paneer Butter Masala", "Dal Makhani"],
    "Thursday": ["Kadhi Pakora", "Baingan Bharta"],
    "Friday": ["Veg Biryani", "Raita"],
    "Saturday": ["Pav Bhaji", "Fried Rice"],
    "Sunday": ["Poori Sabji", "Halwa"]
}

# Helper functions
def get_today_menu():
    day = datetime.datetime.now().strftime("%A")
    return weekly_menu.get(day, []), day

def get_reviews():
    cur = mysql.connection.cursor()
    cur.execute("SELECT username, dish, rating, comment FROM reviews ORDER BY id DESC LIMIT 10")
    reviews = cur.fetchall()
    cur.close()
    return reviews

def get_reviews_with_sentiment():
    """Get reviews with sentiment analysis"""
    reviews = get_reviews()
    reviews_with_sentiment = []
    
    for user, dish, rating, comment in reviews:
        sentiment, emoji, _ = analyze_sentiment(comment)
        reviews_with_sentiment.append((user, dish, rating, comment, sentiment, emoji))
    
    return reviews_with_sentiment

def get_votes():
    cur = mysql.connection.cursor()
    cur.execute("SELECT dish, COUNT(*) FROM votes GROUP BY dish ORDER BY COUNT(*) DESC")
    votes = cur.fetchall()
    cur.close()
    return votes

def get_average_ratings():
    cur = mysql.connection.cursor()
    cur.execute("SELECT dish, ROUND(AVG(rating),1) FROM reviews GROUP BY dish ORDER BY AVG(rating) DESC")
    ratings = cur.fetchall()
    cur.close()
    return ratings

def get_top_dishes():
    cur = mysql.connection.cursor()
    cur.execute("SELECT dish, COUNT(*) as count FROM votes GROUP BY dish ORDER BY count DESC LIMIT 3")
    top = cur.fetchall()
    cur.close()
    return top

def get_review_count():
    cur = mysql.connection.cursor()
    cur.execute("SELECT COUNT(*) FROM reviews")
    count = cur.fetchone()[0]
    cur.close()
    return count

# ============================================
# 🌐 ROUTES
# ============================================

@app.route("/welcome")
def welcome():
    return render_template_string(welcome_template, weekly_menu=weekly_menu)

@app.route("/")
@login_required
def home():
    today_menu, current_day = get_today_menu()
    reviews_with_sentiment = get_reviews_with_sentiment()
    votes = get_votes()
    avg_ratings = get_average_ratings()
    top_dishes = get_top_dishes()
    review_count = get_review_count()
    
    # AI Features
    recommendations = []
    optimization_insights = {}
    sentiment_data = {}
    keywords_data = {}
    
    if current_user.role == "student":
        # Get AI recommendations for students
        recommendations = get_smart_recommendations(current_user.username)
    
    if current_user.role == "admin":
        # Get AI optimization insights for admins
        optimization_insights = get_menu_optimization_insights()
        
        # Get sentiment analysis for top dishes
        for dish, avg in avg_ratings[:5]:
            sentiment_summary = get_dish_sentiment_summary(dish)
            if sentiment_summary:
                sentiment_data[dish] = sentiment_summary
            
            keywords = extract_keywords_from_reviews(dish)
            if keywords:
                keywords_data[dish] = keywords
    
    return render_template_string(app_template,
        weekly_menu=weekly_menu,
        reviews_with_sentiment=reviews_with_sentiment,
        votes=votes,
        today_menu=today_menu,
        current_day=current_day,
        avg_ratings=avg_ratings,
        top_dishes=top_dishes,
        review_count=review_count,
        is_admin=(current_user.role == "admin"),
        recommendations=recommendations,
        optimization_insights=optimization_insights,
        sentiment_data=sentiment_data,
        keywords_data=keywords_data
    )

@app.route("/student/signup", methods=["GET", "POST"])
def student_signup():
    error = None
    if request.method == "POST":
        username = request.form["username"]
        password = generate_password_hash(request.form["password"])
        cur = mysql.connection.cursor()
        try:
            cur.execute("INSERT INTO users (username, password, role) VALUES (%s, %s, %s)", (username, password, "student"))
            mysql.connection.commit()
            cur.close()
            return redirect("/student/login")
        except:
            error = "Username already exists!"
            cur.close()
    return render_template_string(login_template, 
        title="Student Signup",
        icon="fas fa-user-plus",
        button_text="Sign Up",
        error=error
    )

@app.route("/student/login", methods=["GET", "POST"])
def student_login():
    error = None
    if request.method == "POST":
        username = request.form["username"]
        password = request.form["password"]
        cur = mysql.connection.cursor()
        cur.execute("SELECT id, password, role FROM users WHERE username = %s", (username,))
        user = cur.fetchone()
        cur.close()
        if user and check_password_hash(user[1], password) and user[2] == "student":
            login_user(User(user[0], username, user[2]))
            return redirect("/")
        error = "Invalid student credentials!"
    return render_template_string(login_template,
        title="Student Login",
        icon="fas fa-user-graduate",
        button_text="Login",
        error=error
    )

@app.route("/admin/login", methods=["GET", "POST"])
def admin_login():
    error = None
    if request.method == "POST":
        username = request.form["username"]
        password = request.form["password"]
        cur = mysql.connection.cursor()
        cur.execute("SELECT id, password, role FROM users WHERE username = %s", (username,))
        user = cur.fetchone()
        cur.close()
        if user and check_password_hash(user[1], password) and user[2] == "admin":
            login_user(User(user[0], username, user[2]))
            return redirect("/admin")
        error = "Invalid admin credentials!"
    return render_template_string(login_template,
        title="Admin Login",
        icon="fas fa-user-shield",
        button_text="Login",
        error=error
    )

@app.route("/logout")
@login_required
def logout():
    logout_user()
    return redirect("/welcome")

@app.route("/admin")
@login_required
def admin_dashboard():
    if current_user.role != "admin":
        return "❌ Access denied."
    
    today_menu, current_day = get_today_menu()
    reviews_with_sentiment = get_reviews_with_sentiment()
    votes = get_votes()
    avg_ratings = get_average_ratings()
    top_dishes = get_top_dishes()
    review_count = get_review_count()
    
    # Get AI insights for admin
    sentiment_data = {}
    keywords_data = {}
    for dish, _ in avg_ratings[:5]:
        sentiment_data[dish] = get_dish_sentiment_summary(dish)
        keywords_data[dish] = extract_keywords_from_reviews(dish)
    
    optimization_insights = get_menu_optimization_insights()
    
    return render_template_string(app_template,
        current_user=current_user,
        is_admin=True,
        today_menu=today_menu,
        current_day=current_day,
        reviews_with_sentiment=reviews_with_sentiment,
        votes=votes,
        avg_ratings=avg_ratings,
        top_dishes=top_dishes,
        review_count=review_count,
        sentiment_data=sentiment_data,
        keywords_data=keywords_data,
        optimization_insights=optimization_insights
    )

@app.route("/review", methods=["POST"])
@login_required
def review():
    dish = request.form["dish"]
    rating = int(request.form["rating"])
    comment = request.form["comment"]
    cur = mysql.connection.cursor()
    cur.execute("INSERT INTO reviews (username, dish, rating, comment) VALUES (%s, %s, %s, %s)",
                (current_user.username, dish, rating, comment))
    mysql.connection.commit()
    cur.close()
    return redirect("/")

@app.route("/vote", methods=["POST"])
@login_required
def vote():
    dish = request.form["dish"]
    cur = mysql.connection.cursor()
    cur.execute("INSERT INTO votes (username, dish) VALUES (%s, %s)", (current_user.username, dish))
    mysql.connection.commit()
    cur.close()
    return redirect("/")

if __name__ == "__main__":
    app.run(debug=True)