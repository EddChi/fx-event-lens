import { Link } from "react-router";
import type { Health, NewsItem, UpcomingEvent } from "../api";
import ImpactBadge from "../components/ImpactBadge";
import { countdown, ukDay, ukTime } from "../time";
import { useApi, useNow } from "../useApi";
import { usePair } from "../pair";

export default function ThisWeek() {
  // The pair's two currencies, USD first: USD and GBP, or USD and EUR.
  const { pair } = usePair();
  const [other, usd] = pair.split("_");
  const ccy = `${usd},${other}`;
  const events = useApi<UpcomingEvent[]>(`/api/events/upcoming?days=7&ccy=${ccy}&impact=high`);
  const news = useApi<NewsItem[]>(`/api/news?ccy=${ccy}&hours=24&limit=50`);
  const health = useApi<Health>("/api/health");
  const now = useNow();

  return (
    <div className="this-week">
      <section className="panel">
        <h1>This week</h1>
        <p className="muted">
          High impact {usd} and {other} events for the next 7 days, in UK time.
        </p>
        {events.state === "loading" && <p>Loading events...</p>}
        {events.state === "error" && <p className="error">{events.message}</p>}
        {events.state === "ready" && <EventTable events={events.data} now={now} />}
        {health.state === "ready" && <LastUpdated health={health.data} />}
      </section>
      <aside className="panel news">
        <h2>Headlines</h2>
        <p className="muted">
          Last 24 hours, mentioning {usd} or {other}.
        </p>
        {news.state === "loading" && <p>Loading headlines...</p>}
        {news.state === "error" && <p className="error">{news.message}</p>}
        {news.state === "ready" && <NewsList items={news.data} />}
      </aside>
    </div>
  );
}

function EventTable({ events, now }: { events: UpcomingEvent[]; now: Date }) {
  if (events.length === 0) {
    return (
      <p>
        No events found. Run <code>fxlens ingest calendar</code> to fetch this week's calendar.
      </p>
    );
  }
  return (
    <table className="events">
      <thead>
        <tr>
          <th>Day</th>
          <th>Time</th>
          <th>Starts</th>
          <th>Ccy</th>
          <th>Impact</th>
          <th>Event</th>
          <th className="num">Forecast</th>
          <th className="num">Previous</th>
        </tr>
      </thead>
      <tbody>
        {events.map((e) => (
          <tr key={`${e.release_at_utc}-${e.currency}-${e.title}`}>
            <td>{ukDay(e.release_at_utc)}</td>
            <td>{ukTime(e.release_at_utc)}</td>
            <td className="muted">{countdown(e.release_at_utc, now)}</td>
            <td>{e.currency}</td>
            <td>
              <ImpactBadge impact={e.impact} />
            </td>
            <td>
              {e.title}
              {e.event_code && (
                <Link to={`/events/${e.event_code}`} className="code">
                  history
                </Link>
              )}
            </td>
            <td className="num">{e.forecast ?? "-"}</td>
            <td className="num">{e.previous ?? "-"}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function NewsList({ items }: { items: NewsItem[] }) {
  if (items.length === 0) {
    return (
      <p>
        No headlines. Run <code>fxlens ingest news</code>.
      </p>
    );
  }
  return (
    <ul className="news-list">
      {items.map((n) => (
        <li key={n.id}>
          <span className="muted">
            {ukTime(n.published_at_utc)} {n.source} <SentimentTag item={n} />
          </span>
          {n.url ? (
            <a href={n.url} target="_blank" rel="noreferrer">
              {n.headline}
            </a>
          ) : (
            <span>{n.headline}</span>
          )}
        </li>
      ))}
    </ul>
  );
}

function SentimentTag({ item }: { item: NewsItem }) {
  if (!item.sentiment) return null;
  const text = item.region ? `${item.region}, ${item.sentiment}` : item.sentiment;
  const pct = item.sentiment_score === null ? "" : ` (${Math.round(item.sentiment_score * 100)}%)`;
  return (
    <span
      className={`tag tag-${item.sentiment}`}
      title={`FinBERT: ${item.sentiment}${pct}. The tone of the headline, not a trade signal.`}
    >
      {text}
    </span>
  );
}

function LastUpdated({ health }: { health: Health }) {
  const calendar = health.last_runs.find((r) => r.command === "ingest calendar");
  if (!calendar) return null;
  return (
    <p className="muted small">
      Calendar fetched {ukDay(calendar.finished_at)} {ukTime(calendar.finished_at)}.
    </p>
  );
}
