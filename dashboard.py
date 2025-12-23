import streamlit as st
from datetime import datetime, timedelta
import sqlite3
import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go


# Page Config
st.set_page_config(page_title="Family Finance", page_icon="💰", layout="wide")
DB_FILE = "expenses.db"

# --- DATA LOADING ---
def get_data():
    conn = sqlite3.connect(DB_FILE)
    df = pd.read_sql_query("SELECT * FROM transactions ORDER BY date DESC", conn)
    conn.close()
    
    if not df.empty:
        df['date'] = pd.to_datetime(df['date'])
        df['month'] = df['date'].dt.to_period('M').astype(str)
    return df

df = get_data()

# --- SIDEBAR ---
st.sidebar.header("Filters")
if not df.empty:
    # Month Filter
    months = ['All'] + sorted(df['month'].unique().tolist(), reverse=True)
    selected_month = st.sidebar.selectbox("Select Month", months)
    
    # Category Filter
    categories = df['category'].unique().tolist()
    selected_cats = st.sidebar.multiselect("Categories", categories, default=categories)
    
    # Apply Filters
    if selected_month != 'All':
        df = df[df['month'] == selected_month]
    df = df[df['category'].isin(selected_cats)]

# --- MAIN DASHBOARD ---
st.title("💰 Family Finance Dashboard")

def get_dummy_data():
    # Generate data for the last 60 days
    end_date = datetime.now()
    start_date = end_date - timedelta(days=60)
    
    dates = pd.date_range(start=start_date, end=end_date)
    data = []
    
    for date in dates:
        # Random number of transactions per day
        for _ in range(np.random.randint(0, 5)):
            amount = np.random.randint(10, 150)
            # Spike on weekends (Friday/Saturday)
            if date.weekday() >= 4: 
                amount += np.random.randint(50, 200)
            
            data.append({
                'date': date,
                'amount': amount,
                'description': 'Test Transaction'
            })
    
    df = pd.DataFrame(data)
    df['date'] = pd.to_datetime(df['date'])
    return df

# --- CHART 1: SPENDING BREAKDOWN ---
def plot_spending_breakdown(df):
    fig = px.pie(df, values='amount', names='category', hole=0.4)
    
    # Customize the hover information for a better user experience
    fig.update_traces(
        hovertemplate="<b>%{label}</b><br>Amount: $%{value:,.2f}<br>Percentage: %{percent}<extra></extra>"
    )
    # Add annotation to the center of the donut chart
    fig.update_layout(
        annotations=[
            dict(text=f"Total Spend<br>${total:,.2f}", x=0.5, y=0.5, font_size=15, showarrow=False)
        ],
        title="Spending by Category",
        xaxis_title=None,
        yaxis_title=None,
        height=400
    )
    return fig

# --- CHART 2: DAILY BURN RATE ---
def plot_daily_burn(df, daily_budget=100):
    """
    Visualizes daily spending bars against a target budget line.
    Insight: Identifies specific days (often weekends) where spending spikes.
    """
    # 1. Filter for Current Month only
    current_month = datetime.now().strftime('%Y-%m')
    # df['month_str'] = df['date'].dt.strftime('%Y-%m')
    df_current = df

    # 2. Aggregate by Date
    daily_sum = df_current.groupby(df_current['date'].dt.date)['amount'].sum().reset_index()
    daily_sum['date'] = pd.to_datetime(daily_sum['date'])
    print(daily_sum)
    # 3. Create Chart
    fig = px.bar(
        daily_sum, 
        x='date', 
        y='amount',
        labels={'amount': 'Spent ($)', 'date': 'Date'},
        color_discrete_sequence=['#FF6B6B'] # Reddish for "Burn"
    )
    
    # 4. Add Budget Line
    fig.add_hline(
        y=daily_budget, 
        line_dash="dash", 
        line_color="#333333", 
        annotation_text=f"Daily Budget (${daily_budget})", 
        annotation_position="top left"
    )
    
    # 5. Styling
    fig.update_layout(
        title="🔥 Daily Burn Rate (Current Month)",
        xaxis_title=None,
        yaxis_title=None,
        showlegend=False,
        hovermode="x unified",
        height=400
    )
    
    # Highlight bars over budget
    # (Optional visual flair: if you want bars over budget to be darker)
    # This requires more complex 'marker_color' logic, keeping it simple for now.
    
    return fig

