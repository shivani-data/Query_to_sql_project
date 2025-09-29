import hashlib
import json
import re

import pandas as pd
import plotly.express as px
import requests
import streamlit as st
from sqlalchemy import create_engine, text

st.set_page_config(page_title="CSV → SQL AI Chatbot (Groq + MySQL)", layout="wide")
st.title("🤖 CSV → SQL AI Chatbot")
st.caption("Powered by Groq AI (FREE) + MySQL Database")

# ----------------------------
# Groq API Configuration
# ----------------------------
st.sidebar.header("🚀 Groq API (FREE)")
st.sidebar.success("✅ Using Groq - 100% FREE!")

groq_api_key = st.sidebar.text_input(
    "Groq API Key",
    type="password",
    help="Get your FREE API key from: https://console.groq.com/"
)

if not groq_api_key:
    st.sidebar.warning("⚠️ Please enter your Groq API key")
    st.info("👈 Enter your Groq API key in the sidebar to get started")
    st.markdown("""
    ## 🎉 Get Your FREE Groq API Key (Takes 2 minutes!)
    
    ### Step-by-Step:
    1. **Visit**: https://console.groq.com/
    2. **Sign Up**: Use Google/GitHub (no credit card needed!)
    3. **Navigate**: Go to "API Keys" in the left menu
    4. **Create**: Click "Create API Key"
    5. **Copy**: Copy the key and paste in sidebar 👈
    
    ### Why Groq?
    - ✅ **100% FREE** - No credit card required
    - ✅ **Lightning Fast** - Fastest inference available
    - ✅ **Powerful** - Uses Llama 3.3 70B model
    - ✅ **Generous Limits** - Perfect for personal projects
    
    ---
    
    ### Example Questions You Can Ask:
    - "What is the average age?"
    - "Show me total sales by region"
    - "Which product has the highest revenue?"
    - "Top 5 customers by purchase amount"
    - "Count rows where price > 100"
    - "Show all orders from last month"
    """)
    st.stop()

# Select Groq model
groq_model = st.sidebar.selectbox(
    "Groq Model",
    [
        "llama-3.3-70b-versatile",
        "llama-3.1-70b-versatile",
        "mixtral-8x7b-32768"
    ],
    help="llama-3.3-70b is recommended for best quality"
)

# ----------------------------
# MySQL Configuration
# ----------------------------
st.sidebar.header("🗄️ MySQL Database")

# MySQL connection details
mysql_host = st.sidebar.text_input("MySQL Host", value="localhost", help="Usually 'localhost' for local MySQL")
mysql_port = st.sidebar.text_input("MySQL Port", value="3306")
mysql_user = st.sidebar.text_input("MySQL Username", value="root")
mysql_password = st.sidebar.text_input("MySQL Password", type="password")
mysql_database = st.sidebar.text_input("MySQL Database Name", value="chatbot_db", help="Database will be created if it doesn't exist")

# Test MySQL connection button
if st.sidebar.button("🔌 Connect to MySQL"):
    try:
        # First, connect without database to create it if needed
        temp_engine = create_engine(
            f"mysql+pymysql://{mysql_user}:{mysql_password}@{mysql_host}:{mysql_port}/",
            echo=False
        )
        with temp_engine.connect() as conn:
            # Create database if it doesn't exist
            conn.execute(text(f"CREATE DATABASE IF NOT EXISTS {mysql_database}"))
            conn.commit()
        
        # Now connect to the specific database
        st.session_state.engine = create_engine(
            f"mysql+pymysql://{mysql_user}:{mysql_password}@{mysql_host}:{mysql_port}/{mysql_database}",
            echo=False
        )
        
        # Test the connection
        with st.session_state.engine.connect() as conn:
            result = conn.execute(text("SELECT 1"))
            result.fetchone()
        
        st.sidebar.success(f"✅ Connected to MySQL: {mysql_database}")
        st.session_state.mysql_connected = True
        
    except Exception as e:
        st.sidebar.error(f"❌ Connection failed: {str(e)}")
        st.sidebar.info("""
        **Troubleshooting:**
        - Make sure MySQL is installed and running
        - Check username and password
        - Install pymysql: `pip install pymysql`
        - For XAMPP/WAMP users: Use 'root' with empty password
        """)
        st.session_state.mysql_connected = False

