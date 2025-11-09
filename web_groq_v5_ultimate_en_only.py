#!/usr/bin/env python3
# web_groq_v5_ultimate_en_only.py - English-only version (no multilang, fixed syntax)
from flask import Flask, render_template_string, request, jsonify, redirect
import json
import os
import logging
from datetime import datetime, timedelta
import html
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
from typing import Dict, List, Optional, Tuple

# Оптимизации для Termux
import sys
sys.stdout = sys.stderr

# ============================================================================
# LOGGING
# ============================================================================
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('groq_optimizer.log', encoding='utf-8'),
        logging.StreamHandler()
    ]
)

app = Flask(__name__)
app.config['SECRET_KEY'] = os.getenv('SECRET_KEY', 'change-in-production')

# ============================================================================
# CONFIGURATION
# ============================================================================
class Config:
    MAX_TASK_LENGTH = 10000
    MIN_TASK_LENGTH = 10
    MAX_HISTORY_ITEMS = 30
    ITEMS_PER_PAGE = 5
    REQUEST_TIMEOUT = 90
    GROQ_API_URL = "https://api.groq.com/openai/v1/models"
    GROQ_CHAT_URL = "https://api.groq.com/openai/v1/chat/completions"
    CACHE_DURATION = 3600
    DEFAULT_MINUTE_LIMIT = 6000
    DEFAULT_DAILY_LIMIT = 500000

# Хранилище
API_KEYS_FILE = 'api_keys.json'
TOKEN_STATS_FILE = 'token_stats.json'
USER_SETTINGS_FILE = 'user_settings.json'

def load_user_settings():
    try:
        if os.path.exists(USER_SETTINGS_FILE):
            with open(USER_SETTINGS_FILE, 'r', encoding='utf-8') as f:
                return json.load(f)
    except Exception as e:
        logging.error(f"Error loading settings: {e}")
    return {
        'minute_limit': Config.DEFAULT_MINUTE_LIMIT,
        'daily_limit': Config.DEFAULT_DAILY_LIMIT,
        'warning_percentage': 80
    }

def save_user_settings(settings):
    try:
        with open(USER_SETTINGS_FILE, 'w', encoding='utf-8') as f:
            json.dump(settings, f, ensure_ascii=False, indent=2)
        return True
    except Exception as e:
        logging.error(f"Error saving settings: {e}")
        return False

def load_api_keys():
    try:
        if os.path.exists(API_KEYS_FILE):
            with open(API_KEYS_FILE, 'r', encoding='utf-8') as f:
                return json.load(f)
    except Exception as e:
        logging.error(f"Error loading keys: {e}")
    return {'groq': '', 'openai': '', 'anthropic': '', 'together': ''}

def save_api_keys(keys):
    try:
        with open(API_KEYS_FILE, 'w', encoding='utf-8') as f:
            json.dump(keys, f, ensure_ascii=False, indent=2)
        return True
    except Exception as e:
        logging.error(f"Error saving keys: {e}")
        return False

def load_token_stats():
    default_stats = {
        'current_minute': datetime.now().strftime('%Y-%m-%d %H:%M'),
        'current_day': datetime.now().strftime('%Y-%m-%d'),
        'minute_tokens_used': 0,
        'minute_requests': 0,
        'daily_tokens_used': 0,
        'daily_requests': 0,
        'model_usage': {},
        'total_tokens_used': 0,
        'total_requests': 0
    }
    try:
        if os.path.exists(TOKEN_STATS_FILE):
            with open(TOKEN_STATS_FILE, 'r', encoding='utf-8') as f:
                data = json.load(f)
                for key, value in default_stats.items():
                    if key not in data:
                        data[key] = value
                current_time = datetime.now()
                current_minute = current_time.strftime('%Y-%m-%d %H:%M')
                current_day = current_time.strftime('%Y-%m-%d')
                if data.get('current_minute') != current_minute:
                    data['current_minute'] = current_minute
                    data['minute_tokens_used'] = 0
                    data['minute_requests'] = 0
                if data.get('current_day') != current_day:
                    data['current_day'] = current_day
                    data['daily_tokens_used'] = 0
                    data['daily_requests'] = 0
                    data['model_usage'] = {}
                return data
    except Exception as e:
        logging.error(f"Error loading token stats: {e}")
    return default_stats.copy()

def save_token_stats(stats):
    try:
        with open(TOKEN_STATS_FILE, 'w', encoding='utf-8') as f:
            json.dump(stats, f, ensure_ascii=False, indent=2)
        return True
    except Exception as e:
        logging.error(f"Error saving token stats: {e}")
        return False

def update_token_stats(tokens_used: int, model: str):
    stats = load_token_stats()
    stats['total_tokens_used'] += tokens_used
    stats['total_requests'] += 1
    stats['minute_tokens_used'] += tokens_used
    stats['minute_requests'] += 1
    stats['daily_tokens_used'] += tokens_used
    stats['daily_requests'] += 1
    if model not in stats['model_usage']:
        stats['model_usage'][model] = 0
    stats['model_usage'][model] += tokens_used
    save_token_stats(stats)
    return stats

def get_token_limits():
    stats = load_token_stats()
    user_settings = load_user_settings()
    minute_limit = user_settings['minute_limit']
    daily_limit = user_settings['daily_limit']
    warning_percentage = user_settings['warning_percentage']
    limits = {
        'minute_limit': minute_limit,
        'daily_limit': daily_limit,
        'warning_percentage': warning_percentage,
        'minute_used': stats['minute_tokens_used'],
        'daily_used': stats['daily_tokens_used'],
    }
    limits['minute_percentage'] = min((limits['minute_used'] / max(1, limits['minute_limit'])) * 100, 100)
    limits['daily_percentage'] = min((limits['daily_used'] / max(1, limits['daily_limit'])) * 100, 100)
    limits['minute_remaining'] = max(0, limits['minute_limit'] - limits['minute_used'])
    limits['daily_remaining'] = max(0, limits['daily_limit'] - limits['daily_used'])
    limits['minute_warning'] = limits['minute_percentage'] >= warning_percentage
    limits['daily_warning'] = limits['daily_percentage'] >= warning_percentage
    current_time = datetime.now()
    next_minute = (current_time.replace(second=0, microsecond=0) + timedelta(minutes=1)).strftime('%H:%M:%S')
    limits['next_reset_minute'] = next_minute
    limits['next_reset_day'] = "00:00:00"
    return limits

def get_usage_breakdown():
    stats = load_token_stats()
    top_models = sorted(
        stats.get('model_usage', {}).items(),
        key=lambda x: x[1],
        reverse=True
    )[:5]
    return {
        'total_tokens': stats['total_tokens_used'],
        'total_requests': stats['total_requests'],
        'minute_tokens': stats['minute_tokens_used'],
        'minute_requests': stats['minute_requests'],
        'daily_tokens': stats['daily_tokens_used'],
        'daily_requests': stats['daily_requests'],
        'top_models': top_models,
        'current_minute': stats['current_minute'],
        'current_day': stats['current_day']
    }

def check_rate_limit():
    limits = get_token_limits()
    if limits['minute_used'] >= limits['minute_limit']:
        return False, f"❌ Minute limit exceeded: {limits['minute_used']}/{limits['minute_limit']}. Reset at {limits['next_reset_minute']}"
    if limits['daily_used'] >= limits['daily_limit']:
        return False, f"❌ Daily limit exceeded: {limits['daily_used']}/{limits['daily_limit']}"
    return True, "✅ Within limits"

