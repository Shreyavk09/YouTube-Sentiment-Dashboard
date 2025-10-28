import base64
import io
import threading
import time
from datetime import datetime
import re
import os
from dotenv import load_dotenv
import pandas as pd
from dash import Dash, html, dcc, Input, Output
from pymongo import MongoClient
import plotly.express as px
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from textblob import TextBlob
from wordcloud import WordCloud

load_dotenv()
MONGO_URI = os.getenv("MONGO_URI")
API_KEY = os.getenv("YOUTUBE_API_KEY")

client = MongoClient(MONGO_URI)
db = client["youtube_comments"]
collection = db["comments"]

pipeline = [
    {"$group": {
        "_id": {"video_title": "$video_title", "comment": "$comment"},
        "ids": {"$push": "$_id"},
        "count": {"$sum": 1}
    }},
    {"$match": {"count": {"$gt": 1}}}
]

for doc in collection.aggregate(pipeline):
    ids_to_delete = doc["ids"][1:]
    collection.delete_many({"_id": {"$in": ids_to_delete}})

try:
    collection.create_index([("video_title", 1), ("comment", 1)], unique=True)
except Exception as e:
    print("⚠️ Warning: Index creation failed:", e)

youtube = build("youtube", "v3", developerKey=API_KEY)

video_list = [
    {"id": "dQw4w9WgXcQ", "title": "Tech News", "category": "Technology"},
    {"id": "Oe421EPjeBE", "title": "AI Breakthrough Explained", "category": "Technology"},
    {"id": "n2RNcPRtAiY", "title": "Latest Gadget Review", "category": "Technology"},
    {"id": "3JZ_D3ELwOQ", "title": "Movie Review", "category": "Entertainment"},
    {"id": "tVj0ZTS4WF4", "title": "Funny Clips Compilation", "category": "Entertainment"},
    {"id": "M7lc1UVf-VE", "title": "Comedy Highlights", "category": "Entertainment"},
    {"id": "kJQP7kiw5Fk", "title": "Music Video", "category": "Music"},
    {"id": "VYOjWnS4cMY", "title": "Music Reaction Video", "category": "Music"},
    {"id": "2Vv-BfVoq4g", "title": "Motivational Song", "category": "Music"},
    {"id": "gjvOfgTz6cc", "title": "Football Highlights", "category": "Sports"},
    {"id": "WugoszGta-w", "title": "Olympics Recap", "category": "Sports"},
    {"id": "ZAqIoDhornk", "title": "Physics Explained", "category": "Education"},
    {"id": "RY2wQY70TeY", "title": "Math Tricks Tutorial", "category": "Education"},
    {"id": "YoMP0jgzG-E", "title": "Top 10 Gaming Moments", "category": "Gaming"},
    {"id": "G5lbfOV6maU", "title": "Esports Highlights", "category": "Gaming"},
    {"id": "wxMDYODgBrE", "title": "Backpacking Europe", "category": "Travel"},
    {"id": "4ZdaEdo73cs", "title": "Easy 30-min Recipes", "category": "Cooking"},
    {"id": "320xPox0VF0", "title": "Baking Tips & Tricks", "category": "Cooking"},
    {"id": "cbKkB3POqaY", "title": "Workout for Beginners", "category": "Health"},
    {"id": "jwWpTAXu-Sg", "title": "Healthy Eating Tips", "category": "Health"}
]

last_fetched = {}

def analyze_sentiment(text):
    polarity = TextBlob(text).sentiment.polarity
    if polarity > 0.1:
        return "positive"
    elif polarity < -0.1:
        return "negative"
    else:
        return "neutral"

def is_meaningful_comment(text):
    text = text.strip()
    if len(text) < 3:
        return False
    if re.search(r'http[s]?://', text):
        return False
    if re.match(r'^[\d\s\.,:]+$', text):
        return False
    if re.match(r'^[\W_]+$', text):
        return False
    return True

def generate_wordcloud_image(text):
    if not text:
        text = "No Data"
    wc = WordCloud(width=800, height=400, background_color="white").generate(text)
    buf = io.BytesIO()
    wc.to_image().save(buf, format='PNG')
    encoded = base64.b64encode(buf.getvalue()).decode()
    return f"data:image/png;base64,{encoded}"

def fetch_new_youtube_comments(video_id, video_title):
    try:
        request = youtube.commentThreads().list(
            part="snippet",
            videoId=video_id,
            maxResults=50,
            order="time",
            textFormat="plainText"
        )
        response = request.execute()
        new_comments = []
        last_time = last_fetched.get(video_id, None)
        for item in response.get("items", []):
            comment = item["snippet"]["topLevelComment"]["snippet"]
            text = comment.get("textDisplay", "")
            publishedAt = comment.get("publishedAt")
            if last_time is None or publishedAt > last_time:
                sentiment = analyze_sentiment(text)
                category = next(v["category"] for v in video_list if v["title"] == video_title)
                new_comments.append({
                    "video_title": video_title,
                    "category": category,
                    "comment": text,
                    "author": comment.get("authorDisplayName"),
                    "publishedAt": publishedAt,
                    "sentiment": sentiment
                })
        if new_comments:
            try:
                collection.insert_many(new_comments, ordered=False)
            except:
                pass
            last_fetched[video_id] = max(c["publishedAt"] for c in new_comments)
            print(f"✅ Inserted {len(new_comments)} new comments for {video_title}")
        else:
            print(f"ℹ️ No new comments for {video_title}")
    except HttpError as e:
        if e.resp.status == 404:
            print(f"⚠️ Video not found: {video_title}")
        else:
            print(f"❌ Error fetching comments for {video_title}: {e}")

