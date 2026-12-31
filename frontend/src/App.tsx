import { Route, Routes } from "react-router";
import AppHeader from "./components/AppHeader";
import Footer from "./components/Footer";
import Backtest from "./pages/Backtest";
import Outlook from "./pages/Outlook";
import Paper from "./pages/Paper";
import PriceAlerts from "./pages/PriceAlerts";
import EventDetail, { LatestRelease } from "./pages/EventDetail";
import EventHistory from "./pages/EventHistory";
import Events from "./pages/Events";
import NotFound from "./pages/NotFound";
import ThisWeek from "./pages/ThisWeek";
import Trades from "./pages/Trades";
import styles from "./App.module.css";

export default function App() {
  return (
    <>
      <a href="#main" className={styles.skip}>
        Skip to content
      </a>
      <AppHeader />
      <main id="main" tabIndex={-1} className={styles.main}>
        <Routes>
          <Route path="/" element={<ThisWeek />} />
          <Route path="/occurrences/:id" element={<EventDetail />} />
          <Route path="/events" element={<Events />} />
          <Route path="/events/:code" element={<EventHistory />} />
          <Route path="/events/:code/latest" element={<LatestRelease />} />
          <Route path="/backtest" element={<Backtest />} />
          <Route path="/paper" element={<Paper />} />
          <Route path="/outlook" element={<Outlook />} />
          <Route path="/alerts" element={<PriceAlerts />} />
          <Route path="/trades" element={<Trades />} />
          <Route path="*" element={<NotFound />} />
        </Routes>
      </main>
      <Footer />
    </>
  );
}
