import styles from "./Footer.module.css";

export default function Footer() {
  return (
    <footer className={styles.footer}>
      <p>
        Prices: OANDA mid candles. Calendar: Forex Factory. Actuals: FRED, ONS. Headlines: Finnhub.
      </p>
      <p>
        Charts by TradingView Lightweight Charts&trade;, copyright (c) 2025 TradingView, Inc.{" "}
        <a href="https://www.tradingview.com/" target="_blank" rel="noreferrer">
          tradingview.com
        </a>
      </p>
    </footer>
  );
}
