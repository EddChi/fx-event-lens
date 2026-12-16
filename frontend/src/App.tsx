import { Link, Route, Routes } from "react-router";
import EventDetail, { LatestRelease } from "./pages/EventDetail";
import EventHistory from "./pages/EventHistory";
import ThisWeek from "./pages/ThisWeek";
import { PairSwitch } from "./pair";

export default function App() {
  return (
    <>
      <header className="site-header">
        <Link to="/" className="brand">
          FX Event Lens
        </Link>
        <PairSwitch />
      </header>
      <main>
        <Routes>
          <Route path="/" element={<ThisWeek />} />
          <Route path="/occurrences/:id" element={<EventDetail />} />
          <Route path="/events/:code" element={<EventHistory />} />
          <Route path="/events/:code/latest" element={<LatestRelease />} />
          <Route path="*" element={<p>Page not found.</p>} />
        </Routes>
      </main>
      <footer className="site-footer">
        Charts by TradingView Lightweight Charts&trade;, copyright (c) 2025 TradingView, Inc.{" "}
        <a href="https://www.tradingview.com/" target="_blank" rel="noreferrer">
          tradingview.com
        </a>
      </footer>
    </>
  );
}