def estimate_tokens(text: str) -> int:
    return max(1, int(len(text) / 3.5))

def get_current_groq_key():
    env_key = os.getenv("GROQ_API_KEY")
    if env_key:
        return env_key
    keys = load_api_keys()
    return keys.get('groq', '')

def validate_groq_key(api_key):
    if not api_key or not api_key.startswith('gsk_'):
        return False, "❌ Invalid key format. Must start with 'gsk_'"
    try:
        session = create_session_with_retries()
        response = session.get(
            Config.GROQ_API_URL,
            headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
            timeout=10
        )
        if response.status_code == 200:
            return True, "✅ Key is valid"
        elif response.status_code == 401:
            return False, "❌ Invalid API key"
        else:
            return False, f"❌ API error: {response.status_code}"
    except Exception as e:
        return False, f"❌ Connection error: {str(e)}"

# ============================================================================
# UTILITIES
# ============================================================================
models_cache = {'models': {}, 'last_updated': None}
METRICS = {'total': 0, 'success': 0, 'failed': 0, 'cache_hits': 0, 'api_calls': 0}

def create_session_with_retries():
    session = requests.Session()
    retry = Retry(total=3, backoff_factor=1, status_forcelist=[429, 500, 502, 503, 504])
    adapter = HTTPAdapter(max_retries=retry)
    session.mount('http://', adapter)
    session.mount('https://', adapter)
    return session

def categorize_model(model_id: str) -> str:
    model_lower = model_id.lower()
    if any(exclude in model_lower for exclude in ['tts', 'voice', 'audio', 'whisper', 'distil']):
        return 'exclude'
    if 'llama-3.3-70b' in model_lower:
        return '🚀 Llama 3.3 70B'
    elif 'llama-4' in model_lower:
        return '🔥 Llama 4' 
    elif 'gpt-oss' in model_lower:
        return '🤖 OpenAI OSS'
    elif 'llama-3.2' in model_lower:
        return '📱 Llama 3.2'
    elif 'llama-3.1-8b' in model_lower or '8b-instant' in model_lower:
        return '⚡ Fast (8B)'
    elif 'llama-3.1' in model_lower:
        return '🦙 Llama 3.1'
    elif 'qwen' in model_lower:
        return '🐉 Qwen'
    elif 'kimi' in model_lower or 'moonshot' in model_lower:
        return '🌙 Kimi'
    elif 'mixtral' in model_lower:
        return '🎯 Mixtral'
    elif 'gemma' in model_lower:
        return '💎 Gemma'
    else:
        return '📦 Other'

def create_display_name(model_id: str) -> str:
    parts = model_id.replace('-', ' ').replace('/', ' / ').title()
    if 'preview' in model_id.lower(): parts += ' 🔬'
    if 'vision' in model_id.lower(): parts += ' 👁️'
    return parts

def get_dynamic_models() -> Dict:
    global models_cache
    api_key = get_current_groq_key()
    if not api_key:
        logging.error("❌ Groq API key not set")
        return {}
    if (models_cache['last_updated'] and 
        models_cache['models'] and
        (datetime.now() - models_cache['last_updated']).seconds < Config.CACHE_DURATION):
        METRICS['cache_hits'] += 1
        return models_cache['models']
    try:
        METRICS['api_calls'] += 1
        session = create_session_with_retries()
        response = session.get(Config.GROQ_API_URL, headers={"Authorization": f"Bearer {api_key}"}, timeout=30)
        if response.status_code == 200:
            data = response.json()
            categorized = {}
            for model in data.get('data', []):
                model_id = model['id']
                category = categorize_model(model_id)
                if category == 'exclude':
                    continue
                display_name = create_display_name(model_id)
                if category not in categorized:
                    categorized[category] = {}
                categorized[category][model_id] = display_name
            models_cache['models'] = categorized
            models_cache['last_updated'] = datetime.now()
            total = sum(len(m) for m in categorized.values())
            logging.info(f"✅ Loaded {total} text models (TTS excluded)")
            return categorized
        else:
            logging.error(f"❌ API error: {response.status_code}")
            return {}
    except Exception as e:
        logging.error(f"❌ Error fetching models: {e}")
        return {}

def get_all_models() -> tuple:
    all_categorized = get_dynamic_models()
    all_flat = {}
    for category, models in all_categorized.items():
        for model_id, display_name in models.items():
            all_flat[model_id] = display_name
    priority = [
        '🤖 OpenAI OSS',
        '🚀 Llama 3.3 70B',
        '🔥 Llama 4',
        '🦙 Llama 3.1',
        '⚡ Fast (8B)',
        '📱 Llama 3.2',
        '🐉 Qwen',
        '🌙 Kimi',
        '🎯 Mixtral',
        '💎 Gemma',
        '📦 Other'
    ]
    sorted_categorized = {}
    for cat in priority:
        if cat in all_categorized and all_categorized[cat]:
            sorted_categorized[cat] = all_categorized[cat]
    for cat, models in all_categorized.items():
        if cat not in sorted_categorized:
            sorted_categorized[cat] = models
    return sorted_categorized, all_flat

def get_default_model():
    _, flat_models = get_all_models()
    priority = [
        'openai/gpt-oss-120b',
        'llama-3.3-70b-versatile',
        'meta-llama/llama-4-maverick-17b-128e-instruct',
        'llama-3.1-8b-instant',
    ]
    for model in priority:
        if model in flat_models:
            logging.info(f"🎯 Default model: {model}")
            return model
    return list(flat_models.keys())[0] if flat_models else 'llama-3.1-8b-instant'

def get_recommended_models():
    _, flat_models = get_all_models()
    recommended = [
        ('openai/gpt-oss-120b', '🥇 GPT-OSS 120B (Best)'),
        ('llama-3.3-70b-versatile', '🥈 Llama 3.3 70B (Powerful)'),
        ('meta-llama/llama-4-maverick-17b-128e-instruct', '🥉 Llama 4 Maverick (New)'),
        ('llama-3.1-8b-instant', '⚡ Llama 3.1 8B (Fast)'),
    ]
    return [(model, name) for model, name in recommended if model in flat_models]

def validate_input(task: str, model: str, available_models: Dict) -> List[str]:
    errors = []
    if not task or len(task.strip()) < Config.MIN_TASK_LENGTH:
        errors.append(f"Task too short (min {Config.MIN_TASK_LENGTH} chars)")
    if len(task) > Config.MAX_TASK_LENGTH:
        errors.append(f"Task too long (max {Config.MAX_TASK_LENGTH} chars)")
    if model not in available_models:
        errors.append("Invalid model")
    return errors

def sanitize_input(text: str) -> str:
    if not text: return ""
    text = html.escape(text)
    words = text.split()
    return ' '.join(w if len(w) < 100 else w[:100] for w in words)