# Check if MySQL is connected
if 'mysql_connected' not in st.session_state or not st.session_state.mysql_connected:
    st.warning("⚠️ Please connect to MySQL using the sidebar")
    st.markdown("""
    ## 📋 MySQL Setup Guide:
    
    ### Option 1: Local MySQL Installation
    1. **Download MySQL**: https://dev.mysql.com/downloads/mysql/
    2. **Install** and remember your root password
    3. **Default settings**: Host=localhost, Port=3306, User=root
    
    ### Option 2: XAMPP (Easiest for Windows)
    1. **Download XAMPP**: https://www.apachefriends.org/
    2. **Install** and start MySQL from control panel
    3. **Default settings**: Host=localhost, Port=3306, User=root, Password=(empty)
    
    ### Option 3: Remote MySQL (e.g., AWS RDS, DigitalOcean)
    1. Use your remote host address
    2. Enter the provided username and password
    3. Make sure port 3306 is accessible
    
    ### Install Required Python Package:
    ```bash
    pip install pymysql
    ```
    """)
    st.stop()

engine = st.session_state.engine

# ----------------------------
# Utility Functions
# ----------------------------
def sanitize_col(col):
    col = str(col).strip()
    col_lower = col.lower()
    col_s = re.sub(r'[^0-9a-zA-Z]+', '_', col_lower).strip('_')
    if re.match(r'^\d', col_s):
        col_s = 'c_' + col_s
    return col_s or 'col'

def unique_sanitized_columns(cols):
    seen = {}
    result = []
    for c in cols:
        s = sanitize_col(c)
        orig = s
        i = 1
        while s in seen:
            s = f"{orig}_{i}"
            i += 1
        seen[s] = True
        result.append(s)
    return result

# ----------------------------
# Groq LLM Text to SQL
# ----------------------------
def groq_text_to_sql(question: str, table_name: str, columns_info: dict, sample_data: str, api_key: str, model: str):
    """Use Groq LLM to convert natural language to SQL"""
    
    columns_list = "\n".join([f"- {col} ({dtype})" for col, dtype in columns_info.items()])
    
    prompt = f"""You are a SQL expert. Convert the user's question into a valid MySQL query.

DATABASE INFORMATION:
- Database Type: MySQL
- Table name: {table_name}
- Columns:
{columns_list}

SAMPLE DATA (first 3 rows):
{sample_data}

USER QUESTION: {question}

IMPORTANT INSTRUCTIONS:
1. Generate a valid MySQL SELECT query to answer the question
2. Use ONLY the columns that exist in the table
3. Return ONLY the SQL query, nothing else - no explanations, no markdown
4. Do NOT use code blocks or backticks
5. End the query with a semicolon
6. For aggregations with grouping, always include ORDER BY
7. Use meaningful column aliases for aggregated results
8. For MySQL, use proper syntax (e.g., LIMIT not TOP)

EXAMPLES:
Question: "average age"
Answer: SELECT AVG(age) AS average_age FROM {table_name};

Question: "total sales by region"
Answer: SELECT region, SUM(sales) AS total_sales FROM {table_name} GROUP BY region ORDER BY total_sales DESC;

Question: "top 5 products"
Answer: SELECT product, COUNT(*) AS count FROM {table_name} GROUP BY product ORDER BY count DESC LIMIT 5;

Now generate the SQL query for the user's question. Return ONLY the SQL query:"""

    try:
        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json"
        }
        
        data = {
            "model": model,
            "messages": [
                {
                    "role": "system",
                    "content": "You are a SQL expert. Return only valid MySQL queries without any explanations or formatting."
                },
                {
                    "role": "user",
                    "content": prompt
                }
            ],
            "temperature": 0,
            "max_tokens": 500
        }
        
        response = requests.post(
            "https://api.groq.com/openai/v1/chat/completions",
            headers=headers,
            json=data,
            timeout=30
        )
        
        response.raise_for_status()
        result = response.json()
        sql_query = result["choices"][0]["message"]["content"].strip()
        
        # Clean up the response - remove any markdown or extra text
        sql_query = sql_query.replace("```sql", "").replace("```", "").strip()
        
        # Extract SQL if there's explanatory text
        if "SELECT" in sql_query.upper():
            # Find the first SELECT and take everything from there
            select_pos = sql_query.upper().find("SELECT")
            sql_query = sql_query[select_pos:]
            
            # If there's text after the semicolon, remove it
            if ";" in sql_query:
                semicolon_pos = sql_query.find(";")
                sql_query = sql_query[:semicolon_pos + 1]
        
        return sql_query.strip()
        
    except requests.exceptions.RequestException as e:
        st.error(f"Groq API Error: {str(e)}")
        if "401" in str(e):
            st.info("💡 Invalid API key. Please check your Groq API key.")
        elif "429" in str(e):
            st.info("💡 Rate limit reached. Please wait a moment and try again.")
        else:
            st.info("💡 Connection error. Please check your internet connection.")
        return None
    except Exception as e:
        st.error(f"Error: {str(e)}")
        return None