# --- CHART 3: CASHFLOW CUMULATIVE TREND ---
def plot_cumulative_trend(df):
    """
    Compares the cumulative spending trajectory of the current month
    vs the previous month.
    Insight: Are we spending faster or slower than last month?
    """
    # 1. Identify Periods
    today = datetime.now()
    current_month_str = today.strftime('%Y-%m')
    prev_month_date = today.replace(day=1) - timedelta(days=1)
    prev_month_str = prev_month_date.strftime('%Y-%m')
    
    # 2. Prepare Dataframes
    df['month_str'] = df['date'].dt.strftime('%Y-%m')
    df['day_of_month'] = df['date'].dt.day
    
    # Current Month Data
    df_curr = df[df['month_str'] == current_month_str].copy()
    df_curr_daily = df_curr.groupby('day_of_month')['amount'].sum().cumsum()
    
    # Previous Month Data
    df_prev = df[df['month_str'] == prev_month_str].copy()
    df_prev_daily = df_prev.groupby('day_of_month')['amount'].sum().cumsum()
    
    # 3. Build Chart with Graph Objects (for layering)
    fig = go.Figure()
    
    # Trace 1: Previous Month (The Baseline - Faint)
    fig.add_trace(go.Scatter(
        x=df_prev_daily.index, 
        y=df_prev_daily.values,
        mode='lines',
        name='Last Month',
        line=dict(color='gray', width=2, dash='dot'), # Faint and dotted
        hovertemplate='Day %{x}: $%{y:.2f}<extra></extra>'
    ))
    
    # Trace 2: Current Month (The Active Trend - Bold)
    fig.add_trace(go.Scatter(
        x=df_curr_daily.index, 
        y=df_curr_daily.values,
        mode='lines+markers',
        name='This Month',
        line=dict(color='#00CC96', width=4), # Green and thick
        hovertemplate='Day %{x}: $%{y:.2f}<extra></extra>'
    ))
    
    # 4. Check Status (Is current trend higher than last month at same day?)
    current_day = today.day
    status_color = "green"
    status_msg = "On Track"
    
    # Safe check to ensure we have data for both days to compare
    if current_day in df_curr_daily.index and current_day in df_prev_daily.index:
        curr_val = df_curr_daily.loc[current_day]
        prev_val = df_prev_daily.loc[current_day]
        if curr_val > prev_val:
            status_color = "red"
            status_msg = f"Overshooting by ${curr_val - prev_val:.0f}"
        else:
            status_msg = f"Saving ${prev_val - curr_val:.0f} vs last month"

    # 5. Styling
    fig.update_layout(
        title=f"📈 Monthly Trajectory ({status_msg})",
        xaxis_title="Day of Month",
        yaxis_title="Cumulative Spend ($)",
        legend=dict(yanchor="top", y=0.99, xanchor="left", x=0.01),
        margin=dict(t=40, l=0, r=0, b=0),
        hovermode="x unified",
        height=400
    )
    
    return fig

# --- CHART 4: WEEKEND EFFECT ---
def plot_weekend_effect(df):
    """
    Visualizes spending intensity across a calendar grid (Mon-Sun).
    Insight: Highlights if weekends are the primary source of high spending.
    """
    # 1. Filter for Current Month
    current_month_str = datetime.now().strftime('%Y-%m')
    df['month_str'] = df['date'].dt.strftime('%Y-%m')
    df_curr = df[df['month_str'] == current_month_str].copy()
    
    if df_curr.empty:
        return go.Figure().update_layout(title="No data for this month")

    # 2. Calendar Logic (Grid Construction)
    # We need to map every specific date to a (Week, Day) coordinate
    df_curr['day_name'] = df_curr['date'].dt.day_name()
    df_curr['weekday_idx'] = df_curr['date'].dt.weekday # 0=Mon, 6=Sun
    df_curr['day_of_month'] = df_curr['date'].dt.day
    
    # Calculate "Week of Month" (0-indexed)
    # This logic ensures Week 1 starts on the first Monday-aligned row
    first_day_weekday = df_curr['date'].min().replace(day=1).weekday()
    df_curr['week_of_month'] = df_curr['day_of_month'].apply(
        lambda d: (d + first_day_weekday - 1) // 7
    )

    # 3. Aggregate Spending per Cell
    grid_data = df_curr.groupby(['week_of_month', 'weekday_idx'])['amount'].sum().reset_index()
    
    # 4. Create Pivot for Heatmap (Fill missing days with 0)
    heatmap_matrix = grid_data.pivot(index='week_of_month', columns='weekday_idx', values='amount').fillna(0)
    
    # Reindex to ensure all 7 days and relevant weeks exist (keeps grid square)
    all_days = range(7)
    all_weeks = range(df_curr['week_of_month'].max() + 2)
    heatmap_matrix = heatmap_matrix.reindex(index=all_weeks, columns=all_days, fill_value=0)

    # 5. Labels
    # Flip y-axis so Week 1 is at top, Week 4 at bottom
    y_labels = [f"Week {i+1}" for i in heatmap_matrix.index][::-1]
    z_values = heatmap_matrix.values[::-1] # Flip values to match flipped axis
    
    x_labels = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']
    
    # Custom Hover Text
    hover_text = []
    for row_idx, week_row in enumerate(z_values):
        hover_row = []
        for col_idx, val in enumerate(week_row):
            hover_row.append(f"${val:,.0f}")
        hover_text.append(hover_row)

    # 6. Build Heatmap
    fig = go.Figure(data=go.Heatmap(
        z=z_values,
        x=x_labels,
        y=y_labels,
        colorscale='Reds', # "Bright red" as requested
        text=hover_text,
        hoverinfo='text',
        showscale=True,
        xgap=3, # Spacing between blocks
        ygap=3
    ))

    # 7. Styling
    fig.update_layout(
        title="📅 The Weekend Effect (Spending Heatmap)",
        xaxis_title=None,
        yaxis_title=None,
        height=400,
        margin=dict(t=40, l=0, r=0, b=0),
        yaxis=dict(scaleanchor="x", scaleratio=1) # Make cells square
    )
    
    return fig

