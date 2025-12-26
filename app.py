import streamlit as st
import pandas as pd
import akshare as ak
import plotly.graph_objects as go
from datetime import datetime, timedelta

# --- 页面配置 ---
st.set_page_config(page_title="A股 MA12/MA169 交易策略助手", layout="wide")

st.title("📈 A股双均线 (MA12 vs MA169) 交易信号系统")
st.markdown("""
**策略规则：**
1. **买入 (金叉)：** 12日均线上穿169日均线。
2. **卖出 (死叉)：** 12日均线下穿169日均线。
3. **统计周期：** 过去一年 (约250个交易日)。
""")

# --- 核心函数：获取数据并计算信号 ---
@st.cache_data(ttl=3600) # 缓存数据1小时，避免重复请求
def get_stock_data(symbol, start_date, end_date):
    try:
        # 使用 akshare 获取日线数据 (前复权)
        stock_df = ak.stock_zh_a_hist(symbol=symbol, period="daily", start_date=start_date, end_date=end_date, adjust="qfq")
        stock_df.rename(columns={'日期': 'date', '收盘': 'close', '最高': 'high', '最低': 'low', '开盘': 'open'}, inplace=True)
        stock_df['date'] = pd.to_datetime(stock_df['date'])
        stock_df.set_index('date', inplace=True)
        return stock_df
    except Exception as e:
        return None

def calculate_strategy(df):
    if df is None or len(df) < 170: # 数据不足以计算 MA169
        return None, None

    # 1. 计算均线
    df['MA12'] = df['close'].rolling(window=12).mean()
    df['MA169'] = df['close'].rolling(window=169).mean()

    # 2. 标记信号
    # 金叉：今天 MA12 > MA169 且 昨天 MA12 <= MA169
    # 死叉：今天 MA12 < MA169 且 昨天 MA12 >= MA169
    df['Signal'] = 0
    
    # 向量化计算交叉
    condition_gold = (df['MA12'] > df['MA169']) & (df['MA12'].shift(1) <= df['MA169'].shift(1))
    condition_death = (df['MA12'] < df['MA169']) & (df['MA12'].shift(1) >= df['MA169'].shift(1))
    
    df.loc[condition_gold, 'Signal'] = 1  # 买入
    df.loc[condition_death, 'Signal'] = -1 # 卖出

    # 3. 回测统计 (只统计过去一年)
    one_year_ago = df.index[-1] - timedelta(days=365)
    backtest_df = df[df.index >= one_year_ago].copy()
    
    trades = []
    buy_price = 0
    buy_date = None
    win_count = 0
    total_trades = 0
    total_profit_rate = 0.0

    # 模拟交易循环
    holding = False
    for date, row in backtest_df.iterrows():
        if row['Signal'] == 1 and not holding: # 买入
            buy_price = row['close']
            buy_date = date
            holding = True
        elif row['Signal'] == -1 and holding: # 卖出
            sell_price = row['close']
            profit_rate = (sell_price - buy_price) / buy_price
            trades.append({
                '买入日期': buy_date.strftime('%Y-%m-%d'),
                '买入价格': buy_price,
                '卖出日期': date.strftime('%Y-%m-%d'),
                '卖出价格': sell_price,
                '盈亏比例': f"{profit_rate*100:.2f}%"
            })
            total_trades += 1
            total_profit_rate += profit_rate
            if profit_rate > 0:
                win_count += 1
            holding = False
            
    # 如果目前还持有，计算浮动盈亏
    current_status = "空仓"
    if holding:
        current_profit = (backtest_df.iloc[-1]['close'] - buy_price) / buy_price
        current_status = f"持仓中 (浮盈: {current_profit*100:.2f}%)"

    stats = {
        '总交易次数': total_trades,
        '胜率': f"{(win_count/total_trades)*100:.2f}%" if total_trades > 0 else "0%",
        '累计获利预估': f"{total_profit_rate*100:.2f}%",
        '当前状态': current_status
    }
    
    return backtest_df, stats

# --- 侧边栏：功能选择 ---
mode = st.sidebar.radio("选择功能模式", ["单股深度分析", "策略选股扫描 (沪深300演示)"])

