# modules/common.py - 共用 import 集中管理

# ===== 1. 標準函式庫 =====
import os
import json
import sqlite3
from datetime import datetime, date, timedelta
from typing import Optional, List, Dict, Any

# ===== 2. 第三方套件 =====
import streamlit as st
import pandas as pd
import requests

# ===== 3. 專案內部模組 =====
from config import DB_PATH, PROJECT_NAME
from database.db import get_conn, query_df, query_one, execute
from modules.ai_engine import call_ai
from modules.timeutil import now_str, today_str, now_local

# ===== 4. 常用常數 =====
DATE_FORMAT = "%Y-%m-%d"
DATETIME_FORMAT = "%Y-%m-%d %H:%M:%S"