def background_updater():
    while True:
        for video in video_list:
            fetch_new_youtube_comments(video["id"], video["title"])
        time.sleep(180)

threading.Thread(target=background_updater, daemon=True).start()

app = Dash(__name__)
app.layout = html.Div([
    html.H1("🎥 Big Data YouTube Sentiment Dashboard", style={"textAlign": "center"}),
    html.Div([
        html.Div([
            html.Label("Select Category:"),
            dcc.Dropdown(
                id="category-dropdown",
                options=[{"label": c, "value": c} for c in sorted({v["category"] for v in video_list})],
                value="Technology",
                clearable=False
            ),
        ], style={"width": "30%", "display": "inline-block", "marginRight": "20px"}),
        html.Div([
            html.Label("Select Video:"),
            dcc.Dropdown(
                id="video-dropdown",
                placeholder="Select a video",
                value="Tech News"
            ),
        ], style={"width": "40%", "display": "inline-block"})
    ], style={"textAlign": "center", "marginBottom": "20px"}),
    html.Div([
        html.Label("View Mode:"),
        dcc.RadioItems(
            id="view-mode",
            options=[
                {"label": "Single Video", "value": "video"},
                {"label": "Category Aggregate", "value": "category"}
            ],
            value="video",
            inline=True
        )
    ], style={"textAlign": "center", "marginBottom": "20px"}),
    dcc.Interval(id="interval-refresh", interval=90*1000, n_intervals=0),
    dcc.Graph(id="sentiment-graph"),
    dcc.Graph(id="sentiment-over-time"),
    dcc.Graph(id="top-words-graph"),
    html.Img(id="wordcloud-over-time", style={"width": "80%", "margin": "auto", "display": "block"}),
    html.Div(id="comment-display", style={"marginTop": "20px", "padding": "0 50px"}),
    html.Div(id="top-comments", style={"marginTop": "20px", "padding": "0 50px"}),
    html.Div(id="last-update-time", style={"textAlign": "center", "marginTop": "10px"})
])

@app.callback(
    Output("video-dropdown", "options"),
    Input("category-dropdown", "value")
)
def update_video_dropdown(selected_category):
    filtered_videos = [v for v in video_list if v["category"] == selected_category]
    return [{"label": v["title"], "value": v["title"]} for v in filtered_videos]

@app.callback(
    [Output("sentiment-graph", "figure"),
     Output("sentiment-over-time", "figure"),
     Output("top-words-graph", "figure"),
     Output("wordcloud-over-time", "src"),
     Output("comment-display", "children"),
     Output("top-comments", "children"),
     Output("last-update-time", "children")],
    [Input("video-dropdown", "value"),
     Input("category-dropdown", "value"),
     Input("view-mode", "value"),
     Input("interval-refresh", "n_intervals")]
)
def update_dashboard(selected_video, selected_category, view_mode, _):
    df_all = pd.DataFrame()
    title_str = ""
    if view_mode == "video" and selected_video:
        df_all = pd.DataFrame(list(collection.find({"video_title": selected_video}, {"_id": 0})))
        title_str = f"Video: {selected_video}"
    elif view_mode == "category" and selected_category:
        df_all = pd.DataFrame(list(collection.find({"category": selected_category}, {"_id": 0})))
        title_str = f"Category: {selected_category}"
    if df_all.empty:
        blank_fig = px.scatter(title=f"No data yet for {title_str}")
        blank_wc = generate_wordcloud_image("No Data")
        return blank_fig, blank_fig, blank_fig, blank_wc, "No comments yet.", "No top comments yet.", f"⏱️ Last updated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}"
    df_all = df_all.drop_duplicates(subset="comment")
    df_meaningful = df_all[df_all['comment'].apply(is_meaningful_comment)]
    fig_sentiment = px.histogram(df_all, x="sentiment", title=f"Sentiment Distribution ({title_str})")
    df_all['publishedAt'] = pd.to_datetime(df_all['publishedAt'])
    df_time_group = df_all.groupby([pd.Grouper(key='publishedAt', freq='1h'), 'sentiment']).size().reset_index(name='count')
    fig_time = px.line(df_time_group, x='publishedAt', y='count', color='sentiment', title="Sentiment Over Time")
    words = " ".join(df_meaningful['comment'].tolist())
    word_list = words.split()
    if word_list:
        word_count = pd.DataFrame(pd.Series(word_list).value_counts()).reset_index()
        word_count.columns = ['word', 'count']
        top_words_df = word_count.head(15)
        fig_words = px.bar(top_words_df, x="word", y="count", title="Top Words in Comments")
    else:
        fig_words = px.scatter(title="No words available")
    wc_src = generate_wordcloud_image(words)
    recent_comments = df_all.sort_values('publishedAt', ascending=False).head(10)
    comments_div = html.Ul([html.Li(c) for c in recent_comments['comment']])
    top_pos = df_meaningful[df_meaningful["sentiment"] == "positive"].tail(5)['comment']
    top_neg = df_meaningful[df_meaningful["sentiment"] == "negative"].tail(5)['comment']
    top_comments_div = html.Div([
        html.H4("🌟 Top Positive Comments"),
        html.Ul([html.Li(c) for c in top_pos]),
        html.H4("⚠️ Top Negative Comments"),
        html.Ul([html.Li(c) for c in top_neg])
    ])
    timestamp = f"⏱️ Last updated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}"
    return fig_sentiment, fig_time, fig_words, wc_src, comments_div, top_comments_div, timestamp

if __name__ == "__main__":
    app.run(debug=True)