# ----------------------------
# Upload CSV
# ----------------------------
st.markdown("---")
uploaded_file = st.file_uploader("📁 Upload a CSV file", type=["csv"])

if not uploaded_file:
    st.info("👆 Upload a CSV file to begin chatting with your data")
    st.stop()

# Read CSV
try:
    df = pd.read_csv(uploaded_file)
    st.success(f"✅ Loaded CSV with {len(df)} rows and {len(df.columns)} columns")
except Exception as e:
    st.error(f"Failed to read CSV: {e}")
    st.stop()

# Show preview
with st.expander("📊 Data Preview (first 5 rows)", expanded=False):
    st.dataframe(df.head())

# Sanitize columns
orig_cols = list(df.columns)
sanitized = unique_sanitized_columns(orig_cols)
col_map = dict(zip(orig_cols, sanitized))
df = df.rename(columns=col_map)

# Show column mapping
with st.expander("🔄 Column Name Mapping (Original → Sanitized)"):
    mapping_df = pd.DataFrame({"Original": orig_cols, "Sanitized": sanitized})
    st.dataframe(mapping_df, use_container_width=True)

# Add derived columns
derived_cols = []
if ("quantity" in df.columns and "price" in df.columns) or ("quantity" in df.columns and "unit_price" in df.columns):
    price_col = "price" if "price" in df.columns else "unit_price"
    try:
        df["total_sales"] = pd.to_numeric(df["quantity"], errors='coerce') * pd.to_numeric(df[price_col], errors='coerce')
        derived_cols.append("total_sales")
    except:
        pass

if derived_cols:
    st.info(f"✨ Derived columns added: {', '.join(derived_cols)}")

# Create unique table name
file_bytes = uploaded_file.getvalue()
table_hash = hashlib.md5(file_bytes).hexdigest()[:8]
table_name = f"user_table_{table_hash}"

# Save to MySQL
try:
    df.to_sql(table_name, engine, if_exists="replace", index=False)
    st.success(f"✅ Data uploaded to MySQL table: `{table_name}`")
except Exception as e:
    st.error(f"Failed to save to MySQL: {e}")
    st.stop()

# Prepare metadata for LLM
columns_info = {col: str(df[col].dtype) for col in df.columns}
sample_data = df.head(3).to_string()

# ----------------------------
# Chat Interface
# ----------------------------
st.markdown("---")
st.subheader("💬 Ask Questions About Your Data")

# Initialize chat history
if "messages" not in st.session_state:
    st.session_state.messages = []