# ============================================================================
# HTML TEMPLATE (ENGLISH ONLY)
# ============================================================================
HTML = '''<!DOCTYPE html>
<html><head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>🚀 Groq Optimizer v5 Ultimate</title>
<style>
*{margin:0;padding:0;box-sizing:border-box}
body{font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif;background:linear-gradient(135deg,#667eea,#764ba2);min-height:100vh;padding:20px}
.container{max-width:1200px;margin:0 auto}
.card{background:#fff;padding:30px;border-radius:16px;box-shadow:0 10px 40px rgba(0,0,0,.3);margin:20px 0}
h1{color:#333;text-align:center;font-size:2.5em;margin-bottom:10px}
h2{color:#f97316;margin:25px 0 15px;font-size:1.8em}
.subtitle{text-align:center;color:#666;margin-bottom:30px}
.badge{display:inline-block;padding:6px 14px;background:linear-gradient(135deg,#10b981,#059669);color:#fff;border-radius:20px;font-size:13px;font-weight:600;margin-left:10px}
.badge.ultimate{background:linear-gradient(135deg,#f97316,#ea580c)}
.nav{display:flex;gap:10px;margin-bottom:25px;flex-wrap:wrap}
.nav a{display:block;padding:14px 28px;background:#f3f4f6;border-radius:10px;text-decoration:none;color:#333;font-weight:600;transition:.2s;border:2px solid transparent}
.nav a:hover{background:#e5e7eb;border-color:#667eea}
.nav a.active{background:linear-gradient(135deg,#f97316,#ea580c);color:#fff}
.model-selector{margin:20px 0}
.model-select-compact{width:100%;padding:14px 16px;border:2px solid #e0e0e0;border-radius:10px;font-size:15px;background:#fff;cursor:pointer;transition:.2s}
.model-select-compact:focus{outline:none;border-color:#667eea;box-shadow:0 0 0 4px rgba(102,126,234,.1)}
.model-select-compact:hover{border-color:#667eea}
.recommended-models{margin:15px 0}
.rec-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:12px;margin:15px 0}
.rec-card{padding:15px;background:linear-gradient(135deg,#fef3c720,#fed7aa20);border-radius:10px;border:2px solid #f9731640;text-align:center;transition:.2s;cursor:pointer}
.rec-card:hover{border-color:#f97316;background:linear-gradient(135deg,#fef3c740,#fed7aa40);transform:translateY(-2px)}
.rec-card h3{font-size:14px;margin-bottom:6px;color:#92400e;font-weight:600}
.rec-card p{font-size:12px;color:#78350f}
.rec-card.active{background:linear-gradient(135deg,#f97316,#ea580c);border-color:#f97316}
.rec-card.active h3,.rec-card.active p{color:#fff}
.model-selector-advanced{margin:20px 0}
.advanced-toggle{display:flex;align-items:center;gap:10px;padding:12px 16px;background:#f8fafc;border:2px solid #e2e8f0;border-radius:10px;cursor:pointer;font-weight:600;color:#4a5568}
.advanced-toggle:hover{background:#edf2f7}
.advanced-content{display:none;margin-top:15px;padding:20px;background:#f8fafc;border-radius:12px;border:2px solid #e2e8f0}
.model-category{margin:15px 0}
.category-header{padding:12px 16px;background:linear-gradient(135deg,#667eea,#764ba2);color:#fff;border-radius:8px;margin-bottom:10px;font-weight:600;display:flex;justify-content:space-between}
.model-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(300px,1fr));gap:10px}
.model-option{padding:14px 18px;background:#f9fafb;border:2px solid #e0e0e0;border-radius:10px;cursor:pointer;transition:.2s}
.model-option:hover{border-color:#667eea;background:#eff6ff}
input[type="radio"]:checked + .model-option{border-color:#f97316;background:linear-gradient(135deg,#fef3c720,#fed7aa40);font-weight:600}
.model-option small{display:block;color:#666;font-size:11px;margin-top:4px}
.token-monitor{margin:20px 0;padding:20px;background:#f8fafc;border-radius:12px;border:2px solid #e2e8f0}
.progress-container{margin:15px 0}
.progress-bar{width:100%;height:20px;background:#e2e8f0;border-radius:10px;overflow:hidden;margin:5px 0}
.progress-fill{height:100%;border-radius:10px;transition:width 0.3s ease}
.progress-low{background:linear-gradient(135deg,#10b981,#059669)}
.progress-medium{background:linear-gradient(135deg,#f59e0b,#d97706)}
.progress-high{background:linear-gradient(135deg,#ef4444,#dc2626)}
.progress-label{display:flex;justify-content:space-between;font-size:14px;color:#666;margin-bottom:5px}
.token-stats{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:15px;margin:15px 0}
.token-stat{padding:15px;background:#fff;border-radius:8px;border:1px solid #e2e8f0;text-align:center}
.token-value{font-size:24px;font-weight:700;color:#f97316}
.token-label{font-size:12px;color:#666;margin-top:5px}
.usage-breakdown{margin-top:20px}
.usage-item{display:flex;justify-content:space-between;padding:8px 0;border-bottom:1px solid #f1f5f9}
.usage-item:last-child{border-bottom:none}
.limit-warning{padding:10px;background:#fef3c7;border:1px solid #f59e0b;border-radius:6px;margin:10px 0}
.limit-critical{padding:10px;background:#fee2e2;border:1px solid #ef4444;border-radius:6px;margin:10px 0}
.limit-settings{margin:20px 0;padding:20px;background:#f0f9ff;border-radius:12px;border:2px solid #bae6fd}
.setting-group{margin:15px 0}
.setting-label{display:block;margin-bottom:8px;font-weight:600;color:#0369a1}
.setting-input{width:100%;padding:10px 12px;border:2px solid #bae6fd;border-radius:8px;font-size:14px}
.setting-input:focus{outline:none;border-color:#0284c7}
.setting-hint{font-size:12px;color:#64748b;margin-top:5px}
.api-key-form{margin:20px 0;padding:20px;background:#f8fafc;border-radius:12px;border:2px solid #e2e8f0}
.api-key-input{width:100%;padding:12px 16px;border:2px solid #cbd5e0;border-radius:8px;font-family:monospace;font-size:14px;margin:10px 0}
.api-key-input:focus{outline:none;border-color:#4299e1;box-shadow:0 0 0 3px rgba(66,153,225,.1)}
.key-status{padding:10px;border-radius:6px;margin:10px 0;font-size:14px}
.key-status.valid{background:#c6f6d5;color:#22543d;border:1px solid #48bb78}
.key-status.invalid{background:#fed7d7;color:#742a2a;border:1px solid #f56565}
.key-status.empty{background:#edf2f7;color:#4a5568;border:1px solid #cbd5e0}
label{display:block;margin:20px 0 10px;font-weight:600;color:#333;font-size:16px}
textarea{width:100%;padding:16px;border:2px solid #e0e0e0;border-radius:12px;font-size:15px;font-family:inherit;min-height:200px;resize:vertical;line-height:1.7}
textarea:focus{outline:none;border-color:#667eea;box-shadow:0 0 0 4px rgba(102,126,234,.1)}
button,button.primary{width:100%;padding:20px;background:linear-gradient(135deg,#f97316,#ea580c);color:#fff;border:none;border-radius:12px;font-size:18px;font-weight:700;cursor:pointer;margin-top:15px;transition:.3s}
button:hover{transform:translateY(-2px);box-shadow:0 6px 20px rgba(249,115,22,.4)}
button.secondary{background:linear-gradient(135deg,#6366f1,#4f46e5)}
button.danger{background:linear-gradient(135deg,#ef4444,#dc2626)}
.btn-small{width:auto;padding:10px 20px;font-size:14px;margin:5px}
.result{background:#f5f5f5;padding:25px;border-radius:12px;white-space:pre-wrap;word-wrap:break-word;font-family:'SF Mono',Monaco,monospace;font-size:13px;line-height:1.8;max-height:600px;overflow-y:auto;border:1px solid #e0e0e0;margin:20px 0}
.stats{display:grid;grid-template-columns:repeat(4,1fr);gap:15px;margin:20px 0}
.stat{text-align:center;padding:18px;background:#fff;border-radius:10px;border:1px solid #e0e0e0}
.stat-value{font-size:28px;font-weight:700;color:#f97316}
.stat-label{font-size:12px;color:#666;margin-top:5px}
.history-item{padding:20px;margin:15px 0;background:#f9fafb;border-left:4px solid #667eea;border-radius:10px;transition:.2s}
.history-item:hover{background:#eff6ff;transform:translateX(3px)}
.history-header{display:flex;justify-content:space-between;margin-bottom:10px;flex-wrap:wrap;gap:10px}
.history-model{font-weight:600;color:#f97316}
.history-date{font-size:12px;color:#999}
.history-task{color:#666;margin-bottom:8px}
.history-stats{font-size:12px;color:#999}
.setting{margin:25px 0;padding:20px;background:#f9fafb;border-radius:12px;border:2px solid #e0e0e0}
.preset-btn{padding:10px 20px;background:#fff;border:2px solid #e0e0e0;border-radius:8px;cursor:pointer;font-size:14px;transition:.2s;margin:5px}
.preset-btn:hover{border-color:#667eea;background:#eff6ff}
.pagination{display:flex;justify-content:center;gap:10px;margin:20px 0;flex-wrap:wrap}
.pagination button{padding:10px 16px;border:2px solid #e0e0e0;background:#fff;border-radius:8px;cursor:pointer;transition:.2s}
.pagination button:hover{background:#f3f4f6}
.pagination button.active{background:#f97316;color:#fff;border-color:#f97316}
.search-box{position:relative;margin:20px 0}
.search-box input{width:100%;padding:12px 45px 12px 16px;border:2px solid #e0e0e0;border-radius:10px;font-size:15px}
.search-icon{position:absolute;right:15px;top:50%;transform:translateY(-50%);color:#999}
.info{padding:16px;border-left:4px solid;background:#ecfdf5;border-radius:8px;margin:20px 0;line-height:1.6}
.info.success{background:#dcfce7;border-color:#22c55e;color:#065f46}
.info.warning{background:#fef3c7;border-color:#f59e0b;color:#92400e}
.info.error{background:#fee2e2;border-color:#ef4444;color:#991b1b}
.loading{display:none;text-align:center;padding:40px;background:#f8fafc;border-radius:12px;margin:20px 0}
.loading-spinner{width:40px;height:40px;border:4px solid #f3f4f6;border-top:4px solid #f97316;border-radius:50%;animation:spin 1s linear infinite;margin:0 auto 20px}
@keyframes spin{0%{transform:rotate(0)}100%{transform:rotate(360deg)}}
@media(max-width:768px){
.stats{grid-template-columns:1fr 1fr}
.model-grid{grid-template-columns:1fr}
.nav{flex-direction:column}
.token-stats{grid-template-columns:1fr}
.rec-grid{grid-template-columns:1fr}
}
</style>
</head><body>
<div class="container">
<div class="card">
<h1>🚀 Groq Optimizer v5 Ultimate</h1>
<div class="subtitle">
Ultimate v5 <span class="badge ultimate">GPT-OSS Priority</span>
</div>
<div class="nav">
<a href="/?page=generate" class="{{ 'active' if page == 'generate' else '' }}">🎯 Generate</a>
<a href="/?page=history" class="{{ 'active' if page == 'history' else '' }}">📚 History ({{ history|length }})</a>
<a href="/?page=tokens" class="{{ 'active' if page == 'tokens' else '' }}">📊 Tokens</a>
<a href="/?page=api_keys" class="{{ 'active' if page == 'api_keys' else '' }}">🔑 API Keys</a>
<a href="/?page=settings" class="{{ 'active' if page == 'settings' else '' }}">⚙️ Settings</a>
</div>
{% if error_message %}
<div class="info error">{{ error_message }}</div>
{% endif %}
{% if page == 'generate' and show_limit_warning %}
<div class="{{ 'limit-critical' if limit_critical else 'limit-warning' }}">
⚠️ <strong>Warning:</strong> {{ warning_message }}
<a href="/?page=tokens" style="color:#ea580c;font-weight:600">Details →</a>
</div>
{% endif %}
{% if page == 'generate' %}
<div class="section">
{% if not has_valid_key %}
<div class="info warning">
🔑 <strong>API key not configured!</strong> Go to <a href="/?page=api_keys" style="color:#ea580c;font-weight:600">API Keys</a> to add your Groq key.
</div>
{% endif %}
{% if result %}
<div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:20px;flex-wrap:wrap;gap:15px">
<h2 style="margin:0">✨ Result</h2>
<div style="display:flex;gap:10px;flex-wrap:wrap">
<button type="button" onclick="copyResult()" class="btn-small secondary">📋 Copy</button>
<button type="button" onclick="exportResult('md')" class="btn-small secondary">💾 .md</button>
<button type="button" onclick="exportResult('txt')" class="btn-small secondary">📄 .txt</button>
</div>
</div>
<div class="stats">
<div class="stat"><span class="stat-value">{{ result|length }}</span><span class="stat-label">Characters</span></div>
<div class="stat"><span class="stat-value">{{ result.split()|length }}</span><span class="stat-label">Words</span></div>
<div class="stat"><span class="stat-value">{{ estimated_tokens }}</span><span class="stat-label">Tokens</span></div>
<div class="stat"><span class="stat-value">{{ result.count('\
')+1 }}</span><span class="stat-label">Lines</span></div>
</div>
<div class="result" id="resultText">{{ result }}</div>
<hr style="margin:30px 0;border:none;border-top:2px solid #e0e0e0">
{% endif %}
<form method="POST" id="promptForm" onsubmit="showLoading()">
<input type="hidden" name="page" value="generate">
{% if models and has_valid_key %}
<div class="model-selector">
<label>🤖 Model:</label>
<select name="model" class="model-select-compact" id="modelSelect" onchange="updateSelectedModel()">
<option value="">Select model...</option>
{% for category, category_models in models.items() %}
<optgroup label="{{ category }}">
{% for model_id, model_name in category_models.items() %}
<option value="{{ model_id }}" {% if model_id == default_model %}selected{% endif %}>{{ model_name }}</option>
{% endfor %}
</optgroup>
{% endfor %}
</select>
<div class="recommended-models">
<label>🚀 Recommended models:</label>
<div class="rec-grid" id="recommendedModels">
{% for model_id, model_name in recommended_models %}
<div class="rec-card" onclick="selectRecommendedModel('{{ model_id }}', '{{ model_name }}')" id="rec-{{ model_id }}">
<h3>{{ model_name.split('(')[0]|trim }}</h3>
<p>{{ model_name.split('(')[1]|replace(')', '')|trim if '(' in model_name else '' }}</p>
</div>
{% endfor %}
</div>
</div>
<div class="model-selector-advanced">
<div class="advanced-toggle" onclick="toggleAdvancedModels()">
📦 All models ({{ total_models }})
<span id="advancedArrow">▼</span>
</div>
<div class="advanced-content" id="advancedModels">
{% for category, category_models in models.items() %}
<div class="model-category">
<div class="category-header">
<span>{{ category }}</span>
<span style="font-size:12px;opacity:0.9">{{ category_models|length }}</span>
</div>
<div class="model-grid">
{% for model_id, model_name in category_models.items() %}
<label style="margin:0">
<input type="radio" name="model_advanced" value="{{ model_id }}" {% if model_id == default_model %}checked{% endif %} style="display:none" onchange="selectAdvancedModel('{{ model_id }}')">
<div class="model-option">
<strong>{{ model_name }}</strong>
<small>{{ model_id }}</small>
</div>
</label>
{% endfor %}
</div>
</div>
{% endfor %}
</div>
</div>
</div>
<label for="task">📝 Enter your prompt:</label>
<textarea name="task" id="task" required placeholder="Describe your task for AI...">{{ task if task else '' }}</textarea>
<div class="info">
⚙️ Settings: Temp {{ temperature }} | Tokens {{ max_tokens }}
</div>
<button type="submit" class="primary" {% if not has_valid_key %}disabled{% endif %}>🚀 Generate</button>
{% else %}
<div class="info warning">
🤖 <strong>Models unavailable</strong>. Add an API key in <a href="/?page=api_keys" style="color:#ea580c;font-weight:600">API Keys</a>.
</div>
{% endif %}
</form>
</div>
{% endif %}
{% if page == 'tokens' %}
<div class="section">
<h2>📊 Rate Limits Monitoring</h2>
<div class="token-monitor">
<h3>🔐 Configurable Limits</h3>
<div class="limit-settings">
<h4>⚙️ Set Your Limits</h4>
<form method="POST">
<input type="hidden" name="page" value="tokens">
<input type="hidden" name="update_limits" value="1">
<div style="display:grid;grid-template-columns:1fr 1fr;gap:20px">
<div class="setting-group">
<label class="setting-label">⏱️ Minute Limit</label>
<input type="number" name="minute_limit" value="{{ user_settings.minute_limit }}" 
       class="setting-input" min="100" max="100000" step="100">
<div class="setting-hint">Tokens per minute (Groq: 6,000)</div>
</div>
<div class="setting-group">
<label class="setting-label">📅 Daily Limit</label>
<input type="number" name="daily_limit" value="{{ user_settings.daily_limit }}" 
       class="setting-input" min="1000" max="1000000" step="1000">
<div class="setting-hint">Tokens per day (Groq: 500,000)</div>
</div>
</div>
<div class="setting-group">
<label class="setting-label">⚠️ Warning at</label>
<input type="number" name="warning_percentage" value="{{ user_settings.warning_percentage }}" 
       class="setting-input" min="10" max="100" step="5">
<div class="setting-hint">% of limit</div>
</div>
<button type="submit" class="btn-small primary" style="margin-top:15px">💾 Save Limits</button>
</form>
</div>
<div class="progress-container">
<div class="progress-label">
<span>⏱️ Minute Limit (Reset at: {{ token_limits.next_reset_minute }})</span>
<span>{{ "{:,}".format(token_limits.minute_used) }} / {{ "{:,}".format(token_limits.minute_limit) }}</span>
</div>
<div class="progress-bar">
<div class="progress-fill {{ token_limits.minute_progress_class }}" style="width: {{ token_limits.minute_percentage }}%"></div>
</div>
<div class="progress-label">
<span>Tokens remaining: {{ "{:,}".format(token_limits.minute_remaining) }}</span>
<span>{{ token_limits.minute_percentage|round(1) }}%</span>
</div>
</div>
<div class="progress-container">
<div class="progress-label">
<span>📅 Daily Limit (Reset at: {{ token_limits.next_reset_day }})</span>
<span>{{ "{:,}".format(token_limits.daily_used) }} / {{ "{:,}".format(token_limits.daily_limit) }}</span>
</div>
<div class="progress-bar">
<div class="progress-fill {{ token_limits.daily_progress_class }}" style="width: {{ token_limits.daily_percentage }}%"></div>
</div>
<div class="progress-label">
<span>Tokens remaining: {{ "{:,}".format(token_limits.daily_remaining) }}</span>
<span>{{ token_limits.daily_percentage|round(1) }}%</span>
</div>
</div>
{% if token_limits.minute_warning or token_limits.daily_warning %}
<div class="limit-warning">
⚠️ <strong>Near limit!</strong> 
{% if token_limits.minute_warning %}Minute limit ({{ token_limits.minute_percentage|round(1) }}%){% endif %}
{% if token_limits.minute_warning and token_limits.daily_warning %} and {% endif %}
{% if token_limits.daily_warning %}Daily limit ({{ token_limits.daily_percentage|round(1) }}%){% endif %}
</div>
{% endif %}
<div class="token-stats">
<div class="token-stat">
<div class="token-value">{{ "{:,}".format(usage_breakdown.total_requests) }}</div>
<div class="token-label">Total requests</div>
</div>
<div class="token-stat">
<div class="token-value">{{ "{:,}".format(usage_breakdown.total_tokens) }}</div>
<div class="token-label">Total tokens</div>
</div>
<div class="token-stat">
<div class="token-value">{{ "{:,}".format(usage_breakdown.minute_requests) }}</div>
<div class="token-label">Requests this minute</div>
</div>
<div class="token-stat">
<div class="token-value">{{ "{:,}".format(usage_breakdown.daily_requests) }}</div>
<div class="token-label">Requests today</div>
</div>
</div>
<div style="display:grid;grid-template-columns:1fr 1fr;gap:20px;margin:20px 0">
<div>
<h3>🏆 Top models</h3>
<div class="usage-breakdown">
{% for model, tokens in usage_breakdown.top_models %}
<div class="usage-item">
<span>{{ model.split('/')[-1] }}</span>
<span style="font-weight:600">{{ "{:,}".format(tokens) }}</span>
</div>
{% endfor %}
</div>
</div>
<div>
<h3>ℹ️ Usage</h3>
<div class="usage-breakdown">
<div class="usage-item">
<span>Average/request</span>
<span style="font-weight:600">{{ "{:,}".format(avg_tokens_per_request|int) }}</span>
</div>
<div class="usage-item">
<span>Tokens this minute</span>
<span style="font-weight:600">{{ "{:,}".format(usage_breakdown.minute_tokens) }}</span>
</div>
<div class="usage-item">
<span>Tokens today</span>
<span style="font-weight:600">{{ "{:,}".format(usage_breakdown.daily_tokens) }}</span>
</div>
<div class="usage-item">
<span>Total tokens</span>
<span style="font-weight:600">{{ "{:,}".format(usage_breakdown.total_tokens) }}</span>
</div>
</div>
</div>
</div>
<button onclick="resetTokenStats()" class="btn-small danger">🔄 Reset Statistics</button>
<small style="display:block;color:#666;margin-top:10px">Statistics auto-reset every minute/day</small>
</div>
</div>
{% endif %}
{% if page == 'api_keys' %}
<div class="section">
<h2>🔑 API Keys Management</h2>
<div class="api-key-form">
<h3>🔐 Groq API Key</h3>
<p style="color:#666;margin-bottom:15px;font-size:14px">
You need a Groq API key to use the models. Get one at <a href="https://console.groq.com" target="_blank" style="color:#f97316">console.groq.com</a>
</p>
<form method="POST" id="apiKeyForm">
<input type="hidden" name="page" value="api_keys">
<input type="hidden" name="save_api_key" value="1">
<label for="groq_api_key">Groq API Key:</label>
<input type="password" name="groq_api_key" id="groq_api_key" 
       value="{{ current_groq_key }}" placeholder="gsk_xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx"
       class="api-key-input" oninput="validateKey()">
<div id="keyStatus" class="key-status {{ key_status_class }}">
{{ key_status_message }}
</div>
<div style="display:flex;gap:10px;margin-top:15px;flex-wrap:wrap">
<button type="submit" class="btn-small primary">💾 Save Key</button>
<button type="button" onclick="toggleKeyVisibility()" class="btn-small secondary">👁️ Show/Hide</button>
<button type="button" onclick="clearKey()" class="btn-small danger">🗑️ Clear</button>
<button type="button" onclick="testKey()" class="btn-small secondary">🧪 Test Key</button>
</div>
</form>
</div>
<div class="info success" style="margin-top:20px">
💡 <strong>How to get key:</strong><br>
1. Go to <a href="https://console.groq.com" target="_blank" style="color:#059669">Groq Cloud</a><br>
2. Sign up (via Google/GitHub)<br>
3. Create a new key in API Keys<br>
4. Paste it above
</div>
</div>
{% endif %}
{% if page == 'history' %}
<div class="section">
<h2>📚 History</h2>
{% if history %}
<div class="search-box">
<input type="text" id="searchHistory" placeholder="🔍 Search..." onkeyup="filterHistory()">
<span class="search-icon">🔍</span>
</div>
<div class="info success">Total: {{ history|length }}</div>
<div id="historyList">
{% for item in paginated_history %}
<div class="history-item">
<div class="history-header">
<div class="history-model">🤖 {{ item.model }}</div>
<div class="history-date">📅 {{ item.date }}</div>
</div>
<div class="history-task">{{ item.task }}</div>
<div class="history-stats">📊 {{ item.chars }} Characters, ~{{ item.tokens }} Tokens</div>
</div>
{% endfor %}
</div>
{% if total_pages > 1 %}
<div class="pagination">
{% for p in range(1, total_pages + 1) %}
<button onclick="location.href='/?page=history&page_num={{ p }}'" class="{{ 'active' if p == current_page else '' }}">{{ p }}</button>
{% endfor %}
</div>
{% endif %}
<form method="POST" style="margin-top:25px">
<input type="hidden" name="clear_history" value="1">
<button type="submit" class="danger">🗑️ Clear history</button>
</form>
{% else %}
<div style="text-align:center;padding:60px;color:#999">
<div style="font-size:64px;margin-bottom:20px">📭</div>
<div style="font-size:18px;font-weight:600">History is empty</div>
</div>
{% endif %}
</div>
{% endif %}
{% if page == 'settings' %}
<div class="section">
<h2>⚙️ Settings</h2>
{% if saved %}
<div class="info success">✅ Saved!</div>
{% endif %}
<form method="POST">
<input type="hidden" name="page" value="settings">
<input type="hidden" name="save_settings" value="1">
<div class="setting">
<label>🌡️ Temperature <span style="color:#f97316;font-size:18px;margin-left:10px" id="tempValue">{{ temperature }}</span></label>
<input type="range" name="temperature" min="0" max="20" value="{{ (temperature * 10)|int }}" 
oninput="document.getElementById('tempValue').textContent = (this.value/10).toFixed(1)">
<div style="font-size:13px;color:#666;margin-top:8px">
<strong>0.0-0.5:</strong> Precise | <strong>0.6-1.0:</strong> Balanced | <strong>1.1-2.0:</strong> Creative
</div>
<div style="display:flex;gap:8px;margin-top:10px;flex-wrap:wrap">
<button type="button" onclick="setTemp(3)" class="preset-btn">📐 0.3</button>
<button type="button" onclick="setTemp(7)" class="preset-btn">⚖️ 0.7</button>
<button type="button" onclick="setTemp(12)" class="preset-btn">🎨 1.2</button>
</div>
</div>
<div class="setting">
<label>📏 Max Tokens <span style="color:#f97316;font-size:18px;margin-left:10px" id="tokensValue">{{ max_tokens }}</span></label>
<input type="range" name="max_tokens" min="1000" max="16000" step="1000" value="{{ max_tokens }}"
oninput="document.getElementById('tokensValue').textContent = this.value">
<div style="font-size:13px;color:#666;margin-top:8px">
<strong>1K-3K:</strong> Brief | <strong>4K-8K:</strong> Medium | <strong>9K-16K:</strong> Detailed
</div>
<div style="display:flex;gap:8px;margin-top:10px;flex-wrap:wrap">
<button type="button" onclick="setTokens(2000)" class="preset-btn">⚡ 2K</button>
<button type="button" onclick="setTokens(8000)" class="preset-btn">📝 8K</button>
<button type="button" onclick="setTokens(16000)" class="preset-btn">📖 16K</button>
</div>
</div>
<button type="submit" class="primary">💾 Save Settings</button>
</form>
<div style="margin-top:30px">
<h3 style="margin-bottom:15px">🔄 Models</h3>
<button type="button" onclick="refreshModels()" class="secondary">🔄 Refresh</button>
<div id="refreshStatusSettings" style="margin-top:15px"></div>
</div>
</div>
{% endif %}
<div style="margin-top: 40px; padding: 25px; background: linear-gradient(135deg, #f8fafc, #e2e8f0); border-radius: 12px; border: 2px solid #e2e8f0; text-align: center;">
    <div style="display: grid; grid-template-columns: repeat(auto-fit, minmax(250px, 1fr)); gap: 20px; margin-bottom: 20px;">
        <div>
            <h4 style="color: #f97316; margin-bottom: 10px;">👨‍💻 Author</h4>
            <p style="color: #4a5568; font-weight: 600;">Ivan Pashkovski</p>
            <p style="color: #718096; font-size: 14px;">Full-Stack Developer</p>
        </div>
        <div>
            <h4 style="color: #f97316; margin-bottom: 10px;">📞 Phones</h4>
            <p style="color: #4a5568; font-weight: 600;">+375(029) 390-07-16</p>
        </div>
        <div>
            <h4 style="color: #f97316; margin-bottom: 10px;">📧 Email</h4>
            <p style="color: #4a5568; font-weight: 600;">iva181965@gmail.com</p>
        </div>
    </div>
    <div style="border-top: 1px solid #cbd5e0; padding-top: 15px;">
        <p style="color: #718096; font-size: 14px;">
            © 2025 Groq Optimizer v5 Ultimate. All rights reserved.
        </p>
    </div>
</div>
</div>
</div>
<script>
function selectRecommendedModel(modelId, modelName) {
document.getElementById('modelSelect').value = modelId;
document.querySelectorAll('.rec-card').forEach(card => card.classList.remove('active'));
document.getElementById('rec-' + modelId).classList.add('active');
document.querySelectorAll('input[name="model_advanced"]').forEach(radio => { radio.checked = radio.value === modelId; });
}
function selectAdvancedModel(modelId) {
document.getElementById('modelSelect').value = modelId;
document.querySelectorAll('.rec-card').forEach(card => card.classList.remove('active'));
const recCard = document.getElementById('rec-' + modelId);
if (recCard) recCard.classList.add('active');
}
function updateSelectedModel() {
const sel = document.getElementById('modelSelect').value;
if (sel) selectAdvancedModel(sel);
}
function toggleAdvancedModels() {
const c = document.getElementById('advancedModels');
const a = document.getElementById('advancedArrow');
if (c.style.display === 'block') {
    c.style.display = 'none'; a.textContent = '▼';
} else {
    c.style.display = 'block'; a.textContent = '▲';
}
}
function showLoading(){document.getElementById('loading').style.display='block'}
function copyResult(){
const t=document.getElementById('resultText');
if(!t)return;
navigator.clipboard.writeText(t.innerText).then(()=>alert('✅ Copied!'));
}
function exportResult(fmt){
const t=document.getElementById('resultText');
if(!t)return;
const blob=new Blob([t.innerText],{type:'text/plain'});
const url=URL.createObjectURL(blob);
const a=document.createElement('a');
a.href=url;
a.download='prompt_'+Date.now()+'.'+fmt;
a.click();
URL.revokeObjectURL(url);
alert('✅ Exported!');
}
async function resetTokenStats(){
if(!confirm('Are you sure you want to reset token stats?')) return;
try{
const res=await fetch('/reset-token-stats',{method:'POST'});
if(res.ok){alert('✅ Reset');location.reload();}else{alert('❌ Failed');}
}catch(e){alert('❌ Error: '+e.message);}
}
function setTemp(v){
document.querySelector('[name="temperature"]').value=v;
document.getElementById('tempValue').textContent=(v/10).toFixed(1);
}
function setTokens(v){
document.querySelector('[name="max_tokens"]').value=v;
document.getElementById('tokensValue').textContent=v;
}
function filterHistory(){
const f=document.getElementById('searchHistory').value.toLowerCase();
const items=document.getElementsByClassName('history-item');
for(let i of items) i.style.display = i.textContent.toLowerCase().includes(f)?'block':'none';
}
async function refreshModels(){
const btn=event.target;
const status=document.getElementById('refreshStatusSettings');
if(!status)return;
btn.disabled=true; btn.textContent='⏳ Loading...';
status.innerHTML='<div class="info">🔄 Refreshing...</div>';
try{
const res=await fetch('/refresh-models');
const data=await res.json();
if(data.success){
status.innerHTML=`<div class="info success">✅ ${data.total_models} models<br><small>Reloading in 2s...</small></div>`;
setTimeout(()=>location.reload(),2000);
}else{throw new Error(data.error||'Error');}
}catch(e){status.innerHTML='<div class="info error">❌ '+e.message+'</div>';}
finally{btn.disabled=false; btn.textContent='🔄 Refresh';}
}
function toggleKeyVisibility(){
const i=document.getElementById('groq_api_key');
i.type=i.type==='password'?'text':'password';
}
function clearKey(){
document.getElementById('groq_api_key').value='';
validateKey();
}
async function testKey(){
const key=document.getElementById('groq_api_key').value;
if(!key){alert('Enter API key to test');return;}
const btn=event.target;
btn.disabled=true; btn.textContent='⏳ Testing...';
try{
const res=await fetch('/test-api-key',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({api_key:key})});
const r=await res.json();
const s=document.getElementById('keyStatus');
if(r.valid){s.className='key-status valid';s.innerHTML='✅ '+r.message;}else{s.className='key-status invalid';s.innerHTML='❌ '+r.message;}
}catch(e){document.getElementById('keyStatus').innerHTML='❌ Test error: '+e.message;}
finally{btn.disabled=false;btn.textContent='🧪 Test Key';}
}
function validateKey(){
const k=document.getElementById('groq_api_key').value;
const s=document.getElementById('keyStatus');
if(!k){s.className='key-status empty';s.innerHTML='🔒 Enter API key';return;}
if(k.startsWith('gsk_')&&k.length>30){s.className='key-status valid';s.innerHTML='✅ Valid format';}
else{s.className='key-status invalid';s.innerHTML='❌ Invalid format';}
}
document.addEventListener('DOMContentLoaded',function(){
validateKey();
const sel = document.getElementById('modelSelect').value;
if (sel) {
    const card = document.getElementById('rec-' + sel);
    if (card) card.classList.add('active');
}
});
</script>
</body></html>'''

