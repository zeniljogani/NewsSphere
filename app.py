from flask import Flask, render_template, request, redirect, flash, session
from bs4 import BeautifulSoup as soup
from urllib.request import urlopen
import mysql.connector
from mysql.connector import Error  
import hashlib
from db_config import get_db_connection, create_tables

app = Flask(__name__)
app.secret_key = 'your_secret_key_here_change_this_in_production' 

# Password hashing function using SHA-256 for security
def hash_password(password):
    """Convert plain text password to hashed version for secure storage"""
    return hashlib.sha256(password.encode()).hexdigest()

# Database functions for saved articles
def get_saved_articles(user_id):
    """Fetch saved articles for a user from database
    Args:
        user_id: ID of the user
    Returns:
        Dictionary of saved articles with URLs as keys
    """
    if not user_id:
        return {}
    
    connection = get_db_connection()
    if connection:
        cursor = connection.cursor(dictionary=True)
        cursor.execute(
            "SELECT url, title, title1, image_url, pub_date as date FROM saved_articles WHERE user_id = %s",
            (user_id,)
        )
        articles = cursor.fetchall()
        cursor.close()
        connection.close()
        
        # Convert list to dictionary for easier template access
        saved_dict = {}
        for article in articles:
            saved_dict[article['url']] = {
                'title': article['title'],
                'image': article['image_url'],
                'date': article['date'],
                'title1': article['title1']
            }
        return saved_dict
    return {}

def save_article_to_db(user_id, url, title, title1, image, date):
    """Save article to database
    Returns:
        True if save successful, False if duplicate or error
    """
    connection = get_db_connection()
    if connection:
        cursor = connection.cursor()
        try:
            cursor.execute(
                "INSERT INTO saved_articles (user_id, url, title, title1, image_url, pub_date) VALUES (%s, %s, %s, %s, %s, %s)",
                (user_id, url, title, title1, image, date)
            )
            connection.commit()
            return True
        except mysql.connector.Error as err:
            if err.errno == 1062:  # Duplicate entry error code
                return False
            print(f"Error saving article: {err}")
            return False
        finally:
            cursor.close()
            connection.close()
    return False

def remove_article_from_db(user_id, url):
    """Remove article from database
    Returns:
        True if removal successful, False otherwise
    """
    connection = get_db_connection()
    if connection:
        cursor = connection.cursor()
        cursor.execute(
            "DELETE FROM saved_articles WHERE user_id = %s AND url = %s",
            (user_id, url)
        )
        connection.commit()
        affected_rows = cursor.rowcount
        cursor.close()
        connection.close()
        return affected_rows > 0
    return False

# Decorator for routes that require user authentication
def login_required(f):
    """Decorator to restrict access to logged-in users only"""
    def decorated_function(*args, **kwargs):
        if 'user_id' not in session:
            flash('Please login to access this page', 'warning')
            return redirect('/login')
        return f(*args, **kwargs)
    return decorated_function

# Create database tables when app starts
create_tables()

def fetch_news_search_topic(topic):
    """Fetch news articles from Google News RSS based on search topic
    Args:
        topic: Search query string
    Returns:
        List of news items parsed from RSS feed
    """
    encoded_topic = topic.strip().replace(' ', '+')
    site = f'https://news.google.com/rss/search?q={encoded_topic}'
    op = urlopen(site)
    rd = op.read()
    op.close()
    sp_page = soup(rd, 'xml')
    news_list = sp_page.find_all('item')
    
    # Ensure each news item has an image_url attribute
    for news in news_list:
        if not hasattr(news, 'image_url'):
            news.image_url = ''
    return news_list

def fetch_top_news():
    """Fetch top trending news from Google News RSS
    Returns:
        List of top news items
    """
    site = 'https://news.google.com/news/rss'
    op = urlopen(site)
    rd = op.read()
    op.close()
    sp_page = soup(rd, 'xml')
    news_list = sp_page.find_all('item')
    
    # Ensure each news item has an image_url attribute
    for news in news_list:
        if not hasattr(news, 'image_url'):
            news.image_url = ''
    return news_list

@app.route('/')
def trending_news():
    """Home page - displays trending news"""
    news_list = fetch_top_news()
    # Get user's saved articles if logged in
    user_saved = get_saved_articles(session.get('user_id')) if 'user_id' in session else {}
    return render_template('news.html', title="Trending🔥 News", news_list=news_list, saved_articles=user_saved, session=session)
    #final webpage to browser

@app.route('/search', methods=['GET', 'POST'])
def search_news():
    """Search page - handles search form submission and displays results"""
    if request.method == 'POST':
        topic = request.form['search_topic']
        if topic:
            news_list = fetch_news_search_topic(topic)
            user_saved = get_saved_articles(session.get('user_id')) if 'user_id' in session else {}
            if news_list:
                return render_template('news.html', title=f"Search Results for {topic}", news_list=news_list, saved_articles=user_saved, session=session)
            
    return render_template('search.html')