# Display chat history
for message in st.session_state.messages:
    with st.chat_message(message["role"]):
        st.markdown(message["content"])
        if "sql" in message:
            st.code(message["sql"], language="sql")
        if "result" in message:
            st.dataframe(message["result"])
        if "chart" in message and message["chart"] is not None:
            st.plotly_chart(message["chart"], use_container_width=True)

# Chat input
if question := st.chat_input("Ask a question about your data... (e.g., 'average age', 'top 5 by sales')"):
    # Add user message
    st.session_state.messages.append({"role": "user", "content": question})
    with st.chat_message("user"):
        st.markdown(question)
    
    # Generate SQL using Groq
    with st.chat_message("assistant"):
        with st.spinner("🤔 Generating SQL query with Groq AI..."):
            sql_query = groq_text_to_sql(
                question,
                table_name,
                columns_info,
                sample_data,
                groq_api_key,
                groq_model
            )
        
        if sql_query:
            st.markdown("**Generated SQL Query:**")
            st.code(sql_query, language="sql")
            
            # Execute query on MySQL
            try:
                with st.spinner("⚡ Executing query on MySQL..."):
                    result = pd.read_sql_query(sql_query, engine)
                
                if len(result) == 0:
                    st.warning("⚠️ Query returned no results")
                    st.session_state.messages.append({
                        "role": "assistant",
                        "content": "No results found for this query.",
                        "sql": sql_query
                    })
                else:
                    st.markdown(f"**Results:** ({len(result)} rows)")
                    st.dataframe(result.head(200), use_container_width=True)
                    
                    # Auto-generate chart for suitable results
                    chart = None
                    if result.shape[1] == 2 and len(result) <= 50:
                        col_x, col_y = result.columns[0], result.columns[1]
                        if pd.api.types.is_numeric_dtype(result[col_y]):
                            st.markdown("**📊 Visualization:**")
                            chart = px.bar(
                                result,
                                x=col_x,
                                y=col_y,
                                title=f"{col_y} by {col_x}",
                                color=col_y,
                                color_continuous_scale="viridis"
                            )
                            chart.update_layout(showlegend=False)
                            st.plotly_chart(chart, use_container_width=True)
                    
                    # Save to chat history
                    st.session_state.messages.append({
                        "role": "assistant",
                        "content": f"✅ Found {len(result)} results",
                        "sql": sql_query,
                        "result": result.head(200),
                        "chart": chart
                    })
                    
            except Exception as e:
                st.error(f"❌ Query execution failed: {str(e)}")
                st.info("💡 The SQL might be invalid. Try rephrasing your question or check the column names above.")
                st.session_state.messages.append({
                    "role": "assistant",
                    "content": f"Query failed: {str(e)}",
                    "sql": sql_query
                })
        else:
            st.error("Failed to generate SQL query")

# Clear chat button
if st.session_state.messages:
    if st.button("🗑️ Clear Chat History"):
        st.session_state.messages = []
        st.rerun()

# Footer with tips
st.markdown("---")
with st.expander("💡 Tips for Better Results"):
    st.markdown("""
    **Query Tips:**
    - Be specific: "average age of customers" is better than just "average"
    - Mention column names when possible (check the mapping above)
    - Use comparison operators: "products with price > 100"
    - Ask for groupings: "total sales by region"
    - Request top N: "top 5 customers by revenue"
    
    **Example Questions:**
    - "What is the average age?"
    - "Show me total sales grouped by region"
    - "Which product has the highest revenue?"
    - "Count how many orders were placed last month"
    - "Top 10 customers by total purchase amount"
    - "Show all records where quantity > 50"
    
    **Groq Model Info:**
    - llama-3.3-70b-versatile: Best quality (recommended)
    - llama-3.1-70b-versatile: Good balance
    - mixtral-8x7b-32768: Fastest responses
    """)

st.markdown("---")
st.caption("Powered by 🚀 Groq (FREE AI) + 🗄️ MySQL")