# ============================================================================
# ROUTES
# ============================================================================
@app.route('/', methods=['GET', 'POST'])
def index():
    try:
        page = request.args.get('page', 'generate')
        result = None
        task = ""
        error_message = None
        estimated_tokens = 0

        user_settings = load_user_settings()
        temperature = float(request.cookies.get('temperature', '0.7'))
        max_tokens = int(request.cookies.get('max_tokens', '8000'))

        api_keys = load_api_keys()
        current_groq_key = api_keys.get('groq', '')
        has_valid_key = bool(current_groq_key and current_groq_key.startswith('gsk_'))

        if has_valid_key:
            categorized_models, flat_models = get_all_models()
            default_model = get_default_model()
            recommended_models = get_recommended_models()
            total_models = sum(len(cat) for cat in categorized_models.values())
        else:
            categorized_models = {}
            flat_models = {}
            default_model = 'llama-3.1-8b-instant'
            recommended_models = []
            total_models = 0

        token_limits = get_token_limits()
        usage_breakdown = get_usage_breakdown()
        show_limit_warning = token_limits['minute_warning'] or token_limits['daily_warning']
        warning_message = ""
        limit_critical = False
        if show_limit_warning:
            warnings = []
            if token_limits['minute_warning']:
                warnings.append(f"minute limit {token_limits['minute_percentage']:.1f}%")
            if token_limits['daily_warning']:
                warnings.append(f"daily limit {token_limits['daily_percentage']:.1f}%")
            warning_message = f"Used {', '.join(warnings)}"
            limit_critical = token_limits['minute_percentage'] >= 95 or token_limits['daily_percentage'] >= 95

        avg_tokens_per_request = usage_breakdown['total_tokens'] / max(1, usage_breakdown['total_requests'])

        history_json = request.cookies.get('history', '[]')
        try:
            history = json.loads(history_json)[:Config.MAX_HISTORY_ITEMS]
        except:
            history = []

        page_num = int(request.args.get('page_num', 1))
        start = (page_num - 1) * Config.ITEMS_PER_PAGE
        end = start + Config.ITEMS_PER_PAGE
        paginated_history = history[start:end]
        total_pages = max(1, (len(history) + Config.ITEMS_PER_PAGE - 1) // Config.ITEMS_PER_PAGE)

        if request.method == 'POST':
            if request.form.get('update_limits'):
                try:
                    minute_limit = int(request.form.get('minute_limit', Config.DEFAULT_MINUTE_LIMIT))
                    daily_limit = int(request.form.get('daily_limit', Config.DEFAULT_DAILY_LIMIT))
                    warning_percentage = int(request.form.get('warning_percentage', 80))
                    user_settings.update({
                        'minute_limit': max(100, minute_limit),
                        'daily_limit': max(1000, daily_limit),
                        'warning_percentage': max(10, min(100, warning_percentage))
                    })
                    if save_user_settings(user_settings):
                        return redirect('/?page=tokens')
                    else:
                        error_message = "❌ Error saving settings"
                except ValueError:
                    error_message = "❌ Invalid number format"
            elif request.form.get('save_api_key'):
                new_groq_key = request.form.get('groq_api_key', '').strip()
                api_keys['groq'] = new_groq_key
                if save_api_keys(api_keys):
                    global models_cache
                    models_cache = {'models': {}, 'last_updated': None}
                    return redirect('/?page=api_keys')
                else:
                    error_message = "❌ Error saving key"
            elif request.form.get('clear_history'):
                history = []
                resp = app.make_response(redirect('/?page=history'))
                resp.set_cookie('history', '[]', max_age=30*24*60*60)
                return resp
            elif request.form.get('save_settings'):
                temperature = float(request.form.get('temperature', 7)) / 10
                max_tokens = int(request.form.get('max_tokens', 8000))
                save_user_settings(user_settings)
                resp = app.make_response(redirect('/?page=settings'))
                resp.set_cookie('temperature', str(temperature), max_age=365*24*60*60)
                resp.set_cookie('max_tokens', str(max_tokens), max_age=365*24*60*60)
                return resp
            elif page == 'generate' and has_valid_key:
                can_proceed, limit_message = check_rate_limit()
                if not can_proceed:
                    error_message = limit_message
                    METRICS['failed'] += 1
                else:
                    METRICS['total'] += 1
                    task = sanitize_input(request.form.get('task', '').strip())
                    model = request.form.get('model', '')
                    errors = validate_input(task, model, flat_models)
                    if errors:
                        error_message = " | ".join(errors)
                        METRICS['failed'] += 1
                    elif task and model:
                        try:
                            logging.info(f"🚀 Generating: {model}")
                            api_key = get_current_groq_key()
                            session = create_session_with_retries()
                            input_tokens = estimate_tokens(task)
                            response = session.post(
                                Config.GROQ_CHAT_URL,
                                headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
                                json={
                                    "model": model,
                                    "messages": [
                                        {"role": "system", "content": "You are an expert developer."},
                                        {"role": "user", "content": f"Detail-oriented task solution: {task}"}
                                    ],
                                    "temperature": temperature,
                                    "max_tokens": max_tokens
                                },
                                timeout=Config.REQUEST_TIMEOUT
                            )
                            if response.status_code == 200:
                                result_data = response.json()
                                result = result_data["choices"][0]["message"]["content"]
                                output_tokens = estimate_tokens(result)
                                total_tokens_used = input_tokens + output_tokens
                                update_token_stats(total_tokens_used, model)
                                estimated_tokens = total_tokens_used
                                METRICS['success'] += 1
                                logging.info(f"✅ {len(result)} chars, ~{total_tokens_used} tokens")
                                history.insert(0, {
                                    'model': model.split('/')[-1] if '/' in model else model,
                                    'task': task[:150] + "..." if len(task) > 150 else task,
                                    'chars': len(result),
                                    'tokens': total_tokens_used,
                                    'date': datetime.now().strftime('%Y-%m-%d %H:%M')
                                })
                                history = history[:Config.MAX_HISTORY_ITEMS]
                            else:
                                error_message = f"❌ API error: {response.status_code}"
                                METRICS['failed'] += 1
                        except Exception as e:
                            error_message = f"❌ Error: {str(e)}"
                            METRICS['failed'] += 1
                            logging.error(f"Exception: {e}", exc_info=True)

        if page == 'tokens':
            token_limits['minute_progress_class'] = (
                "progress-low" if token_limits['minute_percentage'] < 50 
                else "progress-medium" if token_limits['minute_percentage'] < 80 
                else "progress-high"
            )
            token_limits['daily_progress_class'] = (
                "progress-low" if token_limits['daily_percentage'] < 50 
                else "progress-medium" if token_limits['daily_percentage'] < 80 
                else "progress-high"
            )

        key_status_class = "empty"
        key_status_message = "🔒 Enter API key"
        if current_groq_key:
            if current_groq_key.startswith('gsk_'):
                key_status_class = "valid"
                key_status_message = "✅ Valid format"
            else:
                key_status_class = "invalid" 
                key_status_message = "❌ Invalid format"

        resp = app.make_response(render_template_string(
            HTML,
            page=page,
            result=result,
            task=task,
            temperature=temperature,
            max_tokens=max_tokens,
            models=categorized_models,
            history=history,
            error_message=error_message,
            paginated_history=paginated_history,
            total_pages=total_pages,
            current_page=page_num,
            default_model=default_model,
            total_models=total_models,
            has_valid_key=has_valid_key,
            current_groq_key=current_groq_key,
            key_status_class=key_status_class,
            key_status_message=key_status_message,
            estimated_tokens=estimated_tokens,
            show_limit_warning=show_limit_warning,
            warning_message=warning_message,
            limit_critical=limit_critical,
            token_limits=token_limits,
            usage_breakdown=usage_breakdown,
            avg_tokens_per_request=avg_tokens_per_request,
            user_settings=user_settings,
            recommended_models=recommended_models
        ))
        if history:
            resp.set_cookie('history', json.dumps(history, ensure_ascii=False), max_age=30*24*60*60)
        return resp
    except Exception as e:
        logging.error(f"❌ Critical error: {e}", exc_info=True)
        return f"❌ Error: {str(e)}", 500

@app.route('/reset-token-stats', methods=['POST'])
def reset_token_stats():
    try:
        stats = load_token_stats()
        stats.update({
            'minute_tokens_used': 0,
            'minute_requests': 0,
            'daily_tokens_used': 0,
            'daily_requests': 0,
            'model_usage': {},
            'total_tokens_used': 0,
            'total_requests': 0
        })
        save_token_stats(stats)
        return jsonify({'success': True, 'message': 'Statistics reset'})
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/test-api-key', methods=['POST'])
def test_api_key():
    try:
        data = request.get_json()
        api_key = data.get('api_key', '').strip()
        is_valid, message = validate_groq_key(api_key)
        return jsonify({'valid': is_valid, 'message': message})
    except Exception as e:
        return jsonify({'valid': False, 'message': f'Validation error: {str(e)}'})

@app.route('/refresh-models')
def refresh_models():
    global models_cache
    try:
        models_cache['last_updated'] = None
        categorized, flat = get_all_models()
        total = sum(len(cat) for cat in categorized.values())
        return jsonify({'success': True, 'total_models': total})
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500

@app.after_request
def security_headers(response):
    response.headers['X-Content-Type-Options'] = 'nosniff'
    response.headers['X-Frame-Options'] = 'DENY'
    response.headers['X-XSS-Protection'] = '1; mode=block'
    return response

if __name__ == '__main__':
    print("\n" + "="*80)
    print("🚀 GROQ OPTIMIZER V5 ULTIMATE - ENGLISH ONLY")
    print("="*80)
    token_stats = load_token_stats()
    user_settings = load_user_settings()
    token_limits = get_token_limits()
    print(f"⏱️  Minute limit: {user_settings['minute_limit']:,} tokens")
    print(f"📅 Daily limit: {user_settings['daily_limit']:,} tokens")
    print(f"📊 Used: {token_limits['minute_used']:,} this minute, {token_limits['daily_used']:,} today")
    api_keys = load_api_keys()
    has_key = bool(api_keys.get('groq')) or bool(os.getenv("GROQ_API_KEY"))
    if has_key:
        print("✅ API key: configured")
    else:
        print("🔑 API key: not configured")
    print(f"\n📱 Web UI: http://localhost:5000")
    print("🎯 Default model: GPT-OSS 120B")
    print("\n" + "="*80 + "\n")
    app.run(host='0.0.0.0', port=5000, debug=False, threaded=True, use_reloader=False)