# 计算所需的起始日期 (多取一些数据以计算 MA169)
end_date_str = datetime.now().strftime("%Y%m%d")
start_date_obj = datetime.now() - timedelta(days=700) 
start_date_str = start_date_obj.strftime("%Y%m%d")

# === 模式 1: 单股分析 ===
if mode == "单股深度分析":
    code = st.sidebar.text_input("请输入A股代码 (如 600519)", value="600519")
    if st.sidebar.button("开始分析"):
        with st.spinner(f"正在分析 {code} ..."):
            df = get_stock_data(code, start_date_str, end_date_str)
            if df is not None:
                res_df, stats = calculate_strategy(df)
                if stats:
                    # 展示统计数据
                    c1, c2, c3, c4 = st.columns(4)
                    c1.metric("过去一年信号次数", stats['总交易次数'])
                    c2.metric("策略胜率", stats['胜率'])
                    c3.metric("累计获利预估", stats['累计获利预估'])
                    c4.metric("当前状态", stats['当前状态'])

                    # 绘图
                    fig = go.Figure()
                    fig.add_trace(go.Candlestick(x=res_df.index, open=res_df['open'], high=res_df['high'],
                                    low=res_df['low'], close=res_df['close'], name='K线'))
                    fig.add_trace(go.Scatter(x=res_df.index, y=res_df['MA12'], line=dict(color='orange', width=1), name='MA12'))
                    fig.add_trace(go.Scatter(x=res_df.index, y=res_df['MA169'], line=dict(color='blue', width=1), name='MA169'))
                    
                    # 标记买卖点
                    buy_signals = res_df[res_df['Signal'] == 1]
                    sell_signals = res_df[res_df['Signal'] == -1]
                    fig.add_trace(go.Scatter(x=buy_signals.index, y=buy_signals['low']*0.98, mode='markers', 
                                             marker=dict(symbol='triangle-up', size=10, color='red'), name='买入信号'))
                    fig.add_trace(go.Scatter(x=sell_signals.index, y=sell_signals['high']*1.02, mode='markers', 
                                             marker=dict(symbol='triangle-down', size=10, color='green'), name='卖出信号'))

                    fig.update_layout(title=f"{code} 策略回测图", height=600)
                    st.plotly_chart(fig, use_container_width=True)
                else:
                    st.error("数据不足，无法计算 MA169 (新股或停牌)")
            else:
                st.error("股票代码错误或网络连接失败")

# === 模式 2: 选股扫描 ===
elif mode == "策略选股扫描 (沪深300演示)":
    st.info("⚠️ 说明：由于A股全市场扫描 (5000+只) 在线计算耗时过长，本演示仅扫描【沪深300】成分股。")
    if st.button("开始扫描今日金叉股票"):
        # 获取沪深300成分股
        try:
            hs300 = ak.index_stock_cons_weight_csindex(symbol="000300")
            stock_list = hs300['成分券代码'].tolist()
        except:
            st.error("获取指数成分股失败，使用备用列表测试")
            stock_list = ['600519', '000858', '601318', '600036'] # 备用

        progress_bar = st.progress(0)
        status_text = st.empty()
        
        gold_cross_stocks = []
        
        for i, code in enumerate(stock_list):
            status_text.text(f"正在扫描: {code} ({i+1}/{len(stock_list)})")
            progress_bar.progress((i + 1) / len(stock_list))
            
            # 获取数据并计算
            df = get_stock_data(code, start_date_str, end_date_str)
            if df is not None:
                res_df, stats = calculate_strategy(df)
                if res_df is not None and len(res_df) > 0:
                    # 检查最近一天是否是金叉
                    last_signal = res_df.iloc[-1]['Signal']
                    if last_signal == 1:
                        gold_cross_stocks.append({
                            "代码": code,
                            "最新收盘价": res_df.iloc[-1]['close'],
                            "历史胜率": stats['胜率'],
                            "历史盈亏比": stats['累计获利预估']
                        })
        
        progress_bar.empty()
        status_text.empty()
        
        if gold_cross_stocks:
            st.success(f"扫描完成！发现 {len(gold_cross_stocks)} 只金叉股票")
            st.dataframe(pd.DataFrame(gold_cross_stocks))
        else:
            st.warning("今日沪深300成分股中未发现符合 MA12 金叉 MA169 的股票。")