@app.route('/save_article', methods=['POST'])
def save_article():
    """Handle article saving - requires user to be logged in"""
    if 'user_id' not in session:
        flash('Please login to save articles', 'warning')
        return redirect('/login')
    
    # Extract article data from form
    url = request.form['url']
    title = request.form['title']
    title1 = request.form['title1']
    image = request.form.get('image', '')
    date = request.form['date']
    
    # Save to database
    if save_article_to_db(session['user_id'], url, title, title1, image, date):
        flash('Article saved successfully!', 'success')
    else:
        flash('Article is already saved!', 'info')
    
    # Refresh saved articles for the user
    user_saved = get_saved_articles(session['user_id'])
    
    # Redirect logic based on where the save came from
    if title1 == "Trending🔥 News":
        return redirect(request.referrer)
    elif title1.split()[0] == "Search":
        # If from search results, re-fetch and display search results
        news_list = fetch_news_search_topic(title1.split()[3])
        if news_list:
            return render_template('news.html', title=f"Search Results for {title1.split()[3]}", news_list=news_list, saved_articles=user_saved, session=session)
    else:
        return redirect(request.referrer)

@app.route('/unsave_article/<path:url>')
def unsave_article(url):
    """Handle article unsaving - requires user to be logged in"""
    if 'user_id' not in session:
        flash('Please login to manage saved articles', 'warning')
        return redirect('/login')
    
    # Get the title1 value before removal for redirect logic
    user_saved = get_saved_articles(session['user_id'])
    title1 = user_saved.get(url, {}).get('title1', '')
    
    # Remove from database
    if remove_article_from_db(session['user_id'], url):
        flash('Article removed from saved!', 'success')
    else:
        flash('Article not found in saved!', 'danger')
        return redirect(request.referrer)
    
    # Refresh saved articles
    user_saved = get_saved_articles(session['user_id'])

    # Redirect logic based on where the unsave came from
    if title1 == "Trending🔥 News":
        return redirect(request.referrer)
    elif title1.split()[0] == "Search":
        # If from search results, re-fetch and display search results
        news_list = fetch_news_search_topic(title1.split()[3])
        if news_list:
            return render_template('news.html', title=f"Search Results for {title1.split()[3]}", news_list=news_list, saved_articles=user_saved, session=session)
    else:
        return redirect(request.referrer)

@app.route('/saved')
@login_required  # Only accessible to logged-in users
def saved_articles_page():
    """Display user's saved articles"""
    user_saved = get_saved_articles(session.get('user_id'))
    return render_template('saved.html', saved_articles=user_saved, session=session)

@app.route('/login', methods=['GET', 'POST'])
def login():
    """Handle user login - GET shows form, POST processes login"""
    if request.method == 'POST':
        username = request.form['username']
        password = hash_password(request.form['password'])
        
        connection = get_db_connection()
        if connection:
            cursor = connection.cursor(dictionary=True)
            # Check both username and email fields
            cursor.execute("SELECT * FROM users WHERE username = %s OR email = %s", (username, username))
            user = cursor.fetchone()
            cursor.close()
            connection.close()
            
            # Verify user exists and password matches
            if user and user['password'] == password:
                # Set session variables for logged-in user
                session['user_id'] = user['id']
                session['username'] = user['username']
                flash('Login successful!', 'success')
                return redirect('/')
            else:
                flash('Invalid username/email or password', 'danger')
        else:
            flash('Database connection error', 'danger')
    
    return render_template('login.html')

@app.route('/register', methods=['GET', 'POST'])
def register():
    """Handle user registration - GET shows form, POST processes registration"""
    if request.method == 'POST':
        username = request.form['username']
        email = request.form['email']
        password = request.form['password']
        confirm_password = request.form['confirm_password']
        
       
        if password != confirm_password:
            flash('Passwords do not match', 'danger')
            return render_template('register.html')
        
        if len(password) < 6:
            flash('Password must have at least 6 characters', 'danger')
            return render_template('register.html')

        if not any(c.isupper() for c in password):
            flash('Password must have at least one uppercase letter', 'danger')
            return render_template('register.html')

        if not any(c.islower() for c in password):
            flash('Password must have at least one lowercase letter', 'danger')
            return render_template('register.html')

        if not any(c in '!@#$%^&*' for c in password):
            flash('Password must have at least one special character (!@#$%^&*)', 'danger')
            return render_template('register.html')
        
        hashed_password = hash_password(password)
        
        connection = get_db_connection()
        if connection:
            cursor = connection.cursor()
            try:
                cursor.execute(
                    "INSERT INTO users (username, email, password) VALUES (%s, %s, %s)",
                    (username, email, hashed_password)
                )
                connection.commit()
                flash('Registration successful! Please login.', 'success')
                return redirect('/login')
            except mysql.connector.Error as err:
                if err.errno == 1062:  
                    if 'username' in str(err):
                        flash('Username already exists', 'danger')
                    elif 'email' in str(err):
                        flash('Email already registered', 'danger')
                else:
                    flash(f'Database error: {err}', 'danger')
            finally:
                cursor.close()
                connection.close()
        else:
            flash('Database connection error', 'danger')
    
    return render_template('register.html')

@app.route('/logout')
def logout():
    """Handle user logout - clear session and redirect to home"""
    session.clear()
    flash('You have been logged out', 'info')
    return redirect('/')

if __name__ == '__main__':
    app.run(debug=True)