# --- CHART 5: INFLATION TRACKER ---
def plot_inflation_tracker(df, category='Groceries'):
    """
    Tracks the Average Transaction Value (ATV) over time for a specific category.
    Insight: Helps distinguish between "buying more stuff" (frequency) vs "paying higher prices" (inflation).
    """
    # 1. Filter Data
    # Last 6 months logic
    end_date = datetime.now()
    start_date = end_date - timedelta(days=180)
    
    mask = (df['date'] >= start_date) & (df['category'] == category)
    df_filtered = df[mask].copy()
    
    if df_filtered.empty:
        # Return empty figure with message if no data
        fig = go.Figure()
        fig.update_layout(
            title=f"No transactions found for '{category}' in last 6 months",
            xaxis_title=None, yaxis_title=None
        )
        return fig

    # 2. Aggregate Monthly
    df_filtered['month_year'] = df_filtered['date'].dt.to_period('M').astype(str)
    
    # We calculate Mean (for price trends) and Count (for context)
    stats = df_filtered.groupby('month_year').agg(
        avg_value=('amount', 'mean'),
        tx_count=('amount', 'count')
    ).reset_index()
    
    # Sort chronologically
    stats = stats.sort_values('month_year')

    # 3. Build Chart
    fig = px.line(
        stats, 
        x='month_year', 
        y='avg_value',
        markers=True,
        labels={'avg_value': 'Average Ticket Size ($)', 'month_year': 'Month'},
        custom_data=['tx_count'] # Pass count data for hover
    )
    
    # 4. Custom Hover (Crucial for the insight)
    fig.update_traces(
        line_color='#AB63FA',
        hovertemplate="<b>%{x}</b><br>" +
                      "Avg Spend: $%{y:.2f}<br>" +
                      "Trips made: %{customdata[0]}<extra></extra>"
    )

    # 5. Styling
    fig.update_layout(
        title=None, # Managed by Streamlit
        margin=dict(t=10, l=0, r=0, b=0),
        height=350,
        yaxis_title="Avg Transaction ($)",
        showlegend=False
    )
    
    return fig

if df.empty:
    st.info("No transactions found yet. Send a message to your Telegram bot!")
else:
    # KPI Cards
    col1, col2, col3 = st.columns(3)
    total = df['amount'].sum()
    count = len(df)
    top_cat = df.groupby('category')['amount'].sum().idxmax()
    
    col1.metric("Total Spent", f"${total:,.2f}")
    col2.metric("Transactions", count)
    col3.metric("Top Category", top_cat)
    
    st.divider()
    
    # Charts
    c1, c2 = st.columns(2)
    
    with c1:
        st.plotly_chart(plot_spending_breakdown(df), use_container_width=True)
        
    with c2:
        # daily = df.groupby('date')['amount'].sum().reset_index()
        # fig_line = px.bar(daily, x='date', y='amount')
        st.plotly_chart(plot_daily_burn(df), use_container_width=True)
        st.caption("Bars breaching the dotted line indicate overspending days.")

    st.divider()

    c3, c4 = st.columns(2)

    with c3:
        st.plotly_chart(plot_cumulative_trend(df), use_container_width=True)
        st.caption("Solid Line: This Month. Dotted Line: Last Month. Ideally, keep the solid line *below* the dotted one.")

    with c4:
        st.plotly_chart(plot_weekend_effect(df), use_container_width=True)


    st.divider()

    # --- INFLATION TRACKER ROW ---
    st.subheader("🎈 Inflation Tracker (Average Transaction Value)")

    # 1. Layout: Controls on the left, Chart on the right
    col_controls, col_chart = st.columns([1, 3])

    with col_controls:
        # Get unique categories from data, default to 'Groceries' if it exists
        all_cats = sorted(df['category'].unique().tolist())
        default_idx = all_cats.index('Groceries') if 'Groceries' in all_cats else 0
        
        selected_cat = st.selectbox(
            "Select Category to Analyze:",
            options=all_cats,
            index=default_idx
        )
        
        st.info(f"""
        **Insight:**
        If the line for **{selected_cat}** goes UP, but your frequency of trips (hover to see) stays flat, prices are likely rising.
        """)

    with col_chart:
        fig_inflation = plot_inflation_tracker(df, category=selected_cat)
        st.plotly_chart(fig_inflation, use_container_width=True)


    # Data Table
    st.subheader("📝 Recent Log")
    st.dataframe(
        df[['date', 'description', 'amount', 'category', 'mode', 'notes']],
        use_container_width=True,
        hide_index=True
    